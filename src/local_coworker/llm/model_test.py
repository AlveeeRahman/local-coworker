"""Test each installed model at the context window it was given.

``local-coworker doctor --models`` starts every model the way Hermes would, with all of its windows open, and
asks four things of it: does it fit, can it call a tool, can it read a picture, and does each of
several conversations at once keep to its own text. When a window does not fit, the next smaller
setting is tried until one does. The answers go into the state file and the launch profile, where
Hermes reads them: a model that cannot call tools is not offered any. That never happens without a
word: this test, the health check and the chat each name the model, the reason and the way back.
"""

from __future__ import annotations

import base64
import importlib.util
import json
import random
import subprocess
import sys
import tempfile
import threading
import time
from datetime import date
from pathlib import Path

from ..handlers.errors import CoworkerError
from ..install.context import Context
from ..utils.system import say
from . import launch_profiles

TOOLS = [{"type": "function", "function": {
    "name": name, "description": about,
    "parameters": {"type": "object", "properties": {arg: {"type": "string"}}, "required": [arg]}}}
    for name, about, arg in (("get_weather", "Current weather for a city", "city"),
                             ("read_file", "Read a text file", "path"),
                             ("web_search", "Search the web", "query"))]
ASKS = (("What is the weather in Oslo right now?", "get_weather"),
        ("Open /etc/hosts and tell me what is in it.", "read_file"),
        ("Reply with the single word ready.", None))
WORDS = ["alpha", "river", "copper", "lantern", "orbit", "velvet", "quartz", "meadow"]
TRIES = 5                   # a model that calls tools well was seen to miss one question in up to 6 of 10 answers
ROOM = 6000                 # most tokens for one answer: a model that thinks first needs them
ANSWER_SECONDS = 60         # but a slow model is not given more than this
SHARED_PROMPT = 3000        # tokens per conversation in the parallel test
VRAM_TIGHT_MIB = 1024       # a setup with 671 MiB free in this test ran out of memory in long work

PRESETS = """
import json, sys
from pathlib import Path
from hermes_cli.local_runtime.bootstrap import _generate_presets, models_dir
from hermes_cli.local_runtime.presets import read_preset_decisions
target = Path(sys.argv[1])
_generate_presets(models_dir(), target)
print("PRESETS " + json.dumps({name: {"window": entry.window, "refusal": entry.refusal, "keys": entry.keys}
                               for name, entry in read_preset_decisions(target).items()}))
"""


def load(ctx: Context, name: str, file: str):
    """One of the agent's own scripts, so this test and the installed copy share the same code."""
    path = ctx.project / "agent" / file
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def presets(ctx: Context) -> dict:
    """What Hermes would start each model with now, from the launch profiles on disk."""
    import os
    with tempfile.TemporaryDirectory(prefix="local-coworker-presets-") as tmp:
        done = subprocess.run([str(ctx.hermes_python()), "-c", PRESETS, str(Path(tmp) / "presets.ini")],
                              capture_output=True, text=True, timeout=120, cwd=ctx.checkout,
                              env=dict(os.environ, **ctx.env(), PYTHONPATH=str(ctx.checkout)), check=False)
    for line in done.stdout.splitlines():
        if line.startswith("PRESETS "):
            return json.loads(line[8:])
    raise CoworkerError("Hermes could not work out how to start the models: " + (done.stderr.strip()[-300:] or "no reason given"))


def settings_to_try(window: int, slots: int) -> list[tuple[int, int]]:
    """The chosen setting first, then fewer conversations, then smaller windows."""
    tries = [(window, count) for count in range(slots, 0, -1)]
    return tries + [(size, 1) for size in launch_profiles.LADDER if size < window]


