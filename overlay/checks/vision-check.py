#!/usr/bin/env python3
"""Check that a model on the managed router reads images, and time its decode.

Sends two generated PNGs to the router's chat endpoint and compares the reply
with what was drawn. Uses only the standard library, so it runs before any
Python packages are installed.

Examples:
  vision-check.py                                  # default model from config.yaml
  vision-check.py --model Qwen4-35B-A3B-UD-IQ4_XS
  vision-check.py --model Qwen3.8-27B-UD-Q4_K_M --decode-only
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import struct
import sys
import time
import urllib.error
import urllib.request
import zlib
from pathlib import Path

HERMES_HOME = Path(os.environ.get("HERMES_HOME") or Path(__file__).resolve().parents[1])
RED, BLUE, GREEN, WHITE, BLACK = (220, 30, 30), (30, 60, 220), (30, 170, 60), (255, 255, 255), (0, 0, 0)


def png(width: int, height: int, pixel) -> bytes:
    """Encode an RGB image. ``pixel(x, y)`` returns the colour of one pixel."""
    rows = b"".join(
        b"\x00" + bytes(c for x in range(width) for c in pixel(x, y)) for y in range(height))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(rows, 6)) + chunk(b"IEND", b""))


def halves() -> bytes:
    return png(256, 256, lambda x, y: RED if x < 128 else BLUE)


def squares() -> bytes:
    """Three green squares in a row on white."""
    def pixel(x: int, y: int):
        inside = 96 <= y < 160 and any(left <= x < left + 64 for left in (32, 160, 288))
        return GREEN if inside else WHITE
    return png(384, 256, pixel)


def endpoint() -> tuple[str, str]:
    state = json.loads((HERMES_HOME / "runtimes/llamacpp/server.json").read_text())
    key = (HERMES_HOME / "runtimes/llamacpp/.api_key").read_text().strip()
    return state["base_url"].removesuffix("/v1"), key


def default_model() -> str:
    for line in (HERMES_HOME / "config.yaml").read_text().splitlines():
        text = line.strip()
        if text.startswith("default:"):
            return text.split(":", 1)[1].strip().strip("\"'")
    raise SystemExit("no model.default in config.yaml; pass --model")


def chat(base: str, key: str, model: str, content, max_tokens: int, timeout: int) -> dict:
    body = {
        "model": model,
        "messages": [{"role": "user", "content": content}],
        "max_tokens": max_tokens,
        "temperature": 0,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    request = urllib.request.Request(
        f"{base}/v1/chat/completions", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        raise SystemExit(f"router returned {exc.code}: {exc.read().decode(errors='replace')[:400]}")


def image_part(data: bytes) -> dict:
    return {"type": "image_url",
            "image_url": {"url": "data:image/png;base64," + base64.b64encode(data).decode()}}


def reply_text(response: dict) -> str:
    message = response["choices"][0]["message"]
    return (message.get("content") or "").strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", help="router model id (default: model.default in config.yaml)")
    parser.add_argument("--decode-only", action="store_true", help="skip the image checks; only time decode")
    parser.add_argument("--timeout", type=int, default=1800, help="seconds to wait per request, load included")
    parser.add_argument("--json", action="store_true", help="print one JSON object instead of text")
    args = parser.parse_args()

    base, key = endpoint()
    model = args.model or default_model()
    result: dict = {"model": model, "checks": []}

    started = time.monotonic()
    decode = chat(base, key, model, "Write about 150 words on how suspension bridges carry load.",
                  220, args.timeout)
    timings = decode.get("timings") or {}
    result["decode_tok_s"] = round(timings.get("predicted_per_second", 0.0), 1)
    result["decode_tokens"] = timings.get("predicted_n")
    result["first_request_s"] = round(time.monotonic() - started, 1)

    if not args.decode_only:
        cases = [
            ("halves", halves(),
             "This image has a left half and a right half. Reply with only the two colours, left first.",
             lambda t: "red" in t and "blue" in t and t.index("red") < t.index("blue")),
            ("squares", squares(),
             "How many green squares are in this image? Reply with only the number.",
             lambda t: "3" in t or "three" in t),
        ]
        for name, data, question, passed in cases:
            started = time.monotonic()
            response = chat(base, key, model, [{"type": "text", "text": question}, image_part(data)],
                            2000, args.timeout)
            text = reply_text(response)
            usage = response.get("usage") or {}
            result["checks"].append({
                "name": name, "pass": bool(passed(text.lower())), "reply": text[:120],
                "prompt_tokens": usage.get("prompt_tokens"),
                "seconds": round(time.monotonic() - started, 1)})

    ok = all(check["pass"] for check in result["checks"])
    result["pass"] = ok
    if args.json:
        print(json.dumps(result))
    else:
        print(f"{model}: decode {result['decode_tok_s']} tok/s over {result['decode_tokens']} tokens "
              f"(first request {result['first_request_s']} s)")
        for check in result["checks"]:
            print(f"  {'PASS' if check['pass'] else 'FAIL'} {check['name']}: {check['reply']!r} "
                  f"({check['prompt_tokens']} prompt tokens, {check['seconds']} s)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
