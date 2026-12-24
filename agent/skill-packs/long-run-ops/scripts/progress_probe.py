#!/usr/bin/env python3
"""Sample a job's progress counter twice and report the delta.

The point of this script is to make it hard to confuse liveness with progress.
It reads one monotonic number, waits, reads it again, and reports what moved.
A process being alive is never part of the answer.

Metric sources, in descending order of how hard they are to fake:

    --file-lines PATH            lines in an append-only output file
    --json-key PATH:dotted.key   a counter inside a progress/checkpoint JSON file
    --log-matches PATH:REGEX     lines in a log matching a completion pattern
    --command 'shell command'    anything else; must print a single number

Exit codes:  0 progress observed · 1 no progress (or counter reset) · 2 error
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time

STDLIB_ONLY = True  # no third-party imports, by design


def die(msg):
    print("error: %s" % msg, file=sys.stderr)
    sys.exit(2)


def read_file_lines(path):
    if not os.path.exists(path):
        die("no such file: %s" % path)
    n = 0
    with open(path, "rb") as fh:
        for _ in fh:
            n += 1
    return n


def read_json_key(spec):
    if ":" not in spec:
        die("--json-key needs PATH:dotted.key, got %r" % spec)
    path, key = spec.rsplit(":", 1)
    if not os.path.exists(path):
        die("no such file: %s" % path)
    try:
        with open(path) as fh:
            data = json.load(fh)
    except json.JSONDecodeError as exc:
        die("%s is not valid JSON (%s) - the job may be mid-write; retry" % (path, exc))
    cur = data
    for part in key.split("."):
        if not isinstance(cur, dict) or part not in cur:
            die("key %r not found in %s (top-level keys: %s)"
                % (key, path, ", ".join(sorted(data)[:12]) if isinstance(data, dict) else "n/a"))
        cur = cur[part]
    if not isinstance(cur, (int, float)):
        die("key %r is %r, not a number" % (key, cur))
    return int(cur)


def read_log_matches(spec):
    if ":" not in spec:
        die("--log-matches needs PATH:REGEX, got %r" % spec)
    path, pattern = spec.split(":", 1)
    if not os.path.exists(path):
        die("no such file: %s" % path)
    try:
        rx = re.compile(pattern)
    except re.error as exc:
        die("bad regex %r: %s" % (pattern, exc))
    n = 0
    with open(path, errors="replace") as fh:
        for line in fh:
            if rx.search(line):
                n += 1
    return n


def read_command(cmd):
    # Explicitly a shell invocation: callers pass things like "wc -l < out.jsonl"
    # or a psql/redis one-liner. Documented in --help so it is never a surprise.
    proc = subprocess.run(["/bin/sh", "-c", cmd], capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        die("command failed (rc=%d): %s" % (proc.returncode, proc.stderr.strip()[:300]))
    out = proc.stdout.strip().split()
    if not out:
        die("command printed nothing; it must print a single number")
    try:
        return int(float(out[0]))
    except ValueError:
        die("command printed %r, which is not a number" % out[0][:80])


def read_metric(args):
    if args.file_lines:
        return read_file_lines(args.file_lines)
    if args.json_key:
        return read_json_key(args.json_key)
    if args.log_matches:
        return read_log_matches(args.log_matches)
    return read_command(args.command)


def metric_label(args):
    if args.file_lines:
        return "lines in %s" % args.file_lines
    if args.json_key:
        path, key = args.json_key.rsplit(":", 1)
        return "%s in %s" % (key, path)
    if args.log_matches:
        path, pattern = args.log_matches.split(":", 1)
        return "lines matching /%s/ in %s" % (pattern, path)
    return "output of: %s" % args.command


def human_duration(seconds):
    seconds = int(seconds)
    if seconds < 60:
        return "%ds" % seconds
    if seconds < 3600:
        return "%dm%02ds" % (seconds // 60, seconds % 60)
    return "%dh%02dm" % (seconds // 3600, (seconds % 3600) // 60)


def build_parser():
    p = argparse.ArgumentParser(
        prog="progress_probe.py",
        description="Sample a job's progress counter twice and report the delta. "
                    "Liveness is not progress: this measures work landing, not a process existing.",
        epilog="Interval guidance: use at least 2x the p90 seconds per work unit, so one "
               "slow item cannot produce a false zero. Pass --unit-seconds to be warned "
               "when the window is too tight to be conclusive.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--file-lines", metavar="PATH",
                     help="count lines in an append-only output file (strongest metric)")
    src.add_argument("--json-key", metavar="PATH:dotted.key",
                     help="read a counter from a progress/checkpoint JSON file")
    src.add_argument("--log-matches", metavar="PATH:REGEX",
                     help="count log lines matching a completion pattern")
    src.add_argument("--command", metavar="CMD",
                     help="run a shell command that prints a single number")
    p.add_argument("--interval", type=float, default=300.0, metavar="SECONDS",
                   help="seconds between samples (default: 300)")
    p.add_argument("--samples", type=int, default=2, metavar="N",
                   help="number of samples to take (default: 2, minimum 2)")
    p.add_argument("--total", type=int, metavar="N",
                   help="target total, so position and ETA can be reported")
    p.add_argument("--unit-seconds", type=float, metavar="N",
                   help="expected seconds per work unit; warns if --interval is under 2x this")
    p.add_argument("--label", metavar="TEXT", help="job name to show in the report")
    p.add_argument("--json", action="store_true", help="emit JSON instead of a text report")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.samples < 2:
        die("--samples must be at least 2; a single reading cannot show a delta")
    if args.interval <= 0:
        die("--interval must be positive")

    warnings = []
    if args.unit_seconds and args.interval < 2 * args.unit_seconds:
        warnings.append(
            "window too tight to be conclusive: --interval %gs is under 2x the %gs unit "
            "time, so a single slow item can read as a stall. Use >= %gs."
            % (args.interval, args.unit_seconds, 2 * args.unit_seconds))

    readings = []
    for i in range(args.samples):
        if i:
            time.sleep(args.interval)
        readings.append((time.time(), read_metric(args)))

    first_t, first_v = readings[0]
    last_t, last_v = readings[-1]
    elapsed = last_t - first_t
    delta = last_v - first_v
    per_hour = (delta / elapsed * 3600.0) if elapsed > 0 else 0.0

    if delta > 0:
        verdict, code = "progressing", 0
    elif delta < 0:
        verdict, code = "counter_reset", 1
        warnings.append("counter went backwards (%d -> %d): log rotation, a truncated "
                        "output file, or a restart from scratch. Investigate before "
                        "reporting either progress or a stall." % (first_v, last_v))
    else:
        verdict, code = "no_progress_observed", 1

    eta_hours = None
    if args.total is not None and per_hour > 0 and args.total > last_v:
        eta_hours = (args.total - last_v) / per_hour

    result = {
        "verdict": verdict,
        "label": args.label,
        "metric": metric_label(args),
        "first": first_v,
        "last": last_v,
        "delta": delta,
        "elapsed_seconds": round(elapsed, 1),
        "per_hour": round(per_hour, 2),
        "samples": [{"t": round(t, 3), "value": v} for t, v in readings],
        "total": args.total,
        "remaining": (args.total - last_v) if args.total is not None else None,
        "eta_hours": round(eta_hours, 1) if eta_hours else None,
        "warnings": warnings,
    }

    if args.json:
        print(json.dumps(result, indent=2))
        return code

    name = args.label or "job"
    print("Verdict:     %s" % verdict)
    print("Metric:      %s" % result["metric"])
    print("Delta:       %d -> %d  (%+d)  over %s  ->  ~%.1f/h"
          % (first_v, last_v, delta, human_duration(elapsed), per_hour))
    if args.total is not None:
        pct = (100.0 * last_v / args.total) if args.total else 0.0
        line = "Position:    %d / %d (%.0f%%)" % (last_v, args.total, pct)
        if eta_hours:
            line += " - ETA ~%.1fh at current rate" % eta_hours
        print(line)
    for w in warnings:
        print("Warning:     %s" % w)
    if verdict == "no_progress_observed":
        print("Note:        one zero delta is a question, not an answer. Re-run over a "
              "longer window before calling %s stalled." % name)
    return code


if __name__ == "__main__":
    sys.exit(main())
