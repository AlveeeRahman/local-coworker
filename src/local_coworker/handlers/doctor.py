"""Health checks. Read-only unless ``live`` is asked for, which loads a model."""

from __future__ import annotations

import configparser
import json
import os
import re
import stat
import subprocess
from pathlib import Path

from ..install import hermes_update
from ..install.context import Context
from ..llm import catalog, model_test
from ..utils.system import output, say, which

PASS, FAIL, WARN, SKIP = "pass", "FAIL", "warn", "skip"


def read_config(ctx: Context, home: Path | None = None) -> dict:
    """The settings of the install, or of a profile when ``home`` is its folder."""
    code = ("import json,sys\nfrom ruamel.yaml import YAML\n"
            "data=YAML(typ='safe').load(open(sys.argv[1],encoding='utf-8')) or {}\n"
            "print(json.dumps(data,default=str))")
    try:
        done = subprocess.run([str(ctx.hermes_python()), "-I", "-c", code, str((home or ctx.root) / "config.yaml")],
                              capture_output=True, text=True, timeout=60, check=False)
        return json.loads(done.stdout) if done.returncode == 0 else {}
    except Exception:  # noqa: BLE001 - a failed read is itself a finding
        return {}


def started_without_own_window(presets: Path, models: set) -> tuple[list | None, dict]:
    """From the settings Hermes last started models with: those whose agents share one window, and
    those with a small one. (None, {}) before the first start."""
    parser = configparser.RawConfigParser(strict=False)
    try:
        parser.read_string("[_top]\n" + presets.read_text(encoding="utf-8"))
    except (OSError, configparser.Error):
        return None, {}
    shared, small = [], {}
    for name in parser.sections():
        if name not in models:
            continue
        slots, size = (parser.get(name, key, fallback="0") for key in ("parallel", "ctx-size"))
        if not slots.isdigit() or not int(slots):
            shared.append(name)          # the engine then opens four slots over one window
        elif size.isdigit() and 0 < int(size) // int(slots) < 65536:
            small[name] = int(size) // int(slots)
    return shared, small


def _mcp_lists(ctx: Context, server: dict) -> tuple[bool, str]:
    env = {**os.environ, "HERMES_HOME": str(ctx.root)}
    argv = [server.get("command", ""), *[os.path.expandvars(str(arg)) for arg in server.get("args", [])]]
    done = subprocess.run(["python3", "-I", str(ctx.root / "checks" / "mcp-call.py"), "--list", "--", *argv],
                          capture_output=True, text=True, timeout=90, env=env, check=False)
    tools = [line for line in done.stdout.splitlines() if line.strip()]
    return done.returncode == 0 and bool(tools), f"{len(tools)} tools" if tools else (done.stderr.strip()[-200:] or "no tools")


def _hermes_stays(ctx: Context, config: dict, add) -> dict:
    """Hermes does not update itself, and every command it should offer is there. Returns what Hermes says of itself."""
    locked = (ctx.checkout / hermes_update.LOCK).is_file() \
        and (ctx.checkout / hermes_update.LOCK).read_text(encoding="utf-8").strip() == hermes_update.LOCKED
    add(PASS if locked else FAIL, "Hermes does not update itself",
        "new versions come with `local-coworker update`" if locked else "nothing stops `hermes update` from replacing the pinned version",
        "" if locked else "run: local-coworker restore-hermes")
    settings, plugins = config.get("updates") or {}, config.get("plugins") or {}
    loose = [name for name, on in (("updates.check", settings.get("check") is not False),
                                   ("plugins.auto_apply", plugins.get("auto_apply") is not False)) if on]
    if loose:
        add(WARN, "plugins do not update themselves", "on: " + ", ".join(loose),
            "run: " + "   and   ".join(f"local-coworker config set {name} false" for name in loose))
    found = hermes_update.examine(ctx)
    # Two skills with one name come back with their folder in front; the row about names covers them.
    errors, without = found.get("errors") or [], [name for name in found.get("skills_without_command") or [] if "/" not in name]
    add(FAIL if errors else WARN if without else PASS, "every skill and plugin command can be typed",
        "; ".join(errors)[:300] if errors else "no command for: " + ", ".join(without) if without else
        f"{len(found.get('skill_commands') or {})} for skills, {len(found.get('plugin_commands') or [])} for plugins",
        "run: local-coworker refresh" if errors else "give each a name that no other command has" if without else "")
    if off := found.get("turned_off"):
        add(PASS, "commands turned off", f"{len(off)}: " + ", ".join(off) + ". All back on: local-coworker config set slash_commands.disabled '[]'")
    return found


