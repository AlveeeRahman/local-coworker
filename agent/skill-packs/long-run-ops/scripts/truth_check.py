#!/usr/bin/env python3
"""Probe every status surface for a job at once and print where they disagree.

Status surfaces lie in a small number of predictable ways: a pidfile status script
reports "stopped" for a healthy systemd-managed job, `journalctl` is silent because the
unit redirects output to a file, a lockfile path outlives the process that flock()ed it.
Each lie is individually cheap to fall for and expensive to act on.

This script asks all of them and reconciles the answers, so the reconciliation happens
once here instead of ad hoc every time.

Exit codes:  0 surfaces agree · 1 disagreements found · 2 error
"""

import argparse
import glob
import json
import os
import re
import socket
import subprocess
import sys
import time

PROC = "/proc"


def run(cmd):
    """Run a command, returning (rc, stdout). Never raises on non-zero exit."""
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        return proc.returncode, proc.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return 127, ""


def pid_alive(pid):
    return pid > 0 and os.path.isdir(os.path.join(PROC, str(pid)))


def pid_cmdline(pid):
    try:
        with open(os.path.join(PROC, str(pid), "cmdline"), "rb") as fh:
            raw = fh.read().replace(b"\x00", b" ").decode(errors="replace").strip()
        return raw[:160] or "(kernel thread)"
    except OSError:
        return "(unreadable)"


def probe_systemd(unit, user):
    """Ask systemd what it believes, and read the unit file for output redirection."""
    scope = ["--user"] if user else []
    props = "ActiveState,SubState,MainPID,NRestarts,FragmentPath,ExecMainStartTimestamp"
    rc, out = run(["systemctl"] + scope + ["show", unit, "-p", props])
    if rc != 0 or not out:
        return {"available": False, "reason": "systemctl show failed (rc=%d)" % rc}

    info = {"available": True}
    for line in out.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            info[k] = v
    info["MainPID"] = int(info.get("MainPID") or 0)
    info["NRestarts"] = int(info.get("NRestarts") or 0)

    frag = info.get("FragmentPath") or ""
    info["log_sinks"] = []
    if frag and os.path.exists(frag):
        try:
            text = open(frag, errors="replace").read()
        except OSError:
            text = ""
        for m in re.finditer(r"^\s*(StandardOutput|StandardError)\s*=\s*(\S+)", text, re.M):
            info["log_sinks"].append({"directive": m.group(1), "value": m.group(2)})
    return info


def probe_pidfile(path):
    if not os.path.exists(path):
        return {"exists": False, "path": path}
    try:
        raw = open(path).read().strip()
    except OSError as exc:
        return {"exists": True, "path": path, "error": str(exc)}
    try:
        pid = int(raw.split()[0])
    except (ValueError, IndexError):
        return {"exists": True, "path": path, "error": "not a PID: %r" % raw[:60]}
    return {"exists": True, "path": path, "pid": pid, "alive": pid_alive(pid),
            "cmdline": pid_cmdline(pid) if pid_alive(pid) else None}


def find_fd_holders(path):
    """Which processes currently hold this file open? Reads /proc, no lsof needed."""
    target = os.path.realpath(path)
    holders = []
    for fd_path in glob.glob(os.path.join(PROC, "[0-9]*", "fd", "*")):
        try:
            if os.path.realpath(fd_path) == target:
                pid = int(fd_path.split(os.sep)[2])
                if pid not in [h["pid"] for h in holders]:
                    holders.append({"pid": pid, "cmdline": pid_cmdline(pid)})
        except (OSError, ValueError, IndexError):
            continue  # process exited mid-scan, or fd not readable by us
    return holders


def probe_lockfile(path):
    if not os.path.exists(path):
        return {"exists": False, "path": path}
    holders = find_fd_holders(path)
    contents = ""
    try:
        contents = open(path, errors="replace").read().strip()[:60]
    except OSError:
        pass
    return {"exists": True, "path": path, "contents": contents, "holders": holders}