class Talk:
    """Questions to the model under test, with a limit on the time one answer may take."""

    def __init__(self, server):
        self.server, self.room, self.speed = server, 400, 0.0
        timing = (self.ask([{"role": "user", "content": "Count from one to thirty in words."}])[1].get("timings") or {})
        self.speed = float(timing.get("predicted_per_second") or 0)
        self.room = int(max(600, min(ROOM, self.speed * ANSWER_SECONDS)))

    def ask(self, messages: list, timeout: float = 900, **more) -> tuple[dict, dict]:
        # Thinking is off where the template allows it: the test is about the window and the format.
        reply = self.server.chat(dict({"messages": messages, "max_tokens": self.room,
                                       "chat_template_kwargs": {"enable_thinking": False}}, **more), timeout=timeout)
        return reply["choices"][0]["message"], reply

    @staticmethod
    def cut(reply: dict) -> bool:
        return reply["choices"][0].get("finish_reason") == "length"


def answers_with_tool(talk: Talk, question: str, wanted: str | None) -> bool | None:
    """Whether one answer called the wanted tool, or none when none was wanted. None when it was cut off."""
    message, reply = talk.ask([{"role": "user", "content": question}], tools=TOOLS)
    calls = message.get("tool_calls") or []
    name = calls[0]["function"]["name"] if calls else None
    if name != wanted:
        return None if talk.cut(reply) and not calls else False
    if not wanted:
        return True
    try:
        return isinstance(json.loads(calls[0]["function"]["arguments"]), dict)
    except ValueError:
        return False


def check_tools(talk: Talk, found: dict | None = None) -> bool | None:
    """True or False, or None when the answers were cut off before they said.

    False takes the tools away from the model, so it needs the same question wrong ``TRIES`` times in a row,
    and the question goes into ``found["tools_why"]``.
    """
    for question, wanted in ASKS:
        for _ in range(TRIES):
            right = answers_with_tool(talk, question, wanted)
            if right is not False:
                break
        if right is False and found is not None:
            missed = f"did not call {wanted} correctly" if wanted else "called a tool that nobody asked for"
            found["tools_why"] = f'it was asked "{question}" {TRIES} times and {missed} each time'
        if not right:
            return right
    return True


def tools_off(models: dict) -> dict[str, str]:
    """The installed models that get no tools, each with the reason."""
    return {name: launch_profiles.tools_off_reason(record) for name, record in models.items()
            if record.get("tools") == "off" or (record.get("tools") != "on" and (record.get("test") or {}).get("tools") is False)}


def tools_on(name: str) -> str:
    return f"local-coworker profiles --model {name} --tools on   and then   local-coworker gateway restart --detach"


def check_picture(talk: Talk, picture: bytes) -> bool | None:
    data = base64.b64encode(picture).decode()
    message, reply = talk.ask([{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{data}"}},
        {"type": "text", "text": "How many squares are there and what colour are they? Answer in a few words."}]}])
    text = (message.get("content") or "").lower()
    if "green" in text and ("3" in text or "three" in text):
        return True
    return None if talk.cut(reply) else False


