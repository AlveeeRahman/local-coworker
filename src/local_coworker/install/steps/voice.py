"""Setup steps: spoken replies and voice typing."""

from __future__ import annotations

from pathlib import Path

from ...handlers.errors import CoworkerError
from ...utils.system import human, safe_text, say, step, warn, which
from ..context import Context
from .common import fetch_file, locked_environment, shell_word

TTS_ENGINES = {
    "qwen3-tts": "Qwen3-TTS 1.7B: natural, copies a voice from a short clip. 4 GB, slower than real time on a CPU",
    "piper": "Piper: clear and fast on any CPU, about 80 MB with a voice",
    "kittentts": "KittenTTS: the smallest, 25 to 80 MB, for weak hardware",
}


ASR_ENGINES = {
    "nemotron": "Nemotron streaming 0.6B: English, punctuated, about 2 s per sentence on a CPU. 730 MB",
    "whisper-base": "Whisper base: many languages, light. 150 MB",
    "whisper-small": "Whisper small: many languages, more accurate. 500 MB",
    "whisper-medium": "Whisper medium: better again, slow without a spare GPU. 1.5 GB",
    "whisper-large-v3-turbo": "Whisper large-v3 turbo: the most accurate here. 1.6 GB, wants 6 GB of free memory",
}


def set_up_voice(ctx: Context) -> None:
    engine = ctx.options.get("tts") or "qwen3-tts"
    if engine not in TTS_ENGINES:
        raise CoworkerError(f"unknown speech engine '{engine}'. Choose from: " + ", ".join(TTS_ENGINES))
    if engine != "qwen3-tts":
        step(f"Spoken replies ({engine})")
        # Hermes ships and pins these two engines itself.
        done = ctx.hermes("tools", "post-setup", engine, check=False, capture=True)
        if done is not None and done.returncode != 0:
            raise CoworkerError(f"Hermes could not install {engine}:\n" + (done.stdout or "").strip()[-600:])
        ctx.merge_config({"set": {"tts": {"provider": engine}}})
        ctx.mark("voice", engine=engine)
        return
    step("Spoken replies (Qwen3-TTS)")
    pin = ctx.pins["qwen-tts"]
    venv = ctx.root / "tools" / "qwen3-tts" / "venv"
    # The default torch wheel may target a newer CUDA than the driver. Speech runs on the CPU on
    # purpose: the chat model fills the GPU.
    locked_environment(ctx, venv, pin)
    weights = ctx.root / "models" / "speech" / "Qwen3-TTS-12Hz-1.7B-Base"
    source = ctx.options.get("voice_weights")
    if source:
        ctx.runner.link(Path(source).expanduser(), weights)
    else:
        say(f"  {pin['weights']} at {pin['revision'][:10]} ({human(sum(item['bytes'] for item in pin['files']))})")
        # Every file, every run: complete files are skipped, so an interrupted download is finished.
        for item in pin["files"]:
            relative = Path(item["path"])
            if relative.is_absolute() or ".." in relative.parts:
                raise CoworkerError(f"refusing the path {safe_text(item['path'])!r} pinned for {pin['weights']}")
            fetch_file(ctx, pin["weights"], pin["revision"], item, weights / relative)
    voices = ctx.root / "models" / "speech" / "voices"
    clip, words = ctx.options.get("voice_clip"), ctx.options.get("voice_words")
    if clip and words:
        ctx.runner.copy(Path(clip).expanduser(), voices / "default.wav")
        ctx.runner.write(voices / "default.txt", words.strip() + "\n")
    elif not (voices / "default.wav").exists():
        warn("Qwen3-TTS has no built-in voice. Record a clip of a few seconds, save it as "
             f"{voices / 'default.wav'}, and put its exact words in {voices / 'default.txt'}. "
             "Spoken replies stay silent until then.")
    command = (f"{shell_word(venv / 'bin' / 'python')} {shell_word(ctx.root / 'bin' / 'qwen3-tts-say.py')} "
               "--text-file {input_path} --out {output_path}")
    ctx.merge_config({"set": {"tts": {"provider": "qwen3-tts", "providers": {"qwen3-tts": {
        "type": "command", "command": command, "output_format": "wav", "timeout": 900}}}}})
    ctx.mark("voice", engine="qwen3-tts")


def ffmpeg_path(ctx: Context) -> str:
    """Hermes ships ffmpeg; fall back to the system one."""
    found = sorted((ctx.root / "tools").glob("ffmpeg-*/bin/ffmpeg"))
    return str(found[-1]) if found else (which("ffmpeg") or "ffmpeg")


def set_up_listen(ctx: Context) -> None:
    engine = ctx.options.get("asr") or "nemotron"
    if engine not in ASR_ENGINES:
        raise CoworkerError(f"unknown speech recogniser '{engine}'. Choose from: " + ", ".join(ASR_ENGINES))
    # Qwen3-TTS only speaks. Listening is a separate model.
    if engine.startswith("whisper-"):
        step(f"Voice typing ({engine})")
        done = ctx.hermes("tools", "post-setup", "faster_whisper", check=False, capture=True)
        if done is not None and done.returncode != 0:
            raise CoworkerError("Hermes could not install its local speech-to-text package:\n"
                           + (done.stdout or "").strip()[-600:])
        ctx.merge_config({"set": {"stt": {"enabled": True, "provider": "local",
                                          "local": {"model": engine[len("whisper-"):]}}}})
    else:
        step("Voice typing (Nemotron streaming ASR)")
        pin = ctx.pins["nemotron-asr"]
        venv = ctx.root / "tools" / "asr" / "venv"
        python = venv / "bin" / "python"
        locked_environment(ctx, venv, pin)
        model = ctx.root / "models" / "speech" / "nemotron-asr"
        say(f"  model licence: {pin['licence']}")
        say(f"                 {pin['licence_url']}")
        for item in pin["files"]:
            fetch_file(ctx, pin["repo"], pin["revision"], item, model / item["path"])
        ctx.runner.copy(ctx.project / "agent" / "scripts" / "nemo-asr.py", ctx.root / "bin" / "nemo-asr.py", mode=0o755)
        ctx.runner.copy(ctx.project / "agent" / "scripts" / "dictation_text.py", ctx.root / "bin" / "dictation_text.py",
                        mode=0o644)
        dictionary = ctx.root / "voice-dictionary.txt"
        if ctx.runner.dry_run or not dictionary.exists():
            ctx.runner.write(dictionary, "# Words the recogniser gets wrong, one rule per line:  heard => written\n"
                                         "# hermes agent => Hermes Agent\n")
        command = (f"{shell_word(python)} {shell_word(ctx.root / 'bin' / 'nemo-asr.py')} --model-dir {shell_word(model)} "
                   f"--ffmpeg {shell_word(ffmpeg_path(ctx))} --input {{input_path}} --out {{output_path}}")
        ctx.merge_config({"set": {"stt": {"enabled": True, "provider": "nemotron", "providers": {"nemotron": {
            "type": "command", "command": command, "output_format": "txt", "timeout": 120}}}}})
    if not ctx.runner.dry_run and not (which("arecord") or which("pw-record") or which("parecord")):
        warn("no recording tool was found. Voice typing needs a working microphone and PortAudio "
             "(Ubuntu: sudo apt install libportaudio2).")
    say("  in the chat, turn it on with /voice on. What you say becomes the message, so it can also")
    say("  steer the browser and the desktop.")
    ctx.mark("listen", engine=engine)
