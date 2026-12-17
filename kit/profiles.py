"""Launch profiles: how each model is started on this machine's engine.

Hermes (with the kit's patch) reads ``runtimes/llamacpp/launch-profiles.json``.
A profile shipped in ``profiles/`` is used when it was measured on matching
hardware. Otherwise the kit writes an estimated one, marked as such, and
``kit doctor`` says which models still need measuring.
"""

from __future__ import annotations

from pathlib import Path

from .util import KIT_ROOT, load_json

LADDER = (272000, 200000, 131072, 65536, 32768)
MOE_PRESET = {
    "n-gpu-layers": "99", "cpu-moe": "true", "moe-cache-mib": "auto", "moe-cache-margin-mib": "2048",
    "fit": "off", "parallel": "1", "batch-size": "512", "ubatch-size": "512", "cache-ram": "0",
    "cache-type-k": "q8_0", "cache-type-v": "q8_0", "flash-attn": "on", "jinja": "true",
}
DENSE_VISION_PRESET = {
    "fit": "on", "parallel": "1", "cache-type-k": "q8_0", "cache-type-v": "q8_0", "flash-attn": "on", "jinja": "true",
}
GIB = 1 << 30


def fingerprint(hw: dict, engine_tag: str) -> dict:
    gpu = hw.get("gpu") or {}
    ram_gib = hw.get("ram_bytes", 0) / GIB
    return {"gpu": gpu.get("name", ""), "vram_mib": hw.get("vram_mib", 0),
            "ram_gib_rounded": int(round(ram_gib / 8.0) * 8), "cuda": hw.get("toolkit_cuda") or hw.get("driver_cuda", ""),
            "engine_tag": engine_tag}


def _matches(doc: dict, mark: dict) -> bool:
    hardware = doc.get("hardware") or {}
    ram_rounded = int(round(float(hardware.get("ram_gib", 0)) / 8.0) * 8)
    return (hardware.get("gpu") == mark["gpu"] and int(hardware.get("vram_mib", -1)) == int(mark["vram_mib"])
            and ram_rounded == mark["ram_gib_rounded"]
            and str(hardware.get("cuda", "")) == str(mark["cuda"])
            and (doc.get("engine") or {}).get("tag") == mark["engine_tag"])


def shipped(hw: dict, engine_tag: str, folder: Path | None = None) -> dict | None:
    """A measured profile for exactly this hardware and engine, if the kit ships one."""
    mark = fingerprint(hw, engine_tag)
    for path in sorted((folder or KIT_ROOT / "profiles").glob("*.json")):
        doc = load_json(path)
        if _matches(doc, mark):
            return doc
    return None


def estimate_window(total_bytes: int, hw: dict, native: int = 0) -> int:
    """Largest window on the ladder worth trying for a mixture-of-experts model.

    The context cache must sit in VRAM beside the always-used weights. Without a
    header this is a guess: more VRAM allows a longer window, and a model larger
    than RAM gets a shorter one because filling it from disk is slow.
    """
    vram_gib = hw.get("vram_mib", 0) / 1024
    ram = hw.get("ram_bytes", 0)
    if vram_gib >= 20:
        window = 272000
    elif vram_gib >= 16:
        window = 200000
    elif vram_gib >= 12:
        window = 131072
    elif vram_gib >= 8:
        window = 65536
    else:
        window = 32768
    if total_bytes > ram:
        window = min(window, 131072)
    if native:
        window = min(window, native)
    return window


def estimated_entry(model: dict, hw: dict, *, moe: bool, projector_name: str | None, native: int = 0,
                    larger_than_ram: bool = False) -> dict:
    preset = dict(MOE_PRESET if moe else DENSE_VISION_PRESET)
    if moe:
        preset["load-mode"] = "mmap" if larger_than_ram else "none"
    total = sum(item["bytes"] for item in model["files"])
    entry = {"window": estimate_window(total, hw, native) if moe else min(native or 65536, 65536),
             "spilled": True, "preset": preset,
             "capabilities": {"tools": None, "vision": None},
             "cache": {"prefix_reuse": True, "slot_save": False, "lmcache": False},
             "evidence": {"estimated": True, "note": "not measured on this machine; `kit doctor --live` loads the "
                                                    "default model and checks that it answers"}}
    if projector_name:
        entry["projector"] = projector_name
    return entry


def build(hw: dict, engine: dict, installed: list[dict], folder: Path | None = None) -> dict:
    """The launch-profiles document for the installed models.

    ``installed``: dicts with id, files, moe (bool), projector_name, needs_profile,
    native_context and larger_than_ram.
    """
    measured = shipped(hw, engine["tag"], folder) or {}
    known = measured.get("models") or {}
    models = {}
    for item in installed:
        if item["id"] in known:
            entry = dict(known[item["id"]])
            # The measured settings stand; the projector is whichever file is installed here.
            if item.get("projector_name"):
                entry["projector"] = item["projector_name"]
            else:
                entry.pop("projector", None)
            models[item["id"]] = entry
        elif item.get("needs_profile"):
            models[item["id"]] = estimated_entry(
                item, hw, moe=item["moe"], projector_name=item.get("projector_name"),
                native=item.get("native_context", 0), larger_than_ram=item.get("larger_than_ram", False))
    arena = measured.get("router_env") or {
        # A fifth of RAM, between 2 and 12 GiB, for Tandem's pinned expert arena.
        "LLAMA_MOE_ARENA_RESERVE_MIB": str(min(12288, max(2048, int(hw.get("ram_bytes", 0) / GIB * 1024 / 5)))),
        "LLAMA_MOE_TUNE_FILE": "0"}
    gpu = hw.get("gpu") or {}
    return {"schema": 1,
            "engine": {"name": engine.get("name", "tandem.cpp"), "tag": engine["tag"], "commit": engine.get("commit", "")},
            "hardware": {"gpu": gpu.get("name", ""), "vram_mib": hw.get("vram_mib", 0),
                         "ram_gib": int(round(hw.get("ram_bytes", 0) / GIB)),
                         "cuda": hw.get("toolkit_cuda") or hw.get("driver_cuda", "")},
            "router_env": arena, "models": models}
