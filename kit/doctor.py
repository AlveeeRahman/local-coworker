"""Health checks. Read-only unless ``live`` is asked for, which loads a model."""

from __future__ import annotations

import json
import os
import stat
import subprocess
from pathlib import Path

from . import catalog
from .context import Context
from .stages import engine_facts
from .util import output, say, which

PASS, FAIL, WARN, SKIP = "pass", "FAIL", "warn", "skip"


def read_config(ctx: Context) -> dict:
    code = ("import json,sys\nfrom ruamel.yaml import YAML\n"
            "data=YAML(typ='safe').load(open(sys.argv[1],encoding='utf-8')) or {}\n"
            "print(json.dumps(data,default=str))")
    try:
        done = subprocess.run([str(ctx.hermes_python()), "-I", "-c", code, str(ctx.root / "config.yaml")],
                              capture_output=True, text=True, timeout=60)
        return json.loads(done.stdout) if done.returncode == 0 else {}
    except Exception:  # noqa: BLE001 - a failed read is itself a finding
        return {}


def _mcp_lists(ctx: Context, server: dict) -> tuple[bool, str]:
    env = dict(os.environ)
    argv = [server.get("command", ""), *[os.path.expandvars(str(arg)) for arg in server.get("args", [])]]
    done = subprocess.run(["python3", "-I", str(ctx.root / "checks" / "mcp-call.py"), "--list", "--", *argv],
                          capture_output=True, text=True, timeout=90, env=env)
    tools = [line for line in done.stdout.splitlines() if line.strip()]
    return done.returncode == 0 and bool(tools), f"{len(tools)} tools" if tools else (done.stderr.strip()[-200:] or "no tools")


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
        add(FAIL, "Hermes installed", f"nothing at {ctx.checkout}", "run: kit add hermes")
        return rows
    head = output(["git", "-C", str(ctx.checkout), "rev-parse", "HEAD"])
    add(PASS if head == pin["commit"] else WARN, "Hermes on the pinned commit", head[:10] or "unknown",
        "" if head == pin["commit"] else "run: kit repin   (a `hermes update` moves it)")
    for name in pin["patches"]:
        applied = subprocess.run(["git", "apply", "--check", "--reverse", str(ctx.kit / "patches/hermes-agent" / name)],
                                 cwd=ctx.checkout, capture_output=True).returncode == 0
        add(PASS if applied else FAIL, "Hermes patch applied", name, "" if applied else "run: kit add hermes")
    config = read_config(ctx)
    if not config:
        add(FAIL, "config.yaml readable", str(root / "config.yaml"), "run: coworker config check")
        return rows
    # --- engine
    runtime = config.get("local_runtime") or {}
    binary = runtime.get("engine_binary") or ""
    engine = engine_facts(ctx)
    if binary:
        exists = Path(binary).is_file()
        add(PASS if exists else FAIL, "engine binary exists", binary, "" if exists else "run: kit add engine")
        # Only this user's server: on a shared machine a colleague's is none of our business.
        running = output(["pgrep", "-u", str(os.getuid()), "-a", "-x", "llama-server"])
        if running:
            same = any(binary in line for line in running.splitlines())
            add(PASS if same else FAIL, "the running model server is that engine",
                running.splitlines()[0].split()[1] if running else "",
                "" if same else "run: coworker gateway restart --detach")
        else:
            add(SKIP, "the running model server is that engine", "no model server running (it starts on first use)")
        if root.resolve() not in Path(binary).resolve().parents:
            add(WARN, "engine inside the install folder", binary,
                "the install depends on a folder outside it; `kit add engine` builds a copy inside")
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
            add(FAIL, "launch profiles readable", str(profiles_path), "run: kit profiles")
    if profile_doc and binary:
        tag = (profile_doc.get("engine") or {}).get("tag")
        same = tag == runtime.get("engine_tag")
        add(PASS if same else FAIL, "launch profiles match the engine", f"profile {tag}, engine {runtime.get('engine_tag')}",
            "" if same else "run: kit profiles")
    staged = sorted(path for path in ctx.models_dir.glob("*.gguf")) if ctx.models_dir.exists() else []
    broken = [path.name for path in staged if not path.exists()]
    add(PASS if staged and not broken else (FAIL if broken else WARN), "model files present",
        f"{len(staged)} files" + (f", broken links: {', '.join(broken)}" if broken else ""),
        "" if staged and not broken else "run: kit add model")
    for model_id, record in (state.get("models") or {}).items():
        if record.get("engine") == "tandem":
            entry = (profile_doc.get("models") or {}).get(model_id)
            if entry is None:
                add(FAIL, f"launch profile for {model_id}", "missing", "run: kit profiles")
            elif (entry.get("evidence") or {}).get("estimated"):
                add(WARN, f"launch profile for {model_id}", f"window {entry.get('window')} is an estimate",
                    "run: kit doctor --live   then check the model answers at that window")
            else:
                add(PASS, f"launch profile for {model_id}", f"window {entry.get('window')}, measured")
    for name, entry in (profile_doc.get("models") or {}).items():
        projector = entry.get("projector")
        if projector:
            there = (ctx.assets_dir / projector).exists()
            add(PASS if there else WARN, f"image projector for {name}", projector,
                "" if there else "the model runs text-only until the projector is downloaded: kit add model")
    add(PASS if default else WARN, "default model set", default or "none", "" if default else "run: coworker model")
    # --- memory
    brain = root / "bin" / "project-brain"
    if (config.get("memory") or {}).get("provider") == "project-brain":
        done = subprocess.run([str(brain), "path"], capture_output=True, text=True, cwd=root, timeout=60) \
            if brain.exists() else None
        ok = done is not None and done.returncode == 0
        add(PASS if ok else FAIL, "project memory answers", (done.stdout.strip() if ok else "not working")[-80:],
            "" if ok else "run: kit add overlay")
    else:
        add(SKIP, "project memory", "not enabled")
    # --- MCP servers
    servers = config.get("mcp_servers") or {}
    for name in ("playwright", "deskdive"):
        server = servers.get(name)
        if not server or not server.get("enabled", True):
            add(SKIP, f"{name} tools", "not installed")
            continue
        try:
            ok, detail = _mcp_lists(ctx, server)
        except subprocess.TimeoutExpired:
            ok, detail = False, "no answer in 90 s"
        add(PASS if ok else FAIL, f"{name} tools answer", detail,
            "" if ok else f"run: kit add {'browser' if name == 'playwright' else 'desktop'}")
    if servers.get("deskdive"):
        has_wmctrl = bool(which("wmctrl")) or (root / "tools/wmctrl/wmctrl").exists()
        add(PASS if has_wmctrl else FAIL, "wmctrl for window focus", "found" if has_wmctrl else "missing",
            "" if has_wmctrl else "run: sudo apt install wmctrl")
        add(PASS if ctx.hw["display"] == "x11" else WARN, "X11 session for desktop control", ctx.hw["display"],
            "" if ctx.hw["display"] == "x11" else "on native Wayland DeskDive can only watch")
        vision = [name for name, entry in (profile_doc.get("models") or {}).items() if entry.get("projector")]
        vision += [m["id"] for m in catalog.models() if m.get("projector") and m["engine"] == "any"
                   and (ctx.models_dir / m["files"][0]["path"].rsplit("/", 1)[-1]).exists()
                   and (ctx.assets_dir / m["projector"]["local"]).exists()]
        add(PASS if vision else FAIL, "a model that reads images, for desktop control",
            ", ".join(sorted(set(vision))) or "none",
            "" if vision else "run: kit add model   and choose one that reads images")
    # --- skill packs
    wanted = (components.get("skills") or {}).get("installed") or []
    if wanted:
        from .stages import skill_name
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
            "" if not broken else "run: kit add skills")
    # --- extra plugins
    extra = (components.get("plugins") or {}).get("installed") or []
    if extra:
        enabled = ((config.get("plugins") or {}).get("enabled") or [])
        missing = [name for name in extra if not (root / "plugins" / name / "plugin.yaml").is_file()]
        off = [name for name in extra if name not in enabled and name not in missing]
        add(PASS if not missing and not off else FAIL, "extra plugins installed and enabled",
            ", ".join(extra) + (f"; missing: {', '.join(missing)}" if missing else "")
            + (f"; not enabled: {', '.join(off)}" if off else ""),
            "" if not missing and not off else "run: kit add plugins " + " ".join(missing + off))
    # --- one skill per name
    names: dict = {}
    for page in sorted((root / "skills").glob("*/*/SKILL.md")) + sorted((root / "skills").glob("*/SKILL.md")):
        try:
            from .stages import skill_name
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
        add(PASS if python.exists() else FAIL, "voice engine installed", str(python), "" if python.exists() else "run: kit add voice")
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
            "" if ok else "run: kit add listen")
    elif "listen" in components:
        code = "import faster_whisper"
        ok = subprocess.run([str(ctx.hermes_python()), "-c", code], capture_output=True).returncode == 0
        add(PASS if ok and stt.get("enabled") else FAIL, "voice typing installed",
            f"faster-whisper {'imports' if ok else 'is missing'}, stt.enabled={stt.get('enabled')}",
            "" if ok else "run: kit add listen")
    else:
        add(SKIP, "voice typing", "not installed")
    # --- secrets and launchers
    env_file = root / ".env"
    if env_file.exists():
        mode = stat.S_IMODE(env_file.stat().st_mode)
        add(PASS if mode == 0o600 else FAIL, ".env readable only by you", oct(mode),
            "" if mode == 0o600 else f"run: chmod 600 {env_file}")
    launcher = which("hermes-coworker") or which("coworker")
    add(PASS if launcher else WARN, "launcher on PATH", launcher or "not found",
        "" if launcher else f"run: {root / 'bin' / 'coworker'}   or add ~/.local/bin to PATH")
    wrapper = root / "bin" / "coworker"
    if wrapper.exists():
        fixed = "HERMES_HOME=/" in wrapper.read_text(encoding="utf-8")
        add(WARN if fixed else PASS, "launcher finds the install by its own location",
            "a fixed path is written into bin/coworker" if fixed else "yes",
            "run: kit add overlay" if fixed else "")
    # --- live
    if live:
        try:
            done = subprocess.run([str(ctx.hermes_bin), "-z", "Reply with the single word READY. No tools."],
                                  capture_output=True, text=True, timeout=900, env=dict(os.environ, **ctx.env()))
            ok, detail = "READY" in done.stdout, done.stdout.strip()[-60:] or done.stderr.strip()[-120:]
        except subprocess.TimeoutExpired:
            ok, detail = False, "no answer in 15 minutes"
        add(PASS if ok else FAIL, "the default model answers", detail,
            "" if ok else "run: coworker gateway restart --detach   and look at logs/llama-server.log")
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