def check_conversations(talk: Talk, count: int, tokens: int = SHARED_PROMPT, timeout: float = 900) -> bool | None:
    """``count`` conversations at once, each hiding a code of its own. True when each gives back its own."""
    results: list = [False] * count

    def one(index: int) -> None:
        pick = random.Random(index)
        words = [f"{pick.choice(WORDS)} {pick.randint(0, 999)}" for _ in range(max(50, tokens // 5))]
        code = f"{7000 + index * 37}-KESTREL"
        words.insert(len(words) // 3, f"\nThe vault code is {code}.\n")
        try:
            message, reply = talk.ask([{"role": "user", "content": " ".join(words)
                                        + "\n\nWhat is the vault code? Answer with the code only."}], timeout=timeout)
            results[index] = code in (message.get("content") or "") or (None if talk.cut(reply) else False)
        except Exception:  # noqa: BLE001 - whatever a model answers, it is a result and not a crash
            results[index] = False

    threads = [threading.Thread(target=one, args=(index,), daemon=True) for index in range(count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return False if False in results else None if None in results else True


class Lowest:
    """The lowest value ``read`` gave while the block ran. Buffers grow once conversations are under way."""

    def __init__(self, read, every: float = 0.5):
        self.read, self.every, self.value = read, every, None
        self.done = threading.Event()
        self.thread = threading.Thread(target=self._watch, daemon=True)

    def _watch(self) -> None:
        while True:
            now = self.read()
            if now is not None:
                self.value = now if self.value is None else min(self.value, now)
            if self.done.wait(self.every):
                return

    def __enter__(self) -> Lowest:
        self.thread.start()
        return self

    def __exit__(self, *_exc) -> None:
        self.done.set()
        self.thread.join()


def test_model(ctx: Context, model_id: str, preset: dict, slots: int, engine: str, full: bool = False,
               env: dict | None = None) -> dict:
    """Start one model and ask it everything. Returns what was found."""
    local = load(ctx, "local_engine", "scripts/local_engine.py")
    pictures = load(ctx, "vision_check", "checks/vision-check.py")
    found: dict = {"date": date.today().isoformat(), "engine": engine, "asked": [preset["window"], slots]}
    for window, count in settings_to_try(preset["window"], slots):
        keys = dict(preset["keys"], **{"ctx-size": str(window * count), "parallel": str(count), "kv-unified": "false"})
        started = time.monotonic()
        try:
            with local.Server(engine, preset=keys, env=env) as server:
                found.update(window=window, slots=count, load_s=round(time.monotonic() - started, 1))
                free = local.free_vram_mib()
                if free is not None:
                    found["free_vram_mib"] = free
                facts = server.get("/props")
                each = int((facts.get("default_generation_settings") or {}).get("n_ctx") or 0)
                if each and each < window * 0.99:
                    raise local.EngineError(f"each conversation got {each:,} tokens, not {window:,}")
                talk = Talk(server)
                if talk.speed:
                    found["decode_tok_s"] = round(talk.speed, 1)
                found["tools"] = check_tools(talk, found)
                if (facts.get("modalities") or {}).get("vision"):
                    found["vision"] = check_picture(talk, pictures.squares())
                else:
                    found["vision"] = False
                with Lowest(local.free_vram_mib) as lowest:
                    found["conversations"] = check_conversations(talk, count)
                    if full:
                        # Every window at once: the engine's buffers grow with each of them, and a worker that
                        # ran alone in its full window failed when a second one filled up beside it.
                        began = time.monotonic()
                        found["full_window"] = check_conversations(talk, count, int(window * 0.9), timeout=7200)
                        found["full_window_s"] = round(time.monotonic() - began)
                if lowest.value is not None:
                    found["free_vram_mib"] = lowest.value
                found.pop("problem", None)
                return found
        except local.EngineError as error:
            found.setdefault("refused", []).append([window, count, str(error)])
            found["problem"] = str(error)
            if "out of memory" not in str(error) and "tokens, not" not in str(error):
                break                      # a smaller window would not help
    found.pop("window", None)
    return found


def verdict(found: dict) -> tuple[bool, str]:
    """Whether the chosen setting works, and the result in one line."""
    if "window" not in found:
        return False, f"does not start: {found.get('problem', 'no reason given')}"
    parts = [f"{found['window']:,} tokens" + (f" × {found['slots']}" if found["slots"] > 1 else "") + " fits"]
    words = {True: "yes", False: "NO", None: "undecided"}
    parts.append("tools: " + words[found.get("tools")])
    parts.append("images: " + {True: "yes", False: "no", None: "undecided"}[found.get("vision")])
    if found.get("conversations") is False:
        parts.append("MIXED UP or lost a conversation")
    elif found["slots"] > 1:
        parts.append(f"{found['slots']} conversations at once: " + words[found.get("conversations")])
    if "full_window" in found:
        parts.append(("whole window: " if found["slots"] == 1 else "all windows full at once: ") + {True: "found the code", False: "MISSED the code", None: "undecided"}[found["full_window"]]
                     + f" in {found['full_window_s']} s")
    if found.get("decode_tok_s"):
        parts.append(f"{found['decode_tok_s']} tok/s")
    if found.get("free_vram_mib") is not None and found["free_vram_mib"] < VRAM_TIGHT_MIB:
        parts.append(f"{found['free_vram_mib']} MiB of graphics memory left at the lowest; if long work stops with "
                     "\"Compute error\", choose a smaller window")
    chosen = [found["window"], found["slots"]] == list(found["asked"])
    if not chosen:
        window, slots = found["asked"]
        parts.insert(0, f"{window:,} × {slots} does NOT fit ({found['refused'][0][2]})")
    return (chosen and found.get("conversations") is not False and found.get("full_window") is not False), ", ".join(parts)


def run(ctx: Context, only: list[str] | None = None, *, full: bool = False, fix: bool = False) -> int:
    from ..install import steps
    state = ctx.state()
    models = state.get("models") or {}
    names = only or list(models)
    unknown = [name for name in names if name not in models]
    if unknown:
        raise CoworkerError(f"not installed: {', '.join(unknown)}. `local-coworker list` shows what is.")
    if not names:
        raise CoworkerError("no local model is installed")
    facts = steps.engine_facts(ctx)
    binary = str(((state.get("components") or {}).get("engine") or {}).get("binary") or "")
    if not facts or not binary:
        raise CoworkerError("this test needs the Tandem engine. `local-coworker add engine` installs it.")
    local = load(ctx, "local_engine", "scripts/local_engine.py")
    router = local.Router(ctx.root)
    if router.busy():
        raise CoworkerError("a model is answering right now. Run this again when it has finished.")
    try:
        if router.put_away():
            say("  The loaded chat model makes room. It comes back with the next message.")
    except local.EngineError as error:
        raise CoworkerError(str(error)) from None
    given = presets(ctx)
    try:
        document = json.loads((ctx.runtime_dir / "launch-profiles.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        document = {}
    environment = {str(key): str(value) for key, value in (document.get("router_env") or {}).items()}
    failed = 0
    for name in names:
        preset = given.get(name)
        say(f"\n  {name}")
        if not preset or not preset.get("keys"):
            failed += 1
            say(f"    FAIL  Hermes will not start it: {(preset or {}).get('refusal') or 'its files are missing'}")
            continue
        slots = int(preset["keys"].get("parallel") or 0)
        if not slots:
            failed += 1
            say("    FAIL  Hermes does not use its launch profile, so several agents would share one window.\n"
                "    -> local-coworker profiles   and then   local-coworker gateway restart --detach")
            continue
        found = test_model(ctx, name, preset, slots, binary, full, environment)
        ok, text = verdict(found)
        say(f"    {'pass' if ok else 'FAIL'}  {text}")
        failed += not ok
        state = ctx.state()                        # read again: a long test must not undo another change
        if name in (state.get("models") or {}):
            state["models"][name]["test"] = found
            if name in (off := tools_off({name: state["models"][name]})):
                say(f"    TOOLS OFF for {name}: {off[name]}.\n"
                    "    It can only talk now: no files, commands, web or workers. If that is wrong, turn them on:\n"
                    f"    -> {tools_on(name)}")
            elif found.get("tools") is False:
                say("    It failed the tool test, but its tools stay on: you turned them on yourself.")
            if fix and "window" in found and not ok and found.get("refused"):
                state.setdefault("context_windows", {})[name] = found["window"]
                state["models"][name]["max_slots"] = found["slots"]
                say(f"    set to {found['window']:,} tokens" + (f" × {found['slots']}" if found["slots"] > 1 else ""))
                failed -= 1
            elif "window" in found and not ok and found.get("refused"):
                say("    -> local-coworker doctor --models --fix   sets it to what fits")
            ctx.save_state(state)
    steps.set_up_profiles(ctx)
    steps.set_up_swarm(ctx)
    say(f"\n{len(names)} model(s) tested, {failed} with a problem."
        + ("" if not router.base else " Restart to use new settings: local-coworker gateway restart --detach"))
    return 1 if failed else 0
