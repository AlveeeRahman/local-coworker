"""Measure what the worker model costs on this machine, with a few short loads.

A small load and a larger one give a straight line: what the model takes by itself, and what each token of
context adds. A third load, of the table's most crowded row, shows whether the line holds and what one more
worker costs. Each takes a second or two once the file has been read from the disk.
"""

from __future__ import annotations

import subprocess
import time
from typing import Callable

from . import swarm_table

SMALL = 16384               # tokens for each of the two places in the first load
LARGER = (131072, 65536, 32768)
SETTLE_S = 15


def free_mib(read: Callable | None = None) -> tuple[int, int] | None:
    """Free graphics memory over all NVIDIA cards, and how many there are. None without one. The engine divides a
    model over every card it finds, so they count together."""
    try:
        done = (read or subprocess.run)(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                                        capture_output=True, text=True, timeout=15, check=False)
        cards = [int(line) for line in done.stdout.splitlines() if line.strip()] if done.returncode == 0 else []
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    return (sum(cards), len(cards)) if cards else None


def measure(trial: Callable[[dict], int | None], before: int, cached_values: int, limit: int, keep: int,
            guess: dict) -> dict | None:
    """The costs of a model, or None when they do not lie on a straight line (part of it then runs on the processor).

    ``trial`` starts the model with one line of a table and returns the free memory, or None when it did not start.
    ``guess`` is the estimate: it says how large the second load may be.
    """
    first = trial({"at_once": 2, "share": SMALL, "pack": "normal"})
    if first is None:
        return None
    second = share = None
    for share in LARGER:
        if guess["per_1000_mib"]["normal"] * 2 * (share - SMALL) / 1000 > (first - keep) * 0.95:
            continue
        second = trial({"at_once": 2, "share": share, "pack": "normal"})
        if second is not None:
            break
    if second is None or second >= first:
        return None
    per_1000 = (first - second) * 1000 / (2 * (share - SMALL))
    fixed = before - first - per_1000 * 2 * SMALL / 1000
    if fixed <= 0:
        return None
    place = 0.0
    for _ in range(3):
        cost = swarm_table.costs(fixed, per_1000, cached_values, limit, place)
        table = swarm_table.rows([("", cost)], before, keep)
        if not table:
            return cost                 # not even one worker: true for this machine, and the table says so
        most = table[str(max(map(int, table)))]["lines"][0]
        left = trial(most)
        if left is not None:
            over = (before - left) - (most["needs_mib"] - keep)
            return swarm_table.costs(fixed, per_1000, cached_values, limit, place + max(0.0, over / most["at_once"]))
        place += 60                     # more workers cost more than the line says: leave each some room and try again
    return None


def trials(local, engine: str, usual: dict, environment: dict, before: int) -> Callable[[dict], int | None]:
    """How ``measure`` starts the model: with the settings a swarm gets, on the engine this install uses."""
    def trial(line: dict) -> int | None:
        try:
            with local.Server(engine, preset=swarm_table.start_keys(usual, line), env=environment, start_timeout=180) as server:
                server.chat({"messages": [{"role": "user", "content": "Say ok."}], "max_tokens": 4}, timeout=120)
                now = free_mib()
        except (local.EngineError, OSError, subprocess.TimeoutExpired):
            now = None                  # it did not start, or did not answer in time
        # The next load must find the card as this one did.
        end = time.monotonic() + SETTLE_S
        while (free := free_mib()) and free[0] < before - 150 and time.monotonic() < end:
            time.sleep(0.25)
        return now[0] if now else None
    return trial