def _skills_in_use(ctx, config: dict, add) -> None:
    """The register of the skills the agent may use, and what lies in the folders without being in it."""
    from ..install.steps.common import skill_bundles, skill_register, skills_of
    register = skill_register(ctx)
    if register is None or not (config.get("skills") or {}).get("saved_only"):
        add(SKIP, "only saved skills are used", "off (skills.saved_only)")
        return
    if not register.read(ctx.root)["saved"]:
        add(FAIL, "only saved skills are used", f"{ctx.root / register.FILE} is missing or damaged, so no skill is used",
            f"copy it back from the newest folder in {ctx.root / 'backups'} that has it (home/{register.FILE}). Without one, "
            "`local-coworker refresh` puts Local Coworker's own skills back to use, and yours are handed in again in a chat")
        return
    there = [*skills_of(ctx.root, register), *skill_bundles(ctx.root)]
    outside = [skill.stem if skill.is_file() else skill.name for skill in there if not register.known(ctx.root, skill)]
    add(WARN if outside else PASS, "only saved skills are used", f"{len(there) - len(outside)} in use"
        + (f"; not in use: {', '.join(outside)}" if outside else ""),
        "in a chat, /skills pending says why and what to do" if outside else "")


def _swarm_table(ctx, state, engine_tag, add) -> None:
    """The table of how much context each worker gets: there, for this engine and worker, and measured."""
    from ..install import steps
    worker = (state.get("roles") or {}).get("worker")
    if steps.why_no_table(ctx, worker):
        return
    table = steps.read_table(ctx)
    why = steps.cannot_measure(ctx)
    if table and not table["rows"]:
        add(PASS, "table of the workers' shares", f"none: {table.get('worker')} is too large for this graphics card to share it, "
            "so workers take turns")
    elif not table:
        add(WARN, "table of the workers' shares", f"none: {worker} runs with its usual context window and workers take turns",
            "run: local-coworker swarm --measure")
    elif table.get("worker") != worker or (engine_tag and table.get("engine") not in (engine_tag, "stock")):
        add(WARN, "table of the workers' shares", f"made for {table.get('worker')} on engine {table.get('engine')}",
            "run: local-coworker swarm --measure")
    else:
        measured = ((table.get("models") or {}).get(worker) or {}).get("measured")
        add(PASS if measured or why else WARN, "table of the workers' shares",
            f"up to {table.get('more')} at once, " + (f"measured {measured}" if measured else f"an estimate: {why}" if why else "an estimate"),
            "" if measured or why else "run: local-coworker swarm --measure   when no chat is answering")


def _tools(state: dict, add, hermes: dict | None = None) -> None:
    """Tools never go away without a word: the model, the reason and the way back. ``hermes`` is what Hermes itself
    says: it also takes the tools from a model whose chat template has no place for them."""
    models = state.get("models") or {}
    off = model_test.tools_off(models)
    for name, words in (hermes or {}).items():
        why = re.search(r"Why: (.*?)\. Turn them on", words)
        off.setdefault(name, why.group(1) if why else words)
    if models and not off:
        add(PASS, "every model may use tools", f"{len(models)} models")
    working = {(state.get("roles") or {}).get("default"), (state.get("roles") or {}).get("worker"), state.get("worker_model")}
    for name, why in off.items():
        add(FAIL if name in working else WARN, f"tools are OFF for {name}", why, "turn them on: " + model_test.tools_on(name))


