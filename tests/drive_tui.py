#!/usr/bin/env python3
"""Drive the full-screen installer through a pseudo-terminal and report what it did.

    python3 tests/drive_tui.py [--root DIR]

Not part of the unit tests: it needs a real pty and takes a few seconds. It runs
the installer as a dry run, presses keys, and checks the outcome.
"""

import argparse
import fcntl
import os
import pty
import re
import select
import struct
import sys
import tempfile
import termios
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
# With the keypad on, xterm sends application-mode arrows (ESC O B), which is what terminfo lists.
DOWN, UP, ENTER, SPACE = "\x1bOB", "\x1bOA", "\r", " "


def run(keys, extra, rows=40, cols=120, timeout=90):
    pid, master = pty.fork()
    if pid == 0:
        os.environ["TERM"] = "xterm-256color"
        # Planned for fixed hardware, so the run chooses the same things on any machine, a CI runner included.
        os.execv(str(PROJECT_ROOT / "install.sh"), [str(PROJECT_ROOT / "install.sh"), "--ui", "tui", "--dry-run",
                                                    "--assume-vram", "20", "--assume-ram", "60", *extra])
    fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
    output, pending, last_key, start = b"", list(keys), time.time() + 0.5, time.time()
    while time.time() - start < timeout:
        ready, _, _ = select.select([master], [], [], 0.1)
        if ready:
            try:
                chunk = os.read(master, 65536)
            except OSError:
                break
            if not chunk:
                break
            output += chunk
            last_key = max(last_key, time.time() + 0.25)   # let the screen settle before the next key
        elif b"installer" not in output and time.time() - start < 20:
            continue                                        # keys typed before the first screen is up are lost
        elif pending and time.time() >= last_key:
            os.write(master, pending.pop(0).encode())
            last_key = time.time() + 0.25
    done, status = os.waitpid(pid, os.WNOHANG)
    if done == 0:                      # still waiting for a key we never sent: stop it and report that
        os.kill(pid, 15)
        _, status = os.waitpid(pid, 0)
        output += b"\n[driver: the installer was still waiting for input when the time ran out]\n"
    text = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b[()][A-Z0-9]|\x1b[=>]|[\x0e\x0f]", "", output.decode("utf-8", "replace"))
    return os.waitstatus_to_exitcode(status), text


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=None)
    args = parser.parse_args()
    root = args.root or tempfile.mkdtemp(prefix="coworker-tui-")
    failures = []

    def check(name, condition, detail=""):
        print(("PASS  " if condition else "FAIL  ") + name + (f": {detail}" if detail and not condition else ""))
        if not condition:
            failures.append(name)

    # 1. Enter through everything.
    code, text = run([ENTER] * 16, ["--root", root])
    check("defaults: exit 0", code == 0, str(code))
    check("defaults: reaches the end", "Dry run finished. Nothing was changed." in text, text[-400:])
    # curses redraws only the cells that change, so check the plan it prints at the end, not screen titles.
    check("defaults: engine chosen", "Engine           Tandem" in text, text[-600:])
    check("defaults: context window is automatic", "Context window   automatic" in text)
    check("defaults: tools chosen", "Tools            memory, addons, skills, browser" in text)
    check("defaults: every skill pack chosen",
          "Skill packs      doublecheck, research-hound, skill-vision, agent-oracle, hermes-optional" in text)
    check("defaults: plans the recommended models",
          "Qwen4 35B-A3B" in text and re.search(r"\[\d+/\d+\] models", text) is not None)
    check("defaults: nothing written", not any(Path(root).iterdir()) if Path(root).exists() else True)

    # 2. Turn on spoken replies and voice typing, pick Whisper, change mind once at the review.
    # --root is given, so the folder is not asked about.
    keys = [ENTER] * 11                                        # machine, brain, engine, models ... to the keys question
    keys += [DOWN] * 8 + [SPACE, DOWN, SPACE, ENTER]          # tools: voice and listen on
    keys += [ENTER]                                            # skill packs: all of them
    keys += [ENTER]                                            # speech engine: default
    keys += [DOWN, ENTER]                                      # recogniser: second in the list
    keys += [DOWN, ENTER]                                      # review: change something
    keys += [ENTER] * 16                                       # second pass keeps every answer
    keys += [ENTER]                                            # review: install
    code, text = run(keys, ["--root", root])
    check("voice: exit 0", code == 0, str(code))
    check("voice: remembers the choice across a second pass",
          "Listens with     whisper-base" in text and "Speaks with      qwen3-tts" in text, text[-900:])
    check("voice: stages planned", re.search(r"\[\d+/\d+\] voice", text) is not None
          and re.search(r"\[\d+/\d+\] listen", text) is not None)

    # 3. Escape cancels and changes nothing.
    code, text = run([ENTER, "\x1b"], ["--root", root])
    check("escape: exit 130", code == 130, str(code))
    check("escape: says so", "Cancelled. Nothing was changed." in text, text[-300:])

    # 4. A terminal that is too small falls back with a clear message.
    code, text = run([ENTER] * 3, ["--root", root], rows=10, cols=50, timeout=20)
    check("small terminal: refused with advice", code != 0 and "--ui plain" in text, text[-300:])

    print(f"\n{len(failures)} failed" if failures else "\nall passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