def probe_log(path, tail_lines):
    if not os.path.exists(path):
        return {"exists": False, "path": path}
    st = os.stat(path)
    age = time.time() - st.st_mtime
    tail = []
    try:
        with open(path, errors="replace") as fh:
            tail = fh.readlines()[-tail_lines:]
    except OSError:
        pass
    return {"exists": True, "path": path, "size": st.st_size,
            "age_seconds": round(age, 1), "tail": [t.rstrip("\n") for t in tail]}


def probe_port(port, host="127.0.0.1"):
    sock = socket.socket()
    sock.settimeout(3)
    try:
        sock.connect((host, port))
        return {"port": port, "open": True}
    except OSError as exc:
        return {"port": port, "open": False, "error": str(exc)}
    finally:
        sock.close()


def reconcile(r, args):
    """Turn the raw probes into the disagreements a human needs to be told about."""
    findings = []
    sd = r.get("systemd") or {}
    running = bool(sd.get("available") and sd.get("ActiveState") == "active" and sd.get("MainPID"))

    if sd.get("available"):
        redirected = {}
        for sink in sd.get("log_sinks", []):
            val = sink["value"]
            if val.startswith(("append:", "file:", "truncate:")):
                redirected.setdefault(val, []).append(sink["directive"])
        for val, directives in redirected.items():
            findings.append(
                "journalctl will be EMPTY for %s: the unit sets %s=%s, so output goes to "
                "that file, not the journal. Tail %s instead."
                % (args.unit, "/".join(sorted(directives)), val, val.split(":", 1)[1]))
        if sd.get("NRestarts", 0) > 0:
            findings.append(
                "the unit has restarted %d time(s) - something is killing it. Check the "
                "checkpoint for partial or duplicated work around each restart."
                % sd["NRestarts"])

    pf = r.get("pidfile") or {}
    if pf.get("exists") and running and pf.get("pid") != sd.get("MainPID"):
        findings.append(
            "pidfile %s holds PID %s but systemd's MainPID is %s. Any status script "
            "reading that pidfile will report the job stopped while it is running - the "
            "state line is wrong even where the counts it prints are right."
            % (pf["path"], pf.get("pid"), sd.get("MainPID")))
    elif pf.get("exists") and not pf.get("alive") and not running:
        findings.append("pidfile %s points at dead PID %s; nothing is running."
                        % (pf["path"], pf.get("pid")))
    elif args.pidfile and not pf.get("exists") and running:
        findings.append(
            "no pidfile at %s, but the unit is active - systemd does not write one. A "
            "pidfile-based status script will misreport this job as stopped."
            % args.pidfile)

    lf = r.get("lockfile") or {}
    if lf.get("exists"):
        if not lf.get("holders"):
            findings.append(
                "lockfile %s exists but no process holds it open. An flock is released by "
                "the kernel on exit, so this is a leftover path, not a stuck lock - it is "
                "harmless and the next start will reuse it." % lf["path"])
        else:
            held = ", ".join("%s (%s)" % (h["pid"], h["cmdline"][:60]) for h in lf["holders"])
            if running and sd.get("MainPID") not in [h["pid"] for h in lf["holders"]]:
                findings.append(
                    "lockfile %s is held by %s, which is NOT the unit's MainPID %s - two "
                    "instances may be competing. Resolve before starting anything else."
                    % (lf["path"], held, sd.get("MainPID")))

    lg = r.get("log") or {}
    if lg.get("exists") and lg.get("age_seconds", 0) > args.stale_after:
        findings.append(
            "log %s has not been written for %s (threshold %ss). That is a stall signal, "
            "not proof - confirm with a progress delta before acting."
            % (lg["path"], _dur(lg["age_seconds"]), int(args.stale_after)))

    pt = r.get("port") or {}
    if pt and not pt.get("open") and running:
        findings.append(
            "the unit is active but nothing answers on port %s. A worker whose upstream "
            "is down often stays resident, retrying forever, producing nothing - exactly "
            "the case where liveness reads green and output is zero." % pt["port"])

    return findings, running


