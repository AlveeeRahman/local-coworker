#!/usr/bin/env python3
"""Call tools on a stdio MCP server directly, with no model in the loop.

This separates "the server works" from "the model used it well". Each --call is
sent in order on one connection, so state carries between calls.

Examples:
  mcp-call.py --list -- /path/to/deskdive mcp
  mcp-call.py --call session_status '{}' -- /path/to/deskdive mcp
  mcp-call.py --call browser_navigate '{"url":"https://example.com"}' \\
              --call browser_snapshot '{}' -- node cli.js --headless --isolated
  mcp-call.py --save-images /tmp/shots --call desktop_observe '{}' -- /path/to/deskdive mcp
"""

from __future__ import annotations

import argparse
import base64
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path


class Server:
    def __init__(self, command: list[str]):
        # The server's diagnostics go to a file, not a pipe: an unread pipe fills at 64 KB and
        # the server then blocks forever on its next log line.
        self.errors = tempfile.TemporaryFile()  # noqa: SIM115 - lives as long as the server
        self.process = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.errors)
        self.next_id = 0

    def request(self, method: str, params: dict) -> dict:
        self.next_id += 1
        self._send({"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params})
        while True:
            line = self.process.stdout.readline()
            if not line:
                self.errors.seek(0)
                stderr = self.errors.read().decode(errors="replace")[-600:]
                raise SystemExit(f"server closed the connection during {method}\n{stderr}")
            message = json.loads(line)
            if message.get("id") == self.next_id:
                return message

    def notify(self, method: str) -> None:
        self._send({"jsonrpc": "2.0", "method": method})

    def _send(self, message: dict) -> None:
        self.process.stdin.write(json.dumps(message).encode() + b"\n")
        self.process.stdin.flush()

    def close(self) -> None:
        self.process.stdin.close()
        try:
            self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.kill()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--list", action="store_true", help="print the server's tool names and exit")
    parser.add_argument("--call", nargs=2, action="append", default=[], metavar=("TOOL", "JSON_ARGS"),
                        help="tool name and its JSON arguments; repeat to chain calls")
    parser.add_argument("--save-images", metavar="DIR", help="write image results here as PNG files")
    parser.add_argument("--pause", type=float, default=0.0, help="seconds to wait between calls")
    parser.add_argument("--max-text", type=int, default=1200, help="characters of each text result to print")
    parser.add_argument("command", nargs=argparse.REMAINDER, help="-- followed by the server command")
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("give the server command after --")

    server = Server(command)
    failed = False
    try:
        server.request("initialize", {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "mcp-call", "version": "1"}})
        server.notify("notifications/initialized")
        if args.list:
            for tool in server.request("tools/list", {})["result"]["tools"]:
                print(tool["name"])
            return 0
        for index, (tool, raw) in enumerate(args.call):
            if index and args.pause:
                time.sleep(args.pause)
            started = time.monotonic()
            reply = server.request("tools/call", {"name": tool, "arguments": json.loads(raw)})
            seconds = time.monotonic() - started
            if "error" in reply:
                failed = True
                print(f"[{tool}] ERROR {seconds:.1f}s {json.dumps(reply['error'])[:args.max_text]}")
                continue
            result = reply["result"]
            failed = failed or bool(result.get("isError"))
            print(f"[{tool}] {'TOOL ERROR' if result.get('isError') else 'ok'} {seconds:.1f}s")
            for part_index, part in enumerate(result.get("content", [])):
                if part.get("type") == "text":
                    print("  " + part["text"][:args.max_text].replace("\n", "\n  "))
                elif part.get("type") == "image":
                    data = base64.b64decode(part["data"])
                    note = f"  image {part.get('mimeType')} {len(data)} bytes"
                    if args.save_images:
                        directory = Path(args.save_images)
                        directory.mkdir(parents=True, exist_ok=True)
                        path = directory / f"{index:02d}-{tool}-{part_index}.png"
                        path.write_bytes(data)
                        note += f" -> {path}"
                    print(note)
    finally:
        server.close()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
