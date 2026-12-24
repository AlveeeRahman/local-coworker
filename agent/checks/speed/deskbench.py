#!/usr/bin/env python3
"""Time a model driving DeskDive on a throwaway X display. No Hermes involved.

The model gets two tools and one task on a GTK form. Reports per-call latency,
tokens and whether the form ended in the expected state.
"""

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HOME = Path(os.environ.get("HERMES_HOME") or Path(__file__).resolve().parents[2])
ap = argparse.ArgumentParser()
ap.add_argument("--model", required=True)
ap.add_argument("--display", default=":98")
ap.add_argument("--mode", choices=["combined", "separate"], default="combined")
ap.add_argument("--max-size", type=int, nargs=2, default=[1280, 800])
ap.add_argument("--effort", default=None)
ap.add_argument("--out", required=True)
ap.add_argument("--max-steps", type=int, default=12)
a = ap.parse_args()
state = json.loads((HOME / "runtimes/llamacpp/server.json").read_text())
key = (HOME / "runtimes/llamacpp/.api_key").read_text().strip()
env = dict(os.environ, DISPLAY=a.display, XDG_SESSION_TYPE="x11")
env.pop("WAYLAND_DISPLAY", None)
env.pop("XAUTHORITY", None)
here = Path(__file__).parent
import tempfile

state_file = Path(tempfile.mkdtemp(prefix="deskbench-")) / "state.json"
fixture = subprocess.Popen([sys.executable, str(here / "fixture.py"), str(state_file)], env=env, stderr=subprocess.DEVNULL)
time.sleep(2.0)
dd = subprocess.Popen(
    [str(HOME / "tools/deskdive/deskdive"), "mcp", "--headless"],
    stdin=subprocess.PIPE,
    stdout=subprocess.PIPE,
    stderr=subprocess.DEVNULL,
    env=env,
    text=True,
)
n = 0


def rpc(method, params):
    global n
    n += 1
    dd.stdin.write(json.dumps({"jsonrpc": "2.0", "id": n, "method": method, "params": params}) + "\n")
    dd.stdin.flush()
    return json.loads(dd.stdout.readline())


rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "bench", "version": "1"}})


def tool(name, args):
    t = time.time()
    r = rpc("tools/call", {"name": name, "arguments": args})
    dt = time.time() - t
    if "error" in r:
        return json.dumps(r["error"]), None, dt
    c = r["result"]["content"]
    img = c[1]["data"] if len(c) > 1 else None
    text = c[0]["text"]
    if img:  # keep the text small: the model needs the window title, not monitor geometry
        m = json.loads(text)
        text = json.dumps({k: m[k] for k in ("action", "active_window", "width", "height") if k in m})
    return text, img, dt


point = {"type": "object", "properties": {"x": {"type": "number"}, "y": {"type": "number"}}, "required": ["x", "y"]}
act_props = {
    "action": {
        "type": "object",
        "description": 'Exactly one of: {"click":{"target":{"point":{"x":0.5,"y":0.5}},"button":"left","count":1}}, {"text":"words to type"}, {"key":{"chord":["Return"]}}. Points are fractions of the screenshot: x from 0 (left) to 1 (right), y from 0 (top) to 1 (bottom).',
    }
}
tools = [
    {
        "type": "function",
        "function": {
            "name": "desktop_act",
            "description": "Do one action on the desktop."
            + (" The reply includes a screenshot taken after the action." if a.mode == "combined" else ""),
            "parameters": {"type": "object", "properties": act_props, "required": ["action"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "desktop_observe",
            "description": "Take a screenshot of the desktop.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]
task = (
    "On the desktop there is a window titled 'Order form'. Type the customer name Ada Lovelace into the name field, "
    "then press the 'Submit order' button. Click the field before typing. When the window shows the order was sent, reply DONE."
)
msgs = [
    {
        "role": "system",
        "content": "You control a Linux desktop with the tools. Think briefly: decide the one next action and call a tool. Never chain actions on a stale screenshot.",
    },
    {"role": "user", "content": task},
]
calls = []
t0 = time.time()
final = ""


def chat():
    body = {"model": a.model, "messages": msgs, "tools": tools, "max_tokens": 2000, "temperature": 0.6}
    if a.effort:
        body["reasoning_effort"] = a.effort
    req = urllib.request.Request(
        state["base_url"] + "/chat/completions",
        json.dumps(body).encode(),
        {"Content-Type": "application/json", "Authorization": "Bearer " + key},
    )
    t = time.time()
    r = json.loads(urllib.request.urlopen(req, timeout=900).read())
    dt = time.time() - t
    return r, dt


for _ in range(a.max_steps):
    r, dt = chat()
    m = r["choices"][0]["message"]
    u = r.get("usage", {})
    tm = r.get("timings", {})
    calls.append(
        {
            "s": round(dt, 2),
            "prompt": u.get("prompt_tokens"),
            "completion": u.get("completion_tokens"),
            "cached": tm.get("cache_n"),
            "prompt_ms": tm.get("prompt_ms"),
            "decode_tps": tm.get("predicted_per_second"),
            "reasoning_chars": len(m.get("reasoning_content") or ""),
        }
    )
    tcs = m.get("tool_calls") or []
    msgs.append({k: v for k, v in m.items() if k in ("role", "content", "tool_calls", "reasoning_content") and v is not None})
    if not tcs:
        final = m.get("content") or ""
        break
    for tc in tcs:
        name = tc["function"]["name"]
        try:
            args = json.loads(tc["function"]["arguments"] or "{}")
        except ValueError:
            args = {}
        img = None
        if name == "desktop_observe":
            text, img, _ = tool("desktop_observe", {"max_size": a.max_size})
        elif name == "desktop_act":
            args = {"action": args.get("action")}
            if a.mode == "combined":
                args["observe"] = {"max_size": a.max_size, "after_ms": 400}
            text, img, _ = tool("desktop_act", args)
        else:
            text = "unknown tool"
        msgs.append({"role": "tool", "tool_call_id": tc["id"], "content": text})
        if img:
            msgs.append(
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "Screenshot after that call:"},
                        {"type": "image_url", "image_url": {"url": "data:image/png;base64," + img}},
                    ],
                }
            )
wall = time.time() - t0
st = json.loads(state_file.read_text()) if state_file.exists() else {}
ok = st.get("submitted") == "Ada Lovelace"
res = {
    "model": a.model,
    "mode": a.mode,
    "max_size": a.max_size,
    "effort": a.effort,
    "ok": ok,
    "wall_s": round(wall, 1),
    "model_calls": len(calls),
    "model_s": round(sum(c["s"] for c in calls), 1),
    "final": final[:120],
    "state": st,
    "calls": calls,
}
Path(a.out).write_text(json.dumps(res, indent=1))
print(
    json.dumps({k: res[k] for k in ("model", "mode", "max_size", "ok", "wall_s", "model_calls", "model_s", "final")}), flush=True
)
print(
    "  per call s:",
    [c["s"] for c in calls],
    "prompt tok:",
    [c["prompt"] for c in calls],
    "decode t/s:",
    [round(c["decode_tps"] or 0, 1) for c in calls],
)
dd.stdin.close()
fixture.terminate()
state_file.unlink(missing_ok=True)
