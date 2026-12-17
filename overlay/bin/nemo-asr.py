#!/usr/bin/env python3
"""Transcribe an audio file with the Nemotron streaming speech model, on the CPU.

    nemo-asr.py --model-dir DIR --input AUDIO [--out FILE] [--commands]

The model is NVIDIA's nemotron-speech-streaming-en-0.6b exported to ONNX: a
cache-aware Conformer encoder, an LSTM predictor and an RNN-T joint. English
only. Needs onnxruntime and numpy, and ffmpeg to read the audio.

Hermes calls this as a command-type speech-to-text provider. The transcript is
written to --out, or printed.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dictation_text  # noqa: E402

MAX_SECONDS = 30 * 60   # a guard against being handed something that is not a voice note


def read_audio(path: Path, rate: int, ffmpeg: str) -> np.ndarray:
    """Mono float32 samples at ``rate``, decoded by ffmpeg from any container."""
    done = subprocess.run(
        [ffmpeg, "-nostdin", "-v", "error", "-i", str(path), "-t", str(MAX_SECONDS),
         "-f", "f32le", "-acodec", "pcm_f32le", "-ac", "1", "-ar", str(rate), "pipe:1"],
        capture_output=True, timeout=300)
    if done.returncode != 0:
        raise SystemExit("ffmpeg could not read the audio: " + done.stderr.decode("utf-8", "replace").strip()[-300:])
    return np.frombuffer(done.stdout, dtype=np.float32).copy()


def mel_filters(rate: int, n_fft: int, n_mels: int, fmin: float, fmax: float) -> np.ndarray:
    """Slaney-scale triangular filters with area normalisation, as librosa builds them."""
    def to_mel(hz):
        hz = np.asarray(hz, dtype=np.float64)
        linear = hz / (200.0 / 3)
        log_region = hz >= 1000.0
        return np.where(log_region, 15.0 + np.log(np.maximum(hz, 1e-10) / 1000.0) / (np.log(6.4) / 27.0), linear)

    def to_hz(mel):
        mel = np.asarray(mel, dtype=np.float64)
        return np.where(mel >= 15.0, 1000.0 * np.exp((np.log(6.4) / 27.0) * (mel - 15.0)), mel * (200.0 / 3))

    bins = np.linspace(0, rate / 2, n_fft // 2 + 1)
    edges = to_hz(np.linspace(to_mel(fmin), to_mel(fmax), n_mels + 2))
    widths = np.diff(edges)
    ramps = edges[:, None] - bins[None, :]
    lower = -ramps[:-2] / widths[:-1, None]
    upper = ramps[2:] / widths[1:, None]
    filters = np.maximum(0, np.minimum(lower, upper))
    filters *= (2.0 / (edges[2:] - edges[:-2]))[:, None]
    return filters.astype(np.float32)


def log_mel(samples: np.ndarray, cfg: dict) -> np.ndarray:
    """(frames, mels) log-mel features, matching the model's training front end."""
    n_fft, hop, win = cfg["fft_size"], cfg["hop_length"], cfg["win_length"]
    signal = np.concatenate([samples[:1], samples[1:] - cfg["preemph"] * samples[:-1]]) if samples.size else samples
    signal = np.pad(signal, (n_fft // 2, n_fft // 2))
    window = np.zeros(n_fft, dtype=np.float32)
    start = (n_fft - win) // 2
    window[start:start + win] = np.hanning(win).astype(np.float32)
    count = 1 + (signal.size - n_fft) // hop
    if count <= 0:
        return np.zeros((0, cfg["num_mels"]), dtype=np.float32)
    index = np.arange(n_fft)[None, :] + hop * np.arange(count)[:, None]
    power = np.abs(np.fft.rfft(signal[index] * window, axis=1)) ** 2
    mel = power.astype(np.float32) @ mel_filters(cfg["sample_rate"], n_fft, cfg["num_mels"], 0.0, cfg["sample_rate"] / 2).T
    return np.log(mel + cfg["log_eps"]).astype(np.float32)


class Recogniser:
    def __init__(self, model_dir: Path, threads: int = 0):
        import onnxruntime as ort

        self.cfg = json.loads((model_dir / "genai_config.json").read_text(encoding="utf-8"))["model"]
        options = ort.SessionOptions()
        options.log_severity_level = 3
        if threads:
            options.intra_op_num_threads = threads
        load = lambda name: ort.InferenceSession(str(model_dir / self.cfg[name]["filename"]), options,  # noqa: E731
                                                 providers=["CPUExecutionProvider"])
        self.encoder, self.decoder, self.joiner = load("encoder"), load("decoder"), load("joiner")
        self.vocab = (model_dir / "vocab.txt").read_text(encoding="utf-8").split("\n")
        self.blank = int(self.cfg["blank_id"])
        shapes = {item.name: item.shape for item in self.encoder.get_inputs()}
        self.window = int(shapes["audio_signal"][1])                 # frames the encoder takes per step
        self.lookback = int(self.cfg["pre_encode_cache_size"])       # of which this many are the previous step's tail
        self.step = self.window - self.lookback
        self.cache_shapes = (shapes["cache_last_channel"], shapes["cache_last_time"])

    def _predict(self, token: int, h, c):
        out, h, c = self.decoder.run(None, {"targets": np.array([[token]], dtype=np.int64), "h_in": h, "c_in": c})
        return out.transpose(0, 2, 1), h, c          # (batch, 640, 1) -> (batch, 1, 640)

    def transcribe(self, samples: np.ndarray) -> str:
        features = log_mel(samples, self.cfg)
        if features.shape[0] == 0:
            return ""
        floor = float(np.log(self.cfg["log_eps"]))
        channel = np.zeros(self.cache_shapes[0], dtype=np.float32)
        time = np.zeros(self.cache_shapes[1], dtype=np.float32)
        channel_len = np.zeros(1, dtype=np.int64)
        hidden = int(self.cfg["decoder"]["hidden_size"])
        layers = int(self.cfg["decoder"]["num_hidden_layers"])
        h = np.zeros((layers, 1, hidden), dtype=np.float32)
        c = np.zeros((layers, 1, hidden), dtype=np.float32)
        predicted, h, c = self._predict(self.blank, h, c)
        tail = np.zeros((self.lookback, features.shape[1]), dtype=np.float32)
        tokens: list[int] = []
        limit = int(self.cfg["max_symbols_per_step"])
        for start in range(0, features.shape[0], self.step):
            chunk = features[start:start + self.step]
            valid = chunk.shape[0]
            if valid < self.step:
                chunk = np.concatenate([chunk, np.full((self.step - valid, chunk.shape[1]), floor, dtype=np.float32)])
            frames = np.concatenate([tail, chunk])[None, :, :]
            encoded, lengths, channel, time, channel_len = self.encoder.run(None, {
                "audio_signal": frames, "length": np.array([self.lookback + valid], dtype=np.int64),
                "cache_last_channel": channel, "cache_last_time": time, "cache_last_channel_len": channel_len})
            tail = chunk[-self.lookback:]
            for t in range(min(int(lengths[0]), encoded.shape[1])):
                frame = encoded[:, t:t + 1, :]
                for _ in range(limit):
                    logits = self.joiner.run(None, {"encoder_output": frame, "decoder_output": predicted})[0]
                    token = int(np.argmax(logits[0, 0, 0]))
                    if token == self.blank:
                        break
                    tokens.append(token)
                    predicted, h, c = self._predict(token, h, c)
        pieces = "".join(self.vocab[token] for token in tokens if 0 <= token < len(self.vocab))
        return pieces.replace("▁", " ").strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model-dir", required=True, type=Path)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--ffmpeg", default=os.environ.get("FFMPEG") or shutil.which("ffmpeg") or "ffmpeg")
    parser.add_argument("--threads", type=int, default=0)
    parser.add_argument("--raw", action="store_true", help="print the recogniser's text with no tidying")
    parser.add_argument("--commands", action="store_true", help='turn spoken "new line", "comma", ... into text')
    args = parser.parse_args()
    if not args.input.is_file():
        raise SystemExit(f"no such audio file: {args.input}")
    recogniser = Recogniser(args.model_dir, args.threads)
    text = recogniser.transcribe(read_audio(args.input, int(recogniser.cfg["sample_rate"]), args.ffmpeg))
    if not args.raw:
        home = Path(os.environ.get("HERMES_HOME") or Path(__file__).resolve().parents[1])
        text = dictation_text.process(text, dictation_text.load_dictionary(home / "voice-dictionary.txt"), args.commands)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
