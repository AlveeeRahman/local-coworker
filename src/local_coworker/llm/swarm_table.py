"""The swarm table: how much context each worker gets on this machine, for every number of workers.

It is made once, when the worker model is installed, and Hermes looks it up when a swarm starts. A row
is one division: the graphics memory that is left after the model itself, divided by the workers. Each
row carries its fallbacks, one for every step less of free memory, so that Hermes takes the first line
that fits and never has to plan anything while somebody waits.

Nothing in here is made for one card. What a model costs comes from ``swarm_test``, which measures it, or
from the model's header where measuring is not possible.
"""

from __future__ import annotations

import math

FILE = "swarm-table.json"
FLOOR = 64000               # Hermes does not start an agent with less
TOP = 131072                # more than any worker used in practice; the rest goes to more workers
COMFORT = 90000             # below this the notes are packed tighter before the share shrinks further
STEP = 1024                 # a share is a multiple of this
KEEP_MIB = 1024             # stays free on each card, for the desktop and the engine's own buffers
SLACK_MIB = 128             # a row is made for this much less than is free, so that a new browser tab does not cost a line
DESKTOP_MIB = 1000          # what a desktop holds by itself, where nothing was measured
MOST = 100                  # the limit on workers Local Coworker sets in Hermes
LINES = 16                  # fallbacks of one row, at most about this many

# How tightly a conversation is stored: the engine's cache types and what one value takes in bytes. Tested with
# 40 questions about a text of 62,000 tokens: 38, 37 and 39 right, so tighter costs no accuracy that shows.
PACKS = (("normal", "q8_0", "q8_0"), ("tighter", "q8_0", "q4_0"), ("tightest", "q4_0", "q4_0"))
VALUE_BYTES = {"q8_0": 34 / 32, "q4_0": 18 / 32}

# Started with these on top of the model's usual settings. ``fit`` off: a swarm that does not fit must say so at
# once, so that the next line is taken. With it on, the engine would move layers to the processor and crawl.
START = {"kv-unified": "false", "flash-attn": "on", "batch-size": "2048", "ubatch-size": "512", "fit": "off",
         "n-gpu-layers": "99", "cache-ram": "8192"}
DROP = ("override-tensor",)


def pack_keys(pack: str) -> dict:
    keys, values = next((keys, values) for name, keys, values in PACKS if name == pack)
    return {"cache-type-k": keys, "cache-type-v": values}


def start_keys(usual: dict, line: dict) -> dict:
    """The engine's settings for one line of the table, on top of the ones the model usually has."""
    kept = {key: value for key, value in usual.items() if key not in DROP}
    return {**kept, **START, **pack_keys(line["pack"]), "ctx-size": str(line["share"] * line["at_once"]),
            "parallel": str(line["at_once"])}


def costs(fixed_mib: float, per_1000_mib: float, cached_values: int, limit: int, place_mib: float = 0) -> dict:
    """What a model takes, from its cost with normal packing. ``cached_values`` is how many values it stores for one
    token: half of them are keys and half are values, and only their size changes with the packing."""
    def per(keys: str, values: str) -> float:
        saved = cached_values / 2 * (2 * VALUE_BYTES["q8_0"] - VALUE_BYTES[keys] - VALUE_BYTES[values])
        return round(per_1000_mib - saved * 1000 / (1 << 20), 3)
    packs = {name: per(keys, values) for name, keys, values in PACKS if name == "normal" or cached_values}
    return {"fixed_mib": math.ceil(fixed_mib), "place_mib": round(max(0.0, place_mib), 1), "limit": int(limit or 0),
            "per_1000_mib": {name: value for name, value in packs.items() if value > 0}}


def estimated_costs(size_bytes: int, projector_bytes: int, bytes_per_token: int, cached_values: int, limit: int) -> dict:
    """The same without a measurement, on the careful side: a wrong guess costs one more try when a swarm starts."""
    return costs((size_bytes + projector_bytes) / (1 << 20) + 1200, bytes_per_token * 1.35 * 1000 / (1 << 20),
                 cached_values, limit, place_mib=40)


def needs(cost: dict, pack: str, at_once: int, share: int, keep: int) -> int:
    return math.ceil(cost["fixed_mib"] + cost["place_mib"] * at_once + cost["per_1000_mib"][pack] * share * at_once / 1000) + keep


def share_that_fits(cost: dict, pack: str, at_once: int, room: int, keep: int) -> int:
    """One division: the memory that is left, by the workers. 0 when it is less than an agent needs."""
    left = room - keep - cost["fixed_mib"] - cost["place_mib"] * at_once - 0.001      # (the last digit of a division)
    top = min(TOP, cost["limit"] or TOP)
    share = min(top, int(left * 1000 / (cost["per_1000_mib"][pack] * at_once))) // STEP * STEP if left > 0 else 0
    return share if share >= FLOOR else 0