def _dur(seconds):
    seconds = int(seconds)
    if seconds < 60:
        return "%ds" % seconds
    if seconds < 3600:
        return "%dm%02ds" % (seconds // 60, seconds % 60)
    return "%dh%02dm" % (seconds // 3600, (seconds % 3600) // 60)


def build_parser():
    p = argparse.ArgumentParser(
        prog="truth_check.py",
        description="Probe every status surface for a job and print where they disagree.",
        epilog="Pass whichever surfaces exist; all are optional. When they disagree, "
               "believe the surface closest to the work (committed output records) over "
               "the one closest to the supervisor.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--unit", metavar="NAME", help="systemd unit name, e.g. nightly-import.service")
    p.add_argument("--user", action="store_true", help="the unit is a --user unit")
    p.add_argument("--pidfile", metavar="PATH", help="pidfile a status script reads")
    p.add_argument("--lockfile", metavar="PATH", help="lockfile the job flock()s")
    p.add_argument("--log", metavar="PATH", help="log file the job writes")
    p.add_argument("--port", type=int, metavar="N", help="port a dependency should answer on")
    p.add_argument("--tail", type=int, default=3, metavar="N",
                   help="log lines to show (default: 3)")
    p.add_argument("--stale-after", type=float, default=900.0, metavar="SECONDS",
                   help="log age that counts as stale (default: 900)")
    p.add_argument("--json", action="store_true", help="emit JSON instead of a text report")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    if not any([args.unit, args.pidfile, args.lockfile, args.log, args.port]):
        print("error: give at least one surface to probe "
              "(--unit/--pidfile/--lockfile/--log/--port)", file=sys.stderr)
        return 2

    r = {}
    if args.unit:
        r["systemd"] = probe_systemd(args.unit, args.user)
    if args.pidfile:
        r["pidfile"] = probe_pidfile(args.pidfile)
    if args.lockfile:
        r["lockfile"] = probe_lockfile(args.lockfile)
    if args.log:
        r["log"] = probe_log(args.log, args.tail)
    if args.port:
        r["port"] = probe_port(args.port)

    findings, running = reconcile(r, args)
    r["disagreements"] = findings
    r["supervisor_says_running"] = running

    if args.json:
        print(json.dumps(r, indent=2))
        return 1 if findings else 0

    sd = r.get("systemd") or {}
    if sd.get("available"):
        print("systemd:   %s/%s  MainPID %s  restarts %s"
              % (sd.get("ActiveState"), sd.get("SubState"), sd.get("MainPID"), sd.get("NRestarts")))
        for sink in sd.get("log_sinks", []):
            print("           %s=%s" % (sink["directive"], sink["value"]))
    elif args.unit:
        print("systemd:   unavailable (%s)" % sd.get("reason"))

    pf = r.get("pidfile")
    if pf:
        print("pidfile:   %s" % ("PID %s, alive=%s" % (pf.get("pid"), pf.get("alive"))
                                 if pf.get("exists") else "absent (%s)" % pf["path"]))
    lf = r.get("lockfile")
    if lf:
        if not lf.get("exists"):
            print("lockfile:  absent (%s)" % lf["path"])
        elif lf.get("holders"):
            print("lockfile:  held by %s" % ", ".join(str(h["pid"]) for h in lf["holders"]))
        else:
            print("lockfile:  present, unheld (leftover path)")
    lg = r.get("log")
    if lg:
        if lg.get("exists"):
            print("log:       %s, last write %s ago" % (lg["path"], _dur(lg["age_seconds"])))
            for line in lg.get("tail", []):
                print("           | %s" % line[:160])
        else:
            print("log:       missing (%s)" % lg["path"])
    pt = r.get("port")
    if pt:
        print("port %-5s %s" % (pt["port"], "open" if pt.get("open") else "CLOSED"))

    print()
    if findings:
        print("Disagreements (%d):" % len(findings))
        for f in findings:
            print("  - %s" % f)
    else:
        print("Surfaces agree.")
    print()
    print("Liveness is not progress. Confirm with a progress delta before reporting "
          "this job as working:")
    print("  progress_probe.py --file-lines <output> --interval <2x unit time>")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
