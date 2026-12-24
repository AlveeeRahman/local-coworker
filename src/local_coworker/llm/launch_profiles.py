"""Launch profiles: how each model is started on this machine's engine.

Hermes (with Local Coworker's patch) reads ``runtimes/llamacpp/launch-profiles.json``.
A profile shipped in ``config/hardware/`` is used when it was measured on matching
hardware. Otherwise Local Coworker writes an estimated one, marked as such, and
``local-coworker doctor`` says which models still need measuring.
"""

from __future__ import annotations

from pathlib import Path

from ..utils.system import CONFIG, load_json

LADDER = (272000, 200000, 131072, 65536, 32768)
# `parallel`, `ctx-size` and `kv-unified` are not listed: the patched Hermes sets them from `window`
# and `slots`, so that every conversation has the whole window to itself.
MOE_PRESET = {
    "n-gpu-layers": "99", "cpu-moe": "true", "moe-cache-mib": "auto", "moe-cache-margin-mib": "2048",
    "fit": "off", "batch-size": "512", "ubatch-size": "512", "cache-ram": "0",
    "cache-type-k": "q8_0", "cache-type-v": "q8_0", "flash-attn": "on", "jinja": "true",
}
DENSE_VISION_PRESET = {
    "fit": "on", "cache-type-k": "q8_0", "cache-type-v": "q8_0", "flash-attn": "on", "jinja": "true",
}
GIB = 1 << 30
STOCK = {"name": "stock", "tag": "stock", "commit": ""}      # Hermes's own engine: the patched Hermes knows this tag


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
    """A measured profile for exactly this hardware and engine, if Local Coworker ships one."""
    mark = fingerprint(hw, engine_tag)
    for path in sorted((folder or CONFIG / "hardware").glob("*.json")):
        doc = load_json(path)
        if _matches(doc, mark):
            return doc
    return None


# What Local Coworker suggests for every model, up to what the model was trained for.
SUGGESTED = 272000
# The cache is stored as q8_0, which packs 32 values into 34 bytes; draft layers use 16-bit values.
CACHE_BYTES_PER_VALUE = 34 / 32
DRAFT_BYTES_PER_VALUE = 2
# The share of VRAM the context may take. Measured on a 20 GiB card: Qwen4 35B-A3B with its experts
# in RAM holds two conversations of 272K (35% of VRAM) and does not load with four (69%); a dense
# 27B runs at 262K with its cache at 43% and part of its layers on the CPU.
CACHE_SHARE = 0.50
# Kept free on a dense model that fits the card whole: compute buffers, the desktop and a projector.
DENSE_RESERVE = 2 * GIB
# More conversations than this at once only split the GPU's speed further.
MAX_SLOTS = 4
# Host RAM for finished conversations, so a swarm larger than the slots does not re-read its prompts.
PROMPT_CACHE_MIB = 8192
RULE = 2          # raised when the cost rule changes, so stored numbers are worked out again


def cache_bytes_per_token(header: dict) -> int:
    """Bytes of GPU memory one token of context costs, from ``gguf.profile``. 0 when unknown."""
    try:
        body, draft = int(header.get("cached_values") or 0), int(header.get("draft_values") or 0)
    except (TypeError, ValueError):
        return 0
    return int(body * CACHE_BYTES_PER_VALUE + draft * DRAFT_BYTES_PER_VALUE) if body > 0 else 0


def suggested_window(native: int = 0) -> int:
    """272K, or the most the model was trained for when that is less."""
    return min(SUGGESTED, native) if native else SUGGESTED


def fitted_window(per_token: int, hw: dict, native: int = 0, larger_than_ram: bool = False) -> int:
    """The largest window whose cache stays inside its share of VRAM: the suggestion when it fits,
    else the next size down. Without a known cost it is a guess from the card's size."""
    top = suggested_window(native)
    if larger_than_ram:
        top = min(top, 131072)        # filling it means reading the model from disk
    sizes = [top] + [size for size in LADDER if size < top]
    if per_token:
        budget = hw.get("vram_mib", 0) * (1 << 20) * CACHE_SHARE
        return next((size for size in sizes if per_token * size <= budget), sizes[-1])
    vram_gib = hw.get("vram_mib", 0) / 1024
    guess = next((size for limit, size in ((19, 272000), (15, 200000), (11, 131072), (7, 65536)) if vram_gib >= limit),
                 LADDER[-1])
    return min(guess, top)


