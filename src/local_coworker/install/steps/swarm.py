"""Setup step: how much context each worker of a swarm gets on this machine."""

from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date

from ...handlers.errors import CoworkerError
from ...llm import launch_profiles, swarm_table, swarm_test
from ...utils.system import say, step, warn
from ..context import Context
from .engine import engine_facts
from .models import choose_roles

STAND_INS = 2               # smaller installed models that may take over when the worker does not fit
RULE = 1                    # raised when the way of measuring changes, so that old numbers are measured again


def table_path(ctx: Context):
    return ctx.runtime_dir / swarm_table.FILE


def read_table(ctx: Context) -> dict:
    try:
        found = json.loads(table_path(ctx).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) and isinstance(found.get("rows"), dict) else {}


@contextmanager
def no_swarm(ctx: Context) -> Iterator[bool]:
    """False while a swarm runs. Otherwise none can start until this is left: Hermes takes the same lock."""
    try:
        import fcntl
    except ImportError:                 # Windows
        yield True
        return
    ctx.runtime_dir.mkdir(parents=True, exist_ok=True)
    with open(ctx.runtime_dir / "swarm.lock", "a", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
            return
        yield not any(_alive(holder) for holder in _holders(ctx))


def _holders(ctx: Context) -> list:
    try:
        return list(json.loads((ctx.runtime_dir / "swarm-now.json").read_text(encoding="utf-8")).get("holders") or [])
    except (OSError, ValueError, AttributeError, TypeError):
        return []


def _alive(holder: object) -> bool:
    try:
        os.kill(int(holder["pid"]), 0)  # type: ignore[index]
    except (KeyError, TypeError, ValueError, ProcessLookupError):
        return False
    except OSError:                     # it belongs to somebody else, so it is there
        return True
    return True


def cannot_measure(ctx: Context) -> str:
    """Why the numbers stay an estimate on this machine, or ''."""
    if swarm_test.free_mib() is None:
        return "free graphics memory can only be read on NVIDIA cards"
    if not engine_facts(ctx):
        return "measuring needs the engine that Local Coworker builds"
    return ""


def profiles(ctx: Context) -> dict:
    try:
        return json.loads((ctx.runtime_dir / "launch-profiles.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def header(ctx: Context, record: dict) -> dict:
    """What the model's file says about its context. Empty when it cannot be read."""
    from ...llm import gguf
    try:
        first = ctx.models_dir / str((record.get("files") or [""])[0]).rsplit("/", 1)[-1]
        return gguf.profile(gguf.read_local(first.resolve()))
    except (CoworkerError, OSError, ValueError, TypeError, IndexError):
        return {}


def why_no_table(ctx: Context, worker: str | None) -> str:
    """Why this install has no swarm table, or '' when it gets one."""
    models = ctx.state().get("models") or {}
    if not worker or worker not in models:
        return "no local model works as a worker"
    if worker == choose_roles(ctx).get("default"):
        return f"workers share {worker} with the chat, so they use its usual context window and take turns"
    if models[worker].get("kind") == "moe":
        return f"{worker} runs partly on the processor, so its workers use its usual context window and take turns"
    limit = models[worker].get("native_context") or 0
    if 0 < limit < swarm_table.FLOOR:
        return f"{worker} takes {limit:,} tokens at most, and Hermes starts no agent with less than {swarm_table.FLOOR:,}"
    if not ctx.hw.get("vram_mib"):
        return "there is no graphics card, so workers use the model's usual context window and take turns"
    return ""


def candidates(ctx: Context, worker: str) -> list[str]:
    """The worker, then the smaller models that can stand in for it: each on the card as a whole, and with tools."""
    from ...llm import model_test
    models = ctx.state().get("models") or {}
    off = model_test.tools_off(models)
    smaller = [name for name, record in models.items()
               if name != worker and record.get("kind") == "dense" and name not in off
               and 0 < record.get("bytes", 0) < models[worker].get("bytes", 0)]
    return [worker, *sorted(smaller, key=lambda name: -models[name]["bytes"])[:STAND_INS]]


def model_costs(ctx: Context, names: list[str], known: dict, mark: dict, *, measure: bool, again: bool) -> dict:
    """What each model costs: from the table that is there, from a measurement, or from its header."""
    models = ctx.state().get("models") or {}
    kept = {} if known.get("made_for") != mark else known.get("models") or {}
    found, todo = {}, []
    for name in names:
        record, about = models[name], header(ctx, models[name])
        projector = ctx.assets_dir / str(record.get("projector") or "-")
        guess = swarm_table.estimated_costs(record.get("bytes", 0), projector.stat().st_size if projector.is_file() else 0,
                                            record.get("cache_per_token", 0) or 24000, about.get("cached_values", 0),
                                            record.get("native_context", 0))
        made_of = {key: record.get(key) for key in ("files", "revision", "projector")}
        before = kept.get(name) or {}
        same = before.get("made_of") == made_of and isinstance(before.get("costs"), dict)
        # What was measured before stays until there is something newer.
        found[name] = before if same else {"costs": guess, "measured": None, "made_of": made_of}
        if same and (before.get("measured") or not measure) and not again:
            continue
        todo.append((name, guess, about))
    component = (ctx.state().get("components") or {}).get("engine") or {}
    engine, cards = str(component.get("binary") or ""), swarm_test.free_mib()
    if not (measure and todo and engine_facts(ctx) and engine and cards):
        return found
    later = "Measure it later: local-coworker swarm --measure"
    with no_swarm(ctx) as free:
        if not free:
            warn(f"a swarm is running, so nothing was measured now. {later}")
            return found
        try:
            _measure(ctx, todo, found, engine)
        except (OSError, subprocess.SubprocessError) as error:      # a program that hangs is no reason to undo an update
            warn(f"not measured: {error}. {later}")
    return found


def _measure(ctx: Context, todo: list, found: dict, engine: str) -> None:
    """Load each model of ``todo`` a few times and put what it costs into ``found``."""
    from ...llm import model_test
    models, later = ctx.state().get("models") or {}, "Measure it later: local-coworker swarm --measure"
    local = model_test.load(ctx, "local_engine", "scripts/local_engine.py")
    router = local.Router(ctx.root)
    if router.busy():
        warn(f"a model is answering right now, so nothing was measured. {later}")
        return
    try:
        if router.put_away():
            say("  The loaded chat model makes room. It comes back with the next message.")
        usual = model_test.presets(ctx)
    except (local.EngineError, CoworkerError) as error:
        warn(f"not measured: {error}. {later}")
        return
    environment = {str(key): str(value) for key, value in (profiles(ctx).get("router_env") or {}).items()}
    for name, guess, about in todo:
        keys = (usual.get(name) or {}).get("keys")
        before = swarm_test.free_mib()
        if not keys or not before:
            continue
        say(f"  measuring {name}: a few short loads")
        cost = swarm_test.measure(swarm_test.trials(local, engine, keys, environment, before[0]), before[0],
                                  about.get("cached_values", 0), models[name].get("native_context", 0),
                                  swarm_table.KEEP_MIB * before[1], guess)
        if cost:
            found[name].update(costs=cost, measured=date.today().isoformat(), free_mib=before[0])
        else:
            warn(f"{name} could not be measured, so its numbers " + ("stay as they were" if found[name].get("measured") else "are estimates"))


def share_from(ctx: Context, workers: int, text: str) -> int | None:
    """The user's share for one row in tokens, None for ``auto``. Refuses what cannot work."""
    if not 1 <= workers <= swarm_table.MOST:
        raise CoworkerError(f"--workers takes a number from 1 to {swarm_table.MOST}")
    if text == "auto":
        return None
    if not text.isdecimal():
        raise CoworkerError("--context takes a number of tokens, such as 100000, or the word auto")
    share = int(text)
    worker = choose_roles(ctx).get("worker") or ""
    limit = ((ctx.state().get("models") or {}).get(worker) or {}).get("native_context") or share
    if not swarm_table.FLOOR <= share <= limit:
        raise CoworkerError(f"a worker needs {swarm_table.FLOOR:,} tokens at least"
                            + (f", and {worker} takes {limit:,} at most" if share > limit else "") + f". You gave {share:,}.")
    return share


def set_up_swarm(ctx: Context) -> bool:
    """Make the table, or bring it in line with the card, the engine, the worker and the user's own shares. Whether
    there is one now."""
    step("Workers of a swarm")
    state = ctx.state()
    if ctx.runner.dry_run:
        say("  would load the worker model a few times and work out how much context 1, 2, 3 ... workers get")
        return False
    worker = choose_roles(ctx).get("worker") if state.get("models") else None
    reason = why_no_table(ctx, worker)
    path = table_path(ctx)
    if reason:
        path.unlink(missing_ok=True)
        say(f"  no table: {reason}")
        return False
    facts = engine_facts(ctx) or launch_profiles.STOCK
    mark = {**launch_profiles.fingerprint(ctx.hw, facts["tag"]), "cards": len(ctx.hw.get("gpus") or []), "rule": RULE}
    names = candidates(ctx, worker)
    models = model_costs(ctx, names, read_table(ctx), mark, measure=ctx.options.get("measure", True),
                         again=bool(ctx.options.get("measure_again")))
    cards = max(1, len(ctx.hw.get("gpus") or []))
    keep = swarm_table.KEEP_MIB * cards
    whole = sum(gpu["vram_mib"] for gpu in ctx.hw.get("gpus") or []) or ctx.hw["vram_mib"]
    # The whole card, as it is when nothing else runs. What another program holds that day is looked at when a swarm starts.
    room = max([whole - swarm_table.DESKTOP_MIB * cards, *(models[name].get("free_mib") or 0 for name in names)])
    room -= swarm_table.SLACK_MIB
    chosen = {number: share for number, share in (state.get("swarm_rows") or {}).items() if str(number).isdecimal()}
    usual = swarm_table.usual_line(models[worker]["costs"], profiles(ctx).get("models", {}).get(worker) or {}, keep)
    table = swarm_table.rows([(name, models[name]["costs"]) for name in names], room, keep, chosen, usual)
    document = {"schema": 1, "engine": facts["tag"], "made_for": mark, "worker": worker, "room_mib": room, "keep_mib": keep,
                "start": swarm_table.START, "drop": list(swarm_table.DROP),
                "packs": {name: swarm_table.pack_keys(name) for name, *_ in swarm_table.PACKS}, "models": models, "rows": table,
                "more": swarm_table.last_row(table) if table else "0"}
    ctx.runner.write(path, json.dumps(document, indent=1) + "\n")      # without rows too: it says that this was measured
    show_table(document)
    return bool(table)


def show_table(document: dict) -> None:
    """The table in words. The fallbacks are counted, not listed: they are for Hermes."""
    worker = document["worker"]
    if not document["rows"]:
        say(f"  no table: {worker} does not fit on this graphics card with {swarm_table.FLOOR:,} tokens for one worker, so it runs "
            "partly on the processor and workers take turns. A smaller worker model is faster: local-coworker add model")
        return
    measured = document["models"][worker].get("measured")
    say(f"  {worker} ({'measured here on ' + measured if measured else 'estimated, not measured here'})")
    numbers = sorted(map(int, document["rows"]))
    for number in numbers:
        lines = document["rows"][str(number)]["lines"]
        say(f"  {number:>3} worker{'s' if number > 1 else ' '}  {swarm_table.words(lines[0], number, worker)}")
    if int(document["more"]) < swarm_table.MOST:
        at_once = document["rows"][str(document["more"])]["lines"][0]["at_once"]
        say(f"  more than {document['more']}: {at_once} at once, and the rest wait for a free place")
    say("  When less memory is free, a swarm takes a smaller share by itself.\n"
        "  Change a row: local-coworker swarm --workers 4 --context 100000   (or --context auto)")