def sighted(state: dict) -> bool:
    """Whether an installed model reads images. Control of the screen needs one."""
    return any(model.get("projector") for model in (state.get("models") or {}).values())


# What DeskDive's own check must find before it can work the screen, and what helps when it does not.
NEEDED_FOR_CONTROL = ("Input injection", "X11 XTEST", "XI2 physical input monitoring", "X11 capture")


def _deskdive(ctx: Context, server: dict | None, config: dict, state: dict, add) -> None:
    """Control of this screen: is it installed, is there a display, can it see and work it. Nothing is clicked."""
    again, name = "run: local-coworker add desktop", "screen control (DeskDive)"
    record = (state.get("components") or {}).get("desktop")
    if record is None or not server:
        if "desktop" in state.get("left_out", []):
            add(SKIP, name, "left out by you; `local-coworker add desktop` sets it up")
        elif ctx.hw["display"] == "none":
            add(SKIP, name, "this machine has no graphical session")
        elif not sighted(state):
            add(SKIP, name, "needs a model that reads images, and none is installed")
        else:
            add(WARN, name, "not set up", again + "   (a few minutes)")
        return
    from ..install.steps import deskdive_build
    pin, program = ctx.pins["deskdive"], ctx.root / "tools" / "deskdive" / "deskdive"
    version = output([str(program), "--version"]).split()[-1:] if program.is_file() else []
    plugged = (ctx.root / "plugins" / "desktop-control" / "plugin.yaml").is_file() \
        and "desktop-control" in ((config.get("plugins") or {}).get("enabled") or [])
    skilled = any((ctx.root / "skills").glob("*/deskdive/SKILL.md"))
    if not version:
        add(FAIL, "DeskDive installed", f"{program} is missing or does not start", again)
        return
    if not plugged or not skilled:
        add(FAIL, "DeskDive installed", "its " + " and ".join(part for part, there in (("plugin", plugged), ("skill", skilled)) if not there)
            + " is missing or off, so the chat cannot use it properly", again)
    elif record.get("build") not in (None, deskdive_build(ctx)):
        add(WARN, "DeskDive installed", f"{version[0]}, built before the last update", again)
    else:
        add(PASS, "DeskDive installed", version[0] + (f" with Local Coworker's {len(pin['patches'])} patches" if record.get("build") else ", your own build"))
    checks = {}
    try:
        done = subprocess.run([str(ctx.root / "bin" / "deskdive-local"), "doctor", "--json"], capture_output=True, text=True,
                              timeout=60, env={**os.environ, "HERMES_HOME": str(ctx.root)}, check=False)
        checks = {item["name"]: item for item in json.loads(done.stdout)["checks"]}
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired):
        pass      # no answer reads as "no display" below, with the same advice
    login = "log in to this computer's desktop, then run: local-coworker gateway restart --detach"
    session = checks.get("Display session") or {}
    if not session.get("ok"):
        add(FAIL, "DeskDive finds the display", str((checks.get("DISPLAY") or session).get("detail") or "no answer from its check"), login)
        return
    add(PASS, "DeskDive finds the display", session["detail"])
    lacking = [item for item in NEEDED_FOR_CONTROL if not (checks.get(item) or {}).get("ok")]
    if lacking and "wayland" in session["detail"].lower():
        add(FAIL, "DeskDive can work the screen", "this is a Wayland session, where it can only watch",
            "log out, choose the Xorg (X11) session with the gear on the login screen, log in, "
            "then run: local-coworker gateway restart --detach")
    elif lacking:
        add(FAIL, "DeskDive can work the screen", "missing: " + ", ".join(lacking),
            "the X server does not offer these: use the desktop's own X11 session, not a remote or nested one")
    else:
        size = next((item["detail"].split(" at ")[0] for key, item in checks.items() if key.startswith("Monitor ")), "")
        add(PASS, "DeskDive can work the screen", f"sees it ({size}), mouse and keyboard ready")
    has_wmctrl = bool(which("wmctrl")) or (ctx.root / "tools/wmctrl/wmctrl").exists()
    add(PASS if has_wmctrl else FAIL, "wmctrl for window focus", "found" if has_wmctrl else "missing",
        "" if has_wmctrl else "run: sudo apt install wmctrl")


