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


# One cached token costs a key and a value vector per attention head per layer. The cache is
# stored as q8_0, which packs 32 values into 34 bytes.
CACHE_BYTES_PER_VALUE = 34 / 32
# The share of VRAM the context cache may take. Two measured points on the test host (20 GiB):
# a mixture-of-experts model with its experts on the CPU runs with the cache at 60% of VRAM
# (Qwen4 35B-A3B at 272K), and Hermes's own planner gives a dense 27B model a window whose
# cache is 46% (65K), leaving the rest for weights. Nothing wider than that was measured.
MOE_CACHE_SHARE = 0.62
DENSE_CACHE_SHARE = 0.50


def cache_bytes_per_token(header: dict) -> int:
    """Bytes of context cache one token costs, from a model header. 0 when the header does not
    say (some architectures give a different head count per layer; those fall back to a guess)."""
    try:
        layers, heads = int(header.get("layers") or 0), header.get("kv_heads")
        if not layers or not isinstance(heads, int) or heads <= 0:
            return 0
        width = int(header.get("key_length") or 0) + int(header.get("value_length") or 0)
        return int(layers * heads * width * CACHE_BYTES_PER_VALUE)
    except (TypeError, ValueError):
        return 0


def fitted_window(per_token: int, hw: dict, native: int, moe: bool) -> int:
    """The largest window on the ladder whose cache fits beside the model in VRAM."""
    budget = hw.get("vram_mib", 0) * (1 << 20) * (MOE_CACHE_SHARE if moe else DENSE_CACHE_SHARE)
    for window in LADDER:
        if (not native or window <= native) and per_token * window <= budget:
            return window
    return min(LADDER[-1], native) if native else LADDER[-1]


def estimate_window(total_bytes: int, hw: dict, native: int = 0, per_token: int = 0, moe: bool = True) -> int:
    """Largest window on the ladder worth trying.

    The context cache must sit in VRAM beside the always-used weights. When the
    model's header says what a token costs, that is worked out. Without it this
    is a guess: more VRAM allows a longer window. Either way a model larger
    than RAM gets a shorter one, because filling it from disk is slow.
    """
    if per_token:
        window = fitted_window(per_token, hw, native, moe)
        return min(window, 131072) if total_bytes > hw.get("ram_bytes", 0) else window
    if not moe:
        return min(native or 65536, 65536)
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
                    larger_than_ram: bool = False, per_token: int = 0, requested: int | None = None) -> dict:
    preset = dict(MOE_PRESET if moe else DENSE_VISION_PRESET)
    if moe:
        preset["load-mode"] = "mmap" if larger_than_ram else "none"
    total = sum(item["bytes"] for item in model["files"])
    fitted = estimate_window(total, hw, native, per_token, moe)
    window = min(requested, native) if requested and native else (requested or fitted)
    how = (f"window of {window} chosen at install" + (f" (the estimate for this machine was {fitted})"
                                                      if window != fitted else "")) if requested else (
        "window worked out from the model's header and this machine's VRAM" if per_token
        else "window guessed from this machine's VRAM; the model's header did not say what a token costs")
    entry = {"window": window,
             "spilled": True, "preset": preset,
             "capabilities": {"tools": None, "vision": None},
             "cache": {"prefix_reuse": True, "slot_save": False, "lmcache": False},
             "evidence": {"estimated": True, "note": how + ". Not measured on this machine; `kit doctor --live` "
                                                    "loads the default model and checks that it answers"}}
    if projector_name:
        entry["projector"] = projector_name
    return entry


def build(hw: dict, engine: dict, installed: list[dict], folder: Path | None = None,
          requested: int | None = None, per_model: dict | None = None) -> dict:
    """The launch-profiles document for the installed models.

    ``installed``: dicts with id, files, moe (bool), projector_name, needs_profile,
    native_context, cache_per_token and larger_than_ram. ``requested`` is a window
    the user chose: it is given to every model, up to what each was trained for,
    and replaces a measured or estimated one. ``per_model`` does the same for
    single models, by id, and wins over ``requested``.
    """
    every, per_model = requested, per_model or {}
    measured = shipped(hw, engine["tag"], folder) or {}
    known = measured.get("models") or {}
    models = {}
    for item in installed:
        requested = per_model.get(item["id"]) or every
        if item["id"] in known:
            entry = dict(known[item["id"]])
            # The measured settings stand; the projector is whichever file is installed here.
            if item.get("projector_name"):
                entry["projector"] = item["projector_name"]
            else:
                entry.pop("projector", None)
            if requested:
                native = item.get("native_context", 0)
                chosen = min(requested, native) if native else requested
                if chosen != entry.get("window"):
                    entry["evidence"] = {"estimated": True, "note": f"window of {chosen} chosen at install; the "
                                         f"settings were measured at {entry.get('window')}"}
                    entry["window"] = chosen
            models[item["id"]] = entry
        elif item.get("needs_profile") or requested:
            models[item["id"]] = estimated_entry(
                item, hw, moe=item["moe"], projector_name=item.get("projector_name"),
                native=item.get("native_context", 0), larger_than_ram=item.get("larger_than_ram", False),
                per_token=item.get("cache_per_token", 0), requested=requested)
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