def slots_for(window: int, per_token: int, hw: dict, *, total_bytes: int, moe: bool, worker: bool = True) -> int:
    """How many conversations can each hold ``window`` at once, in memory of their own.

    The worker model gets as many as fit: a swarm needs them. A mixture of experts keeps its
    experts in RAM, so its cache may use the whole share. A dense main model gets one. It has one
    conversation to hold, and the memory is better left free for the desktop and for images.
    """
    if not per_token or window <= 0 or not (worker or moe):
        return 1
    vram = hw.get("vram_mib", 0) * (1 << 20)
    room = vram * CACHE_SHARE if moe else vram - DENSE_RESERVE - total_bytes
    return max(1, min(MAX_SLOTS, int(room // (per_token * window))))


def plan(model: dict, hw: dict, *, requested: int | None = None) -> dict:
    """Window and slots for one installed model, with the reason in words."""
    native, per_token = model.get("native_context", 0), model.get("cache_per_token", 0)
    total = sum(item["bytes"] for item in model["files"])
    moe = bool(model.get("moe"))
    fitted = fitted_window(per_token, hw, native, model.get("larger_than_ram", False))
    window = min(requested, native) if requested and native else (requested or fitted)
    slots = slots_for(window, per_token, hw, total_bytes=total, moe=moe, worker=bool(model.get("worker")))
    if requested:
        note = f"window of {window} chosen by the user" + (f" (this machine's estimate is {fitted})" if window != fitted else "")
    elif per_token:
        note = "window worked out from the model's header and this machine's VRAM"
    else:
        note = "window guessed from this machine's VRAM; the model's header does not say what a token costs"
    return {"window": window, "slots": slots, "fitted": fitted, "note": note,
            "cache_gib": round(per_token * window * slots / GIB, 1)}


def estimated_entry(model: dict, hw: dict, *, requested: int | None = None) -> dict:
    """A launch profile for a model nobody measured on this machine.

    A mixture of experts, and a model Hermes does not know that reads images, get every launch
    option here. For any other dense model only the window and the slots are set: Hermes's own
    plan for the rest is good, and stays.
    """
    chosen = plan(model, hw, requested=requested)
    moe = bool(model.get("moe"))
    entry = {"window": chosen["window"], "slots": chosen["slots"]}
    if moe or model.get("needs_profile"):
        preset = dict(MOE_PRESET if moe else DENSE_VISION_PRESET)
        if moe:
            preset["load-mode"] = "mmap" if model.get("larger_than_ram") else "none"
        entry["preset"] = preset
    if chosen["slots"] > 1:
        entry["cache-ram"] = PROMPT_CACHE_MIB
        if "preset" in entry:
            entry["preset"]["cache-ram"] = str(PROMPT_CACHE_MIB)
    entry.update({
        "spilled": True,
        "capabilities": {"tools": None, "vision": None},
        "cache": {"prefix_reuse": True, "slot_save": False, "lmcache": False},
        "evidence": {"estimated": True, "note": chosen["note"] + ". Not measured on this machine: `local-coworker doctor --models` "
                                                "loads each model and tests it"}})
    if model.get("projector_name"):
        entry["projector"] = model["projector_name"]
    return entry


def stock_entry(model: dict, hw: dict, *, requested: int | None = None) -> dict:
    """A launch profile for Hermes's own engine: the window and how many conversations get one, never Tandem's options.

    A mixture of experts keeps the window Hermes plans for it, one conversation at a time, unless the user chose
    a window: Hermes places its parts for the planned size, and a larger one may not start.
    """
    entry = estimated_entry({**model, "moe": False, "needs_profile": False}, hw, requested=requested)
    if model.get("moe") and not requested:
        return {"capabilities": entry["capabilities"]}
    return entry


def tools_off_reason(record: dict) -> str:
    """Why an installed model gets no tools, in words for the user."""
    if record.get("tools") == "off":
        return "you turned them off"
    test = record.get("test") or {}
    return f"in the model test of {test.get('date', 'an unknown day')} " + (test.get("tools_why") or "it did not call a tool when asked to")


def apply_test(entry: dict, item: dict, stock: bool = False) -> None:
    """Put what `local-coworker doctor --models` found on this machine into a launch profile."""
    if item.get("max_slots"):
        entry["slots"] = min(int(entry.get("slots") or 1), int(item["max_slots"]))
    test, choice = item.get("test") or {}, item.get("tools")
    if "window" in test:
        # What a model can do does not depend on its window.
        entry["capabilities"] = {"tools": test.get("tools"), "vision": test.get("vision")}
    if choice in ("on", "off"):              # the user's word counts for more than the test's
        entry["capabilities"] = {**(entry.get("capabilities") or {}), "tools": choice == "on"}
    if (entry.get("capabilities") or {}).get("tools") is False:
        # Hermes shows this in the chat: tools never go away without a word.
        entry["capabilities"]["tools_note"] = tools_off_reason(item)
    if "window" not in test or "window" not in entry:
        return
    if "engine" in test and bool(test["engine"]) == stock:
        return                               # measured on the other engine, which needs other amounts of memory
    if test["window"] == entry["window"] and test["slots"] == entry["slots"]:
        entry["evidence"] = {key: test[key] for key in
                             ("load_s", "free_vram_mib", "decode_tok_s", "conversations", "full_window") if key in test}
        entry["evidence"]["measured"] = test["date"]


def build(hw: dict, engine: dict, installed: list[dict], folder: Path | None = None,
          requested: int | None = None, per_model: dict | None = None) -> dict:
    """The launch-profiles document for the installed models.

    Every model gets one. Without it the engine opens four slots over one shared window, and
    parallel agents run out of context at a quarter of the size they were promised.

    ``installed``: dicts with id, files, moe (bool), projector_name, needs_profile,
    native_context, cache_per_token and larger_than_ram. ``requested`` is a window
    the user chose: it is given to every model, up to what each was trained for,
    and replaces a measured or estimated one. ``per_model`` does the same for
    single models, by id, and wins over ``requested``.
    """
    every, per_model = requested, per_model or {}
    stock = engine["tag"] == STOCK["tag"]
    measured = {} if stock else shipped(hw, engine["tag"], folder) or {}
    known = measured.get("models") or {}
    models = {}
    for item in installed:
        requested = per_model.get(item["id"]) or every
        if item["id"] in known:
            entry = dict(known[item["id"]])
            if item.get("worker") and not requested:
                entry["slots"] = max(int(entry.get("slots") or 1), plan(item, hw, requested=entry["window"])["slots"])
            # The measured settings stand; the projector is whichever file is installed here.
            if item.get("projector_name"):
                entry["projector"] = item["projector_name"]
            else:
                entry.pop("projector", None)
            if requested:
                chosen = plan(item, hw, requested=requested)
                if chosen["window"] != entry.get("window"):
                    entry["evidence"] = {"estimated": True, "note": f"window of {chosen['window']} chosen by the user; "
                                         f"the settings were measured at {entry.get('window')}"}
                    entry.update(window=chosen["window"], slots=chosen["slots"])
            models[item["id"]] = entry
        else:
            models[item["id"]] = (stock_entry if stock else estimated_entry)(item, hw, requested=requested)
        apply_test(models[item["id"]], item, stock)
    variables = measured.get("router_env") or {
        # A fifth of RAM, between 2 and 12 GiB, for Tandem's pinned expert arena.
        "LLAMA_MOE_ARENA_RESERVE_MIB": str(min(12288, max(2048, int(hw.get("ram_bytes", 0) / GIB * 1024 / 5)))),
        "LLAMA_MOE_TUNE_FILE": "0"}
    # Tandem keeps up to six more working buffers, each as large as the longest conversation, to write about 1% faster.
    # It limits them only for models that run partly on the CPU. A 9B with two windows lost 1.7 GiB when the first
    # conversation of 200,000 tokens began to write, and failed with "Compute error" soon after.
    variables = {} if stock else {"LLAMA_GRAPH_POOL": "0", **variables}
    gpu = hw.get("gpu") or {}
    return {"schema": 1,
            "engine": {"name": engine.get("name", "tandem.cpp"), "tag": engine["tag"], "commit": engine.get("commit", "")},
            "hardware": {"gpu": gpu.get("name", ""), "vram_mib": hw.get("vram_mib", 0),
                         "ram_gib": round(hw.get("ram_bytes", 0) / GIB),
                         "cuda": hw.get("toolkit_cuda") or hw.get("driver_cuda", "")},
            "router_env": variables, "models": models}