def run(ctx: Context, live: bool = False) -> list[tuple[str, str, str, str]]:
    """Returns rows of (status, check, detail, fix)."""
    rows = []

    def add(status, check, detail="", fix=""):
        rows.append((status, check, detail, fix))

    root, state = ctx.root, ctx.state()
    components = state.get("components", {})
    # --- Hermes
    pin = ctx.pins["hermes-agent"]
    if not ctx.hermes_bin.exists():
        add(FAIL, "Hermes installed", f"nothing at {ctx.checkout}", "run: local-coworker add hermes")
        return rows
    head = output(["git", "-C", str(ctx.checkout), "rev-parse", "HEAD"])
    add(PASS if head == pin["commit"] else WARN, "Hermes on the pinned commit", head[:10] or "unknown",
        "" if head == pin["commit"] else "run: local-coworker restore-hermes")
    # The patches stack: once a later one is in, an earlier one no longer reverses by itself. So the
    # newest that reverses says how far this tree is.
    reached = 0
    for index in range(len(pin["patches"]), 0, -1):
        if subprocess.run(["git", "apply", "--check", "--reverse",
                           str(ctx.project / "patches/hermes-agent" / pin["patches"][index - 1])],
                          cwd=ctx.checkout, capture_output=True, check=False).returncode == 0:
            reached = index
            break
    for index, name in enumerate(pin["patches"], 1):
        applied = index <= reached
        add(PASS if applied else FAIL, "Hermes patch applied", name, "" if applied else "run: local-coworker refresh")
    config = read_config(ctx)
    if not config:
        add(FAIL, "config.yaml readable", str(root / "config.yaml"), "run: local-coworker config check")
        return rows
    hermes = _hermes_stays(ctx, config, add)
    # --- engine
    runtime = config.get("local_runtime") or {}
    binary = runtime.get("engine_binary") or ""
    if binary:
        exists = Path(binary).is_file()
        add(PASS if exists else FAIL, "engine binary exists", binary, "" if exists else "run: local-coworker add engine")
        # Only this install's server: another install's, or a colleague's, is none of our business.
        running = "\n".join(line for line in output(["pgrep", "-u", str(os.getuid()), "-a", "-x", "llama-server"]).splitlines()
                            if f"{ctx.runtime_dir}/" in line)
        if running:
            same = any(binary in line for line in running.splitlines())
            add(PASS if same else FAIL, "the running model server is that engine",
                running.splitlines()[0].split()[1] if running else "",
                "" if same else "run: local-coworker gateway restart --detach")
        else:
            add(SKIP, "the running model server is that engine", "no model server running (it starts on first use)")
        if root.resolve() not in Path(binary).resolve().parents:
            add(WARN, "engine inside the install folder", binary,
                "the install depends on a folder outside it; `local-coworker add engine` builds a copy inside")
    else:
        add(SKIP, "engine binary", "Hermes's own engine is in use")
    # --- models
    default = (config.get("model") or {}).get("default", "")
    profiles_path = ctx.runtime_dir / "launch-profiles.json"
    profile_doc = {}
    if profiles_path.exists():
        try:
            profile_doc = json.loads(profiles_path.read_text(encoding="utf-8"))
        except ValueError:
            add(FAIL, "launch profiles readable", str(profiles_path), "run: local-coworker profiles")
    if profile_doc and binary:
        tag = (profile_doc.get("engine") or {}).get("tag")
        same = tag == runtime.get("engine_tag")
        add(PASS if same else FAIL, "launch profiles match the engine", f"profile {tag}, engine {runtime.get('engine_tag')}",
            "" if same else "run: local-coworker profiles")
    staged = sorted(path for path in ctx.models_dir.glob("*.gguf")) if ctx.models_dir.exists() else []
    broken = [path.name for path in staged if not path.exists()]
    add(PASS if staged and not broken else (FAIL if broken else WARN), "model files present",
        f"{len(staged)} files" + (f", broken links: {', '.join(broken)}" if broken else ""),
        "" if staged and not broken else "run: local-coworker add model")
    for model_id, record in (state.get("models") or {}).items():
        if record.get("engine") == "tandem":
            entry = (profile_doc.get("models") or {}).get(model_id)
            if entry is None:
                add(FAIL, f"launch profile for {model_id}", "missing", "run: local-coworker profiles")
            elif (entry.get("evidence") or {}).get("estimated"):
                add(WARN, f"launch profile for {model_id}", f"window {entry.get('window')} is an estimate",
                    "run: local-coworker doctor --live   then check the model answers at that window")
            else:
                add(PASS, f"launch profile for {model_id}", f"window {entry.get('window')}, measured")
        tested = record.get("test") or {}
        if record.get("engine") == "tandem" and tested:
            ok, words = model_test.verdict(tested)
            add(PASS if ok else FAIL, f"last test of {model_id}", words, "" if ok else f"run: local-coworker doctor --models {model_id} --fix")
    _tools(state, add, hermes.get("without_tools"))
    # What Hermes really starts. Without its profile a model gets one window that all agents share.
    shared, small = started_without_own_window(ctx.runtime_dir / "presets.ini", set(state.get("models") or {}))
    if shared is not None:
        add(PASS if not shared else FAIL, "every agent has a context window of its own",
            "yes" if not shared else "one window shared by all agents: " + ", ".join(shared),
            "" if not shared else "run: local-coworker profiles   and then   local-coworker gateway restart --detach")
        if small:
            add(WARN, "context windows large enough for an agent", ", ".join(f"{name} {size:,}" for name, size in small.items()),
                "below 64K a chat is compacted often. Larger: local-coworker profiles --context TOKENS --model ID, then local-coworker doctor --models ID")
    for name, entry in (profile_doc.get("models") or {}).items():
        projector = entry.get("projector")
        if projector:
            there = (ctx.assets_dir / projector).exists()
            add(PASS if there else WARN, f"image projector for {name}", projector,
                "" if there else "the model runs text-only until the projector is downloaded: local-coworker add model")
    add(PASS if default else WARN, "default model set", default or "none", "" if default else "run: local-coworker model")
    # --- workers
    swarm = config.get("delegation") or {}
    if swarm.get("backend") == "model_map":
        ready = (root / "plugins" / "advanced-delegation" / "plugin.yaml").is_file() \
            and "advanced-delegation" in ((config.get("plugins") or {}).get("enabled") or [])
        add(PASS if ready else FAIL, "workers can be started", "through advanced-delegation" if ready else
            "their routes need the plugin advanced-delegation, which is missing or off", "" if ready else "run: local-coworker add addons")
    elif swarm.get("model"):
        add(PASS, "workers can be started", f"on {swarm['model']}")
    _swarm_table(ctx, state, runtime.get("engine_tag"), add)
    # --- memory
    brain = root / "bin" / "project-brain"
    if (config.get("memory") or {}).get("provider") == "project-brain":
        done = subprocess.run([str(brain), "path"], capture_output=True, text=True, cwd=root, timeout=60, check=False) \
            if brain.exists() else None
        ok = done is not None and done.returncode == 0
        add(PASS if ok else FAIL, "project memory answers", (done.stdout.strip() if ok else "not working")[-80:],
            "" if ok else "run: local-coworker add agent-files")
    else:
        add(SKIP, "project memory", "not enabled")
    # --- MCP servers
    servers = config.get("mcp_servers") or {}
    for name in ("playwright", "deskdive"):
        server = servers.get(name)
        if name == "deskdive":
            _deskdive(ctx, server if (server or {}).get("enabled", True) else None, config, state, add)
        if not server or not server.get("enabled", True):
            if name == "playwright":
                add(SKIP, f"{name} tools", "not installed")
            continue
        try:
            ok, detail = _mcp_lists(ctx, server)
        except subprocess.TimeoutExpired:
            ok, detail = False, "no answer in 90 s"
        add(PASS if ok else FAIL, f"{name} tools answer", detail,
            "" if ok else f"run: local-coworker add {'browser' if name == 'playwright' else 'desktop'}")
    if servers.get("deskdive"):
        vision = [name for name, entry in (profile_doc.get("models") or {}).items() if entry.get("projector")]
        vision += [m["id"] for m in catalog.models() if m.get("projector") and m["engine"] == "any"
                   and (ctx.models_dir / m["files"][0]["path"].rsplit("/", 1)[-1]).exists()
                   and (ctx.assets_dir / m["projector"]["local"]).exists()]
        add(PASS if vision else FAIL, "a model that reads images, for desktop control",
            ", ".join(sorted(set(vision))) or "none",
            "" if vision else "run: local-coworker add model   and choose one that reads images")
    # --- skill packs
    wanted = (components.get("skills") or {}).get("installed") or []
    if wanted:
        from ..install.steps.skills import skill_name
        broken = []
        for name in wanted:
            page = root / "skills" / "upstream" / name / "SKILL.md"
            try:
                if skill_name(page.read_text(encoding="utf-8", errors="replace")) != name:
                    broken.append(name)
            except OSError:
                broken.append(name)
        add(PASS if not broken else FAIL, "skill packs installed",
            f"{len(wanted) - len(broken)} of {len(wanted)} skills" + (f"; missing or damaged: {', '.join(broken)}" if broken else ""),
            "" if not broken else "run: local-coworker add skills")
    _skills_in_use(ctx, config, add)
    # --- extra plugins
    extra = (components.get("plugins") or {}).get("installed") or []
    if extra:
        enabled = ((config.get("plugins") or {}).get("enabled") or [])
        missing = [name for name in extra if not (root / "plugins" / name / "plugin.yaml").is_file()]
        off = [name for name in extra if name not in enabled and name not in missing]
        again = [name for name in missing if name in ctx.pins["plugin-packs"]]
        add(FAIL if missing else WARN if off else PASS, "extra plugins installed and enabled",
            ", ".join(extra) + (f"; missing: {', '.join(missing)}" if missing else "")
            + (f"; turned off: {', '.join(off)}" if off else ""),
            "run: " + "   and   ".join(
                ([f"local-coworker add plugins {' '.join(again)}"] if again else [])
                + [f"local-coworker remove plugins {name}" for name in missing if name not in again]
                + [f"local-coworker plugins enable {name}" for name in off]) if missing or off else "")
    # --- one skill per name
    names: dict = {}
    for page in sorted((root / "skills").glob("*/*/SKILL.md")) + sorted((root / "skills").glob("*/SKILL.md")):
        try:
            from ..install.steps.skills import skill_name
            name = skill_name(page.read_text(encoding="utf-8", errors="replace")) or page.parent.name
        except OSError:
            continue
        names.setdefault(name, []).append(str(page.parent.relative_to(root)))
    twice = {name: places for name, places in names.items() if len(places) > 1}
    add(PASS if not twice else WARN, "each skill name is used once",
        "; ".join(f"{name}: {' and '.join(places)}" for name, places in sorted(twice.items())) or f"{len(names)} skills",
        "" if not twice else "Hermes loads only one of a pair: remove or rename the other")
    # --- voice
    tts = config.get("tts") or {}
    if tts.get("provider") == "qwen3-tts":
        python = root / "tools/qwen3-tts/venv/bin/python"
        clip = root / "models/speech/voices/default.wav"
        add(PASS if python.exists() else FAIL, "voice engine installed", str(python), "" if python.exists() else "run: local-coworker add voice")
        add(PASS if clip.exists() else WARN, "voice clip present", str(clip),
            "" if clip.exists() else "record a short clip there and put its words in default.txt")
    else:
        add(SKIP, "spoken replies", "not installed")
    stt = config.get("stt") or {}
    if "listen" in components and stt.get("provider") == "nemotron":
        python = root / "tools/asr/venv/bin/python"
        model = root / "models/speech/nemotron-asr"
        wanted = [item["path"] for item in ctx.pins["nemotron-asr"]["files"]]
        missing = [name for name in wanted if not (model / name).exists()]
        ok = python.exists() and not missing and (root / "bin/nemo-asr.py").exists()
        add(PASS if ok and stt.get("enabled") else FAIL, "voice typing installed",
            "Nemotron recogniser" if ok else ("missing: " + ", ".join(missing[:3]) if missing else "runtime missing"),
            "" if ok else "run: local-coworker add listen")
    elif "listen" in components:
        code = "import faster_whisper"
        ok = subprocess.run([str(ctx.hermes_python()), "-c", code], capture_output=True, check=False).returncode == 0
        add(PASS if ok and stt.get("enabled") else FAIL, "voice typing installed",
            f"faster-whisper {'imports' if ok else 'is missing'}, stt.enabled={stt.get('enabled')}",
            "" if ok else "run: local-coworker add listen")
    else:
        add(SKIP, "voice typing", "not installed")
    if "raven" in components:
        from ..install.steps import raven_installed
        ok = raven_installed(ctx) and (root / "bin/raven-local").exists()
        add(PASS if ok else FAIL, "Raven installed", ctx.pins["raven"]["version"] if ok else "missing or another version",
            "" if ok else "run: local-coworker add raven")
    # --- secrets and launchers
    env_file = root / ".env"
    if env_file.exists():
        mode = stat.S_IMODE(env_file.stat().st_mode)
        add(PASS if mode == 0o600 else FAIL, ".env readable only by you", oct(mode),
            "" if mode == 0o600 else f"run: chmod 600 {env_file}")
    launcher = which("local-coworker") or which("coworker")
    add(PASS if launcher else WARN, "launcher on PATH", launcher or "not found",
        "" if launcher else f"run: {root / 'bin' / 'coworker'}   or add ~/.local/bin to PATH")
    wrapper = root / "bin" / "coworker"
    if wrapper.exists():
        fixed = "HERMES_HOME=/" in wrapper.read_text(encoding="utf-8")
        add(WARN if fixed else PASS, "launcher finds the install by its own location",
            "a fixed path is written into bin/coworker" if fixed else "yes",
            "run: local-coworker add agent-files" if fixed else "")
    # --- live
    if live:
        try:
            done = subprocess.run([str(ctx.hermes_bin), "-z", "Reply with the single word READY. No tools."],
                                  capture_output=True, text=True, timeout=900, env=dict(os.environ, **ctx.env()), check=False)
            ok, detail = "READY" in done.stdout, done.stdout.strip()[-60:] or done.stderr.strip()[-120:]
        except subprocess.TimeoutExpired:
            ok, detail = False, "no answer in 15 minutes"
        add(PASS if ok else FAIL, "the default model answers", detail,
            "" if ok else "run: local-coworker gateway restart --detach   and look at logs/llama-server.log")
    else:
        add(SKIP, "the default model answers", "run with --live to load the model and ask it")
    return rows


def report(rows) -> int:
    width = max(len(check) for _, check, _, _ in rows)
    for status, check, detail, fix in rows:
        say(f"  {status:4}  {check:<{width}}  {detail}")
        if fix and status in (FAIL, WARN):
            say(f"        {'':<{width}}  -> {fix}")
    failed = sum(1 for status, *_ in rows if status == FAIL)
    warned = sum(1 for status, *_ in rows if status == WARN)
    say(f"\n{len(rows)} checks: {failed} failed, {warned} warnings.")
    return 1 if failed else 0