def line_for(cost: dict, workers: int, room: int, keep: int) -> dict | None:
    """The best way to run ``workers`` in ``room`` MiB. All at once comes before the size of a share, and a
    comfortable share before loose packing. When not all fit, the others take turns."""
    top = min(TOP, cost["limit"] or TOP) // STEP * STEP
    for at_once in range(workers, 0, -1):
        found = [(pack, share) for pack in cost["per_1000_mib"]
                 if (share := share_that_fits(cost, pack, at_once, room, keep))]
        if found:
            pack, share = next((item for item in found if item[1] >= min(COMFORT, top)), None) or max(found, key=lambda item: item[1])
            return {"at_once": at_once, "share": share, "pack": pack, "needs_mib": needs(cost, pack, at_once, share, keep)}
    return None


def lines_for(models: list[tuple[str, dict]], workers: int, room: int, keep: int, below: int | None = None) -> list[dict]:
    """The row for ``workers``: the best line for the whole room, then the best for every step less. ``models`` are
    the worker first and then the smaller ones that may stand in for it. ``below``: only lines that need less."""
    step = max(1024, room // LINES)
    found: list[dict] = []
    for free in range(room if below is None else min(room, below - 1), 0, -step):
        for model, cost in models:
            line = line_for(cost, workers, free, keep)
            if line:
                if not found or line["needs_mib"] < found[-1]["needs_mib"]:
                    found.append({**line, "model": model})
                break
    return found


def chosen_line(cost: dict, workers: int, share: int, room: int, keep: int) -> dict:
    """A share the user picked: packed as loosely as it fits, with fewer workers at once when it does not fit for all."""
    for at_once in range(workers, 0, -1):
        for pack in cost["per_1000_mib"]:
            if needs(cost, pack, at_once, share, keep) <= room:
                return {"at_once": at_once, "share": share, "pack": pack, "needs_mib": needs(cost, pack, at_once, share, keep)}
    pack = list(cost["per_1000_mib"])[-1]
    return {"at_once": 1, "share": share, "pack": pack, "needs_mib": needs(cost, pack, 1, share, keep)}


def usual_line(cost: dict, profile: dict, keep: int) -> dict | None:
    """The model as it is always started, as a line of the table. It needs no restart, so a small swarm keeps it."""
    try:
        window, slots, preset = int(profile["window"]), int(profile.get("slots") or 1), profile.get("preset") or {}
    except (KeyError, TypeError, ValueError):
        return None
    stored = (preset.get("cache-type-k", "q8_0"), preset.get("cache-type-v", "q8_0"))    # Hermes's own choice without a preset
    pack = next((name for name, *types in PACKS if tuple(types) == stored and name in cost["per_1000_mib"]), None)
    if pack is None or window < FLOOR:
        return None
    return {"at_once": slots, "share": window, "pack": pack, "needs_mib": needs(cost, pack, slots, window, keep), "usual": True}


def rows(models: list[tuple[str, dict]], room: int, keep: int, chosen: dict | None = None, usual: dict | None = None) -> dict:
    """Every row, by the number of workers. The last one also stands for every larger number: from there on more
    workers change nothing, they wait for a place. ``chosen`` holds the user's own shares, by number of workers;
    ``usual`` the line of the model's usual settings, which wins where it gives no less."""
    table: dict = {}
    for workers in range(1, MOST + 1):
        lines = lines_for(models, workers, room, keep)
        if not lines:
            break
        if workers > 1 and lines[0]["at_once"] < workers:
            break
        if usual and usual["at_once"] >= workers and usual["share"] >= lines[0]["share"] and usual["needs_mib"] <= room:
            lines = [{**usual, "model": models[0][0]}, *(line for line in lines if line["needs_mib"] < usual["needs_mib"])]
        table[str(workers)] = {"lines": lines}
    if not table:
        return {}
    model, cost = models[0]
    for number, share in sorted((chosen or {}).items(), key=lambda item: int(item[0])):
        top = cost["limit"] or share
        if not FLOOR <= share <= top:
            continue                                # the model was changed since; the row is worked out again
        line = {**chosen_line(cost, int(number), share, room, keep), "model": model, "chosen": True}
        table[str(number)] = {"lines": [line, *lines_for(models, int(number), room, keep, below=line["needs_mib"])]}
    return table


def last_row(table: dict) -> str:
    """The row for more workers than fit at once: the last one before any gap the user's own rows leave."""
    number = 1
    while str(number + 1) in table:
        number += 1
    return str(number)


def words(line: dict, workers: int, worker: str = "") -> str:
    """One line of the table for a person."""
    text = f"{line['share']:>7,} tokens each"
    if line["at_once"] < workers:
        text += f", {line['at_once']} at once and the rest take turns"
    if line.get("usual"):
        text += ", the model's usual settings"
    elif line["pack"] != "normal":
        text += f", notes packed {line['pack']}"
    if worker and line.get("model") not in (None, worker):
        text += f", with {line['model']}"
    return text + (" (your choice)" if line.get("chosen") else "")
