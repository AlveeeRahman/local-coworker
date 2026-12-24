#!/usr/bin/env python3
"""Speak a text file with Qwen3-TTS (voice clone model) and write a WAV file.

Run with the Python of tools/qwen3-tts/venv. Qwen3-TTS only produces speech:
it does not transcribe audio and does not read images.

The Base model has no built-in voice. It copies the voice of a short reference
clip, so it needs that clip and the exact words spoken in it.

Examples:
  qwen3-tts-say.py --text-file in.txt --out out.wav
  qwen3-tts-say.py --text-file in.txt --out out.wav --device cuda:0
  qwen3-tts-say.py --text-file in.txt --out out.wav --voice me.wav --voice-text me.txt
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import soundfile
import torch
from qwen_tts import Qwen3TTSModel

HERMES_HOME = Path(os.environ.get("HERMES_HOME") or Path(__file__).resolve().parents[1])
SPEECH = HERMES_HOME / "models" / "speech"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--text-file", required=True, type=Path, help="UTF-8 text to speak")
    parser.add_argument("--out", required=True, type=Path, help="WAV file to write")
    parser.add_argument("--model", type=Path, default=SPEECH / "Qwen3-TTS-12Hz-1.7B-Base")
    parser.add_argument("--voice", type=Path, default=SPEECH / "voices" / "default.wav",
                        help="reference clip whose voice is copied")
    parser.add_argument("--voice-text", type=Path, default=SPEECH / "voices" / "default.txt",
                        help="the exact words spoken in the reference clip")
    parser.add_argument("--language", default="English")
    parser.add_argument("--device", default="cpu", help="cpu or cuda:0 (default: cpu, the GPU holds the chat model)")
    parser.add_argument("--json", action="store_true", help="print timings as one JSON object")
    args = parser.parse_args()

    for path in (args.text_file, args.model, args.voice, args.voice_text):
        if not path.exists():
            print(f"missing: {path}", file=sys.stderr)
            return 2
    text = args.text_file.read_text(encoding="utf-8").strip()
    if not text:
        print(f"nothing to say: {args.text_file} is empty", file=sys.stderr)
        return 2

    on_gpu = args.device.startswith("cuda")
    if on_gpu and not torch.cuda.is_available():
        print("this PyTorch build cannot use the GPU here; run with --device cpu", file=sys.stderr)
        return 2

    started = time.monotonic()
    model = Qwen3TTSModel.from_pretrained(
        str(args.model), device_map=args.device, dtype=torch.bfloat16 if on_gpu else torch.float32)
    loaded = time.monotonic()
    waves, rate = model.generate_voice_clone(
        text=text, language=args.language, ref_audio=str(args.voice),
        ref_text=args.voice_text.read_text(encoding="utf-8").strip())
    done = time.monotonic()
    soundfile.write(str(args.out), waves[0], rate)

    audio_seconds = len(waves[0]) / rate
    if args.json:
        print(json.dumps({
            "device": args.device, "load_s": round(loaded - started, 1),
            "generate_s": round(done - loaded, 1), "audio_s": round(audio_seconds, 1),
            "seconds_per_audio_second": round((done - loaded) / max(audio_seconds, 0.01), 2)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
