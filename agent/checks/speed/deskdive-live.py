#!/usr/bin/env python3
"""Drive a real DeskDive MCP server on a throwaway X display and watch the Pill window."""

import json
import os
import re
import subprocess
import sys
import time

binary, display = sys.argv[1], sys.argv[2]
extra = sys.argv[3:]
env = dict(os.environ, DISPLAY=display)
env.pop("XAUTHORITY", None)
env.pop("WAYLAND_DISPLAY", None)
env["XDG_SESSION_TYPE"] = "x11"
proc = subprocess.Popen(
    [binary, "mcp", *extra], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env, text=True
)
n = 0


def rpc(method, params=None):
    global n
    n += 1
    proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": n, "method": method, "params": params or {}}) + "\n")
    proc.stdin.flush()
    line = proc.stdout.readline()
    return json.loads(line)


def call(name, args=None):
    t = time.time()
    r = rpc("tools/call", {"name": name, "arguments": args or {}})
    dt = time.time() - t
    if "error" in r:
        return {"error": r["error"]}, dt
    res = r["result"]
    sc = res.get("structuredContent")
    if sc is None:
        sc = json.loads(res["content"][0]["text"])
        sc["_image_bytes"] = len(res["content"][1]["data"]) * 3 // 4 if len(res["content"]) > 1 else 0
    return sc, dt


def pill():
    """Map state and size of the Pill window."""
    tree = subprocess.run(
        ["xwininfo", "-root", "-children", "-display", display], capture_output=True, text=True, check=False
    ).stdout
    for wid in re.findall(r"^\s+(0x[0-9a-f]+)", tree, re.MULTILINE):
        props = subprocess.run(["xprop", "-display", display, "-id", wid], capture_output=True, text=True, check=False).stdout
        if "_DESKDIVE_PILL" in props:
            info = subprocess.run(
                ["xwininfo", "-display", display, "-id", wid], capture_output=True, text=True, check=False
            ).stdout
            state = re.search(r"Map State: (\w+)", info).group(1)
            w = re.search(r"Width: (\d+)", info).group(1)
            return f"{state} width={w}"
    return "no pill window"


ok = True


def check(label, got, want):
    global ok
    good = want in str(got)
    ok &= good
    print(f"{'PASS' if good else 'FAIL'}  {label}: {got}")


print(
    "init",
    rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}})[
        "result"
    ]["serverInfo"],
)
tools = [t["name"] for t in rpc("tools/list")["result"]["tools"]]
check("tools", tools, "session_finish")
auto = "auto" in extra
time.sleep(0.5)
check("pill before first use", pill(), "IsUnMapped" if auto else "IsViewable")
s, _ = call("session_status")
check("status at start", s, "'hud_hidden': True" if auto else "'state': 'ready'")
o, dt = call("desktop_observe", {"max_size": [640, 400]})
print(f"      observe {dt * 1000:.0f} ms image={o.get('_image_bytes')} bytes")
check("pill after observe", pill(), "IsViewable")
a, dt = call(
    "desktop_act",
    {"action": {"move": {"target": {"point": {"x": 0.5, "y": 0.5}}}}, "observe": {"after_ms": 100, "max_size": [640, 400]}},
)
print(f"      act+observe {dt * 1000:.0f} ms image={a.get('_image_bytes')} bytes action={a.get('action')}")
check("act returned a frame", a.get("_image_bytes", 0) > 100, "True")
check("act result inside", a.get("action", {}).get("status"), "executed")
s, _ = call("session_status")
check("state after act", s.get("state"), "running")
s, _ = call("session_finish")
check("state after finish", s.get("state"), "ready")
s, _ = call("session_stop")
check("state after stop", s.get("state"), "terminated")
time.sleep(0.3)
check("pill after stop", pill(), "IsUnMapped" if auto else "IsViewable")
s, _ = call("session_resume")
check("state after resume", s.get("state"), "ready")
time.sleep(0.3)
check("pill after resume", pill(), "IsViewable")
proc.stdin.close()
proc.wait(timeout=10)
print("exit", proc.returncode, "ALL PASS" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
