"""Command line: install, add, remove, list, doctor, report, update, refresh, uninstall, and the rest."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import (__version__, catalog, cloud, deps, doctor, hf, llmfit, probe, selfupdate, stages,
               ui as ui_mod, uninstall, wizard)
from .context import Context
from .util import KIT_ROOT, KitError, Runner, human, say, step, warn

ROOT_NOTE = Path.home() / ".config" / "local-coworker" / "root"
INSTALL_ORDER = ["hermes", "engine", "keys", "overlay", "addons", "skills", "plugins", "models", "browser", "desktop",
                 "voice",
                 "listen", "traces", "roles", "service"]


def default_root() -> Path:
    if os.environ.get("HERMES_HOME"):
        return Path(os.environ["HERMES_HOME"]).expanduser()
    try:
        noted = ROOT_NOTE.read_text(encoding="utf-8").strip()
        if noted:
            return Path(noted)
    except OSError:
        pass
    return Path.home() / "coworker"


def load_answers(path: str | None) -> dict | None:
    if not path:
        return None
    file = Path(path).expanduser()
    try:
        text = file.read_text(encoding="utf-8")
        if path.endswith(".toml"):
            try:
                import tomllib
            except ImportError as error:  # Python older than 3.11
                raise KitError("a TOML answers file needs Python 3.11 or newer; use a .json file instead") from error
            answers = tomllib.loads(text)
        else:
            answers = json.loads(text)
    except OSError as error:
        raise KitError(f"cannot read the answers file {file}: {error.strerror or error}") from error
    except ValueError as error:
        raise KitError(f"the answers file {file} is not valid {'TOML' if path.endswith('.toml') else 'JSON'}: {error}") from error
    if not isinstance(answers, dict):
        raise KitError(f"the answers file {file} must hold one table of answers")
    if any(str(key).startswith("key_") for key in answers) and file.stat().st_mode & 0o077:
        warn(f"{file} holds API keys and other users on this machine can read it. Run: chmod 600 {file}")
    return answers


def links_from_answers(answers: dict | None) -> list[str]:
    """Models by link are not a question of their own, so an answers file names them in model_links."""
    links = (answers or {}).get("model_links") or []
    if not isinstance(links, list) or not all(isinstance(item, str) for item in links):
        raise KitError('model_links in the answers file must be a list of links, for example ["user/repo:Q4_K_M"]')
    return links


def make_context(args, *, root: Path | None = None, answers: dict | None = None) -> Context:
    root = (root or (Path(args.root).expanduser() if getattr(args, "root", None) else default_root())).resolve()
    dry = bool(getattr(args, "dry_run", False))
    runner = Runner(dry_run=dry, log=None if dry else root / "logs" / "kit.log")
    mode = getattr(args, "ui", "auto")
    if getattr(args, "yes", False):
        mode, answers = "none", answers or {}
    interface = ui_mod.Lazy(mode, answers)
    options = {"models_from": getattr(args, "models_from", None), "engine_binary": getattr(args, "engine_binary", None),
               "deskdive_binary": getattr(args, "deskdive_binary", None),
               "tandem_source": getattr(args, "tandem_source", None),
               "deskdive_source": getattr(args, "deskdive_source", None),
               "voice_weights": getattr(args, "voice_weights", None),
               "tts": getattr(args, "tts", None), "asr": getattr(args, "asr", None),
               "force_links": getattr(args, "force_links", False), "rebuild": getattr(args, "rebuild", False),
               "browser_path": getattr(args, "browser", None), "dry_run": dry,
               "cuda_arch": getattr(args, "cuda_arch", None),
               "tandem": not getattr(args, "no_tandem", False), "links": not getattr(args, "no_links", False)}
    stages.check_root(root)
    return Context(root=root, runner=runner, ui=interface, hw=probe.scan(root), options=options)


# ------------------------------------------------------------------ install
def cmd_install(args) -> int:
    answers = load_answers(args.answers)
    hw = probe.scan(Path(args.root).expanduser() if args.root else None)
    if args.assume_vram is not None or args.assume_ram is not None:
        # "What would this choose on a machine I do not have?" Planning only, so only with --dry-run.
        if not args.dry_run:
            raise KitError("--assume-vram and --assume-ram describe hardware you do not have, so they only "
                           "work with --dry-run")
        hw = probe.assume(hw, args.assume_vram, args.assume_ram)
    if hw["os"] != "Linux" or hw["arch"] != "x86_64":
        raise KitError(f"Local Coworker installs on Linux x86_64 today; this is {hw['os']} {hw['arch']}. "
                       "Other platforms need testers: see CONTRIBUTING.md.")
    mode = "none" if args.yes else args.ui
    interface = ui_mod.Remembering(ui_mod.pick(mode, answers if answers is not None else ({} if args.yes else None)))
    options = {"root": args.root or (answers or {}).get("root") or "~/coworker", "root_fixed": bool(args.root),
               "dry_run": args.dry_run, "force_links": args.force_links, "rebuild": args.rebuild,
               "browser_path": args.browser,
               "models_from": args.models_from, "engine_binary": args.engine_binary,
               "deskdive_binary": args.deskdive_binary, "tandem_source": args.tandem_source,
               "deskdive_source": args.deskdive_source, "voice_weights": args.voice_weights,
               "tts": args.tts, "asr": args.asr,
               "tandem": not args.no_tandem, "links": not args.no_links}
    if args.engine_binary:
        options["tandem"] = True
    options["model_links"] = links_from_answers(answers)
    token = os.environ.get("HF_TOKEN")
    try:
        while True:
            options = wizard.ask(interface, hw, options, token)
            root = Path(options["root"]).expanduser().resolve()
            stages.check_root(root)
            for key in ("voice_clip", "voice_words", "default_model", "cloud_default"):
                if answers and key in answers:
                    options[key] = answers[key]
            # A wrong default model is caught now, not after an hour of downloads.
            chosen = list(options.get("models") or [])
            wanted = options.get("default_model")
            if wanted and wanted not in chosen and not options.get("model_links"):
                raise KitError(f"default_model '{wanted}' is not one of the chosen models: " + (", ".join(chosen) or "none"))
            plan = wizard.plan_text(hw, dict(options, root=str(root)))
            interface.section("Review")
            interface.last.pop("go", None)   # the review always starts on Install, whatever was chosen last time
            choice = interface.choose("go", "Ready to install?", [
                ("install", "Install with these choices" + (" (dry run: nothing is changed)" if args.dry_run else "")),
                ("change", "Change something: go through the questions again, starting from these answers"),
                ("cancel", "Cancel and change nothing")], default="install", detail=plan)
            if choice == "install":
                break
            if choice == "cancel":
                raise ui_mod.Cancelled("cancelled")
    except ui_mod.Cancelled:
        interface.close()
        say("Cancelled. Nothing was changed.")
        return 130
    finally:
        interface.close()   # give the terminal back before any stage prints
    say("\n" + plan)
    # Everything the chosen install needs from this machine, checked before anything is changed,
    # so a missing program is one message now and not a failure half way through.
    lacking = deps.missing(deps.wanted(options))
    if lacking:
        text = "this machine lacks what the chosen install needs:\n" + deps.advice(lacking)
        if args.dry_run:
            say("\nNote: " + text + "\n  A real install would stop here.")
        else:
            raise KitError(text + "\nNothing was changed. Install those and run the same command again.")
    runner = Runner(dry_run=args.dry_run, log=None if args.dry_run else root / "logs" / "kit.log")
    ctx = Context(root=root, runner=runner, ui=interface, hw=hw, options=options)
    order = [name for name in INSTALL_ORDER if _wanted(name, options)]
    if not args.dry_run:
        # Remembered from the start, so `kit doctor` finds this folder even if the install stops half way.
        ROOT_NOTE.parent.mkdir(parents=True, exist_ok=True)
        ROOT_NOTE.write_text(str(root) + "\n", encoding="utf-8")
        runner.note(f"install started: {', '.join(order)}")
    if args.dry_run:
        say("\nDry run: these stages would run, in this order: " + ", ".join(order))
    for index, name in enumerate(order, 1):
        say(f"\n[{index}/{len(order)}] {name}")
        try:
            stages.STAGES[name](ctx)
        except KitError as error:
            runner.note(f"stage {name} failed: {error}")
            raise KitError(f"{error}\n\nThe install stopped at stage '{name}' ({index} of {len(order)}). Fix the "
                           "problem and run the same install command again: finished work is detected and "
                           f"skipped. The log is {root / 'logs' / 'kit.log'}") from error
    if args.dry_run:
        say("\nDry run finished. Nothing was changed.")
        return 0
    # What this install was made with: the versions that were actually on the machine.
    state = ctx.state()
    state["environment"] = probe.environment(hw, __version__)
    ctx.save_state(state)
    step("Checking the install")
    code = doctor.report(doctor.run(ctx, live=False))
    say(f"\nStart the agent with:  coworker        (or {root / 'bin' / 'coworker'})\n"
        "Switch models in chat with /model. Add or remove parts with `kit add` and `kit remove`.\n"
        "`kit doctor --live` loads the default model and asks it to answer.")
    return code


def _wanted(name: str, options: dict) -> bool:
    if name in ("hermes", "overlay", "roles", "service"):
        return True
    if name == "engine":
        return options.get("brain") != "cloud" and (options.get("tandem") or bool(options.get("engine_binary")))
    if name == "models":
        return bool(options.get("models") or options.get("model_links"))
    if name == "keys":
        return bool(options.get("keys"))
    return bool(options.get(name))


# ------------------------------------------------------------------ add / remove / list
def cmd_add(args) -> int:
    ctx = make_context(args)
    what, extra = args.component, args.args
    if what == "model":
        if not extra:
            rows = wizard.catalogue_rows(ctx.hw, bool(stages.engine_facts(ctx)))
            have = set(ctx.state().get("models") or {})
            picked = ctx.ui.checklist("models", "Choose models to add", [
                (row["model"]["id"], wizard.row_label(row), False) for row in rows
                if row["usable"] and row["model"]["id"] not in have])
            link = ctx.ui.text("link", "Or paste a Hugging Face link (empty to skip):") if ctx.ui.interactive else ""
            ctx.options["models"], ctx.options["model_links"] = picked, [link] if link else []
        else:
            ctx.options["models"] = [item for item in extra if catalog.by_id(item)]
            ctx.options["model_links"] = [item for item in extra if not catalog.by_id(item)]
        ctx.options["vision"] = not args.no_vision
        ctx.ui.close()
        stages.stage_models(ctx)
        stages.stage_roles(ctx)
    elif what == "key":
        keys = {}
        wanted = extra or ctx.ui.checklist("providers", "Which keys do you want to add?", [
            (item["id"], f"{item['name']:<44} {item['where']}", False) for item in cloud.PROVIDERS])
        for pid in wanted:
            item = cloud.provider(pid)
            key = os.environ.get(f"KIT_KEY_{pid.upper()}") or ctx.ui.secret(f"key_{pid}", f"{item['name']} key",
                                                                             detail=f"Create one at {item['where']}")
            if key:
                keys[pid] = key
        ctx.options["keys"] = keys
        ctx.ui.close()
        stages.stage_keys(ctx)
    elif what in stages.STAGES:
        if what == "service":
            ctx.options["service"] = True
        if what == "skills" and extra:
            ctx.options["skill_packs"] = list(extra)
        if what == "plugins":
            if not extra:
                packs = ctx.pins["plugin-packs"]
                extra = ctx.ui.checklist("plugin_packs", "Which extra plugins?", [
                    (name, f"{name}: {pack['about']}", bool(pack.get("default"))) for name, pack in packs.items()])
                ctx.ui.close()
            ctx.options["plugin_packs"] = list(extra)
        stages.STAGES[what](ctx)
        if what == "engine" and ctx.options.get("cuda_arch") and not (ctx.hw.get("gpu") or {}).get("vendor") == "nvidia":
            return 0    # built for a GPU that is not here: there is no install to check
        if what in ("browser", "desktop", "plugins"):
            say("  restart the agent's background process to load it: coworker gateway restart --detach")
    else:
        raise KitError(f"cannot add '{what}'. Choose from: model, key, " + ", ".join(sorted(stages.STAGES)))
    if not ctx.runner.dry_run:
        step("Checking")
        return doctor.report(doctor.run(ctx))
    return 0


def cmd_remove(args) -> int:
    ctx = make_context(args)
    what, extra = args.component, args.args
    state = ctx.state()
    if what == "model":
        for model_id in extra:
            record = (state.get("models") or {}).pop(model_id, None)
            if record is None:
                raise KitError(f"'{model_id}' was not installed by the kit. `kit list` shows what was.")
            for path in record["files"]:
                target = ctx.models_dir / path.rsplit("/", 1)[-1]
                shared = [other for other, entry in (state.get("models") or {}).items()
                          if path.rsplit("/", 1)[-1] in [item.rsplit("/", 1)[-1] for item in entry["files"]]]
                if shared:
                    say(f"  keeping {target.name}: {', '.join(shared)} uses it too")
                    continue
                say(f"  removing {target}")
                if not ctx.runner.dry_run and (target.exists() or target.is_symlink()):
                    target.unlink()
            if record.get("projector"):
                projector = ctx.assets_dir / record["projector"]
                if not ctx.runner.dry_run and (projector.exists() or projector.is_symlink()):
                    projector.unlink()
        ctx.save_state(state)
        stages.stage_profiles(ctx)
        # The default, the worker routes and the reasoning levels may all have named the removed model.
        ctx.merge_config({"remove": [f"agent.reasoning_overrides.{model_id}" for model_id in extra]})
        if state.get("models"):
            ctx.options.pop("default_model", None)
            stages.stage_roles(ctx)
        else:
            ctx.merge_config({"set": {"model": {"default": ""}}, "remove": ["delegation.backends.model_map"]})
            say("  no local model is left. Add one with `kit add model`, or pick a cloud model with `coworker model`.")
        return 0
    servers = {"browser": "playwright", "desktop": "deskdive"}
    if what in servers:
        ctx.merge_config({"remove": [f"mcp_servers.{servers[what]}"]})
    elif what == "voice":
        ctx.merge_config({"remove": ["tts.providers.qwen3-tts"], "set": {"tts": {"provider": "edge"}}})
    elif what == "skills":
        stages.remove_skills(ctx)
    elif what == "plugins":
        gone = stages.remove_plugins(ctx, list(extra) or None)
        left = [name for name in (state.get("components", {}).get("plugins") or {}).get("installed") or []
                if name not in gone]
        if left:
            state["components"]["plugins"] = {"installed": left}
            ctx.save_state(state)
            say(f"  removed: {', '.join(gone) or 'nothing'}. Restart: coworker gateway restart --detach")
            return 0
        say(f"  removed: {', '.join(gone) or 'nothing'}. Restart: coworker gateway restart --detach")
    else:
        raise KitError("can remove: model ID, browser, desktop, voice, skills, plugins [name ...]")
    state.get("components", {}).pop(what, None)
    ctx.save_state(state)
    if what == "plugins":
        return 0
    if what == "skills":
        say("  the skill packs were removed. A skill of the same name that you installed yourself was not touched.")
    else:
        say(f"  {what} removed from the configuration. Its files under {ctx.root / 'tools'} were left in place.")
    return 0


def cmd_list(args) -> int:
    ctx = make_context(args)
    state = ctx.state()
    say(f"Install folder: {ctx.root}")
    say("Components: " + (", ".join(sorted(state.get("components", {}))) or "none recorded"))
    for model_id, record in (state.get("models") or {}).items():
        say(f"  model  {model_id}  {human(record.get('bytes', 0))}" + ("  reads images" if record.get("projector") else ""))
    if state.get("roles"):
        say("Roles: " + ", ".join(f"{role}={model}" for role, model in state["roles"].items()))
    return 0


# ------------------------------------------------------------------ doctor / probe / models
def cmd_doctor(args) -> int:
    ctx = make_context(args)
    say(f"Checking {ctx.root}\n")
    return doctor.report(doctor.run(ctx, live=args.live))


def cmd_probe(args) -> int:
    hw = probe.scan(Path(args.root).expanduser() if args.root else None)
    if args.json:
        say(json.dumps(hw, indent=2))
    else:
        say("\n".join(probe.summary(hw)))
        tools = ", ".join(f"{name} {version}" for name, version in hw["tools"].items() if version)
        say(f"Tools    {tools}")
        say("Browsers " + (", ".join(hw["browsers"]) or "none from a system package"))
    return 0


def cmd_models(args) -> int:
    hw = probe.scan()
    token = os.environ.get("HF_TOKEN")
    if args.action == "catalog":
        tandem = wizard.can_build_tandem(hw)[0]
        rows = wizard.catalogue_rows(hw, tandem)
        marked = set(wizard.recommend(rows))
        for row in rows:
            say(("* " if row["model"]["id"] in marked else "  ") + wizard.row_label(row))
        say("\n* recommended for this machine")
    elif args.action == "suggest":
        for item in wizard.suggest_from_hf(hw, token, query=" ".join(args.args)):
            say("  " + wizard.suggestion_label(item))
            say(f"      add with: kit add model {item['link']}")
    elif args.action == "llmfit":
        use_case = args.args[0] if args.args else ""
        if use_case and use_case not in llmfit.USE_CASES:
            raise KitError("use case is one of: " + ", ".join(llmfit.USE_CASES))
        for row in llmfit.recommend(use_case=use_case):
            say("  " + llmfit.label(row))
            say(f"      add with: kit add model {row['repo']}")
        say("\nScored by llmfit for stock llama.cpp; it does not know the Tandem engine.")
    elif args.action == "inspect":
        if not args.args:
            raise KitError("usage: kit models inspect LINK")
        ctx = make_context(args)
        for model in stages.model_from_link(ctx, args.args[0]):
            verdict = model["verdict"]
            say(f"  {model['id']}\n      {human(sum(item['bytes'] for item in model['files']))} in "
                f"{len(model['files'])} file(s), {model['kind']}, native context {model['native_context'] or 'unknown'}, "
                f"projector: {'yes' if model['projector'] else 'no'}\n      {verdict.speed}: {verdict.text} ({verdict.reason})")
    elif args.action == "verify":
        bad = 0
        for model in catalog.models():
            tree = {item["path"]: item["bytes"] for item in hf.repo_tree(model["repo"], model.get("revision", "main"), token)}
            wanted = list(model["files"]) + ([model["projector"]] if model.get("projector") else [])
            wrong = [f"{item['path']} (catalogue {item['bytes']}, hub {tree.get(item['path'], 'missing')})"
                     for item in wanted if tree.get(item["path"]) != item["bytes"]]
            bad += bool(wrong)
            say(f"  {'ok  ' if not wrong else 'DIFF'}  {model['id']}" + ("".join(f"\n        {line}" for line in wrong)))
        return 1 if bad else 0
    return 0


def cmd_default(args) -> int:
    """Show or set the default model, and optionally how hard it thinks."""
    ctx = make_context(args)
    models = ctx.state().get("models") or {}
    if not args.model:
        current = (doctor.read_config(ctx).get("model") or {}).get("default", "")
        say(f"Default model: {current or 'none'}")
        for model_id in models:
            say(f"  {'*' if model_id == current else ' '} {model_id}")
        say("\nSet with: kit default MODEL [--effort low|medium|high]")
        return 0
    if models and args.model not in models:
        raise KitError(f"'{args.model}' is not installed. Installed: " + (", ".join(models) or "none"))
    patch = {"set": {"model": {"default": args.model, "provider": "llamacpp"}}}
    if args.effort:
        patch["set"]["agent"] = {"reasoning_overrides": {args.model: args.effort}}
    changed = ctx.merge_config(patch)
    state = ctx.state()
    state["roles"] = dict(state.get("roles") or {}, default=args.model)
    ctx.save_state(state)
    say(f"Default model: {args.model}" + (f", reasoning {args.effort}" if args.effort else "")
        + ("" if changed or ctx.runner.dry_run else "  (already set)"))
    say("New chats use it. In a chat, /model switches models and /effort <level> changes the thinking level.")
    return 0


def cmd_adopt(args) -> int:
    """Record an install that was set up by hand, so `kit add`, `remove` and `doctor` can manage it."""
    ctx = make_context(args)
    if not ctx.hermes_bin.exists():
        raise KitError(f"no Hermes install at {ctx.root}")
    config = doctor.read_config(ctx)
    state = ctx.state()
    components = state.setdefault("components", {})
    pin = ctx.pins["hermes-agent"]
    components["hermes"] = {"commit": stages._head(ctx.checkout), "version": pin["version"]}
    binary = (config.get("local_runtime") or {}).get("engine_binary") or ""
    if binary and Path(binary).is_file():
        tag, commit = stages._engine_version(Path(binary))
        components["engine"] = {"kind": "tandem", "binary": binary, "tag": tag, "commit": commit}
    else:
        components["engine"] = {"kind": "stock"}
    servers = config.get("mcp_servers") or {}
    if "playwright" in servers:
        components["browser"] = {"browser": "adopted"}
    if "deskdive" in servers:
        components["desktop"] = {"commit": ctx.pins["deskdive"]["commit"]}
    if (config.get("tts") or {}).get("provider") == "qwen3-tts":
        components["voice"] = {"installed": True}
    if (ctx.root / "plugins" / "ponytail").exists():
        components["addons"] = {"installed": True}
    stamped = sorted(page.parent.name for page in (ctx.root / "skills" / "upstream").glob("*/UPSTREAM.md")
                     if any(page.parent.name == spec["name"] for pack in ctx.pins["skill-packs"].values()
                            for spec in pack["skills"]))
    if stamped:
        components["skills"] = {"installed": stamped}
    extra = sorted(name for name in ctx.pins["plugin-packs"] if (ctx.root / "plugins" / name / "UPSTREAM.md").is_file())
    if extra:
        components["plugins"] = {"installed": extra}
    if (ctx.root / "plugins" / "project-brain").exists():
        components["overlay"] = {"installed": True}
    models = state.setdefault("models", {})
    for model in catalog.models():
        names = [item["path"].rsplit("/", 1)[-1] for item in model["files"]]
        if not all((ctx.models_dir / name).exists() for name in names):
            continue
        projector = model.get("projector") or {}
        have_projector = bool(projector) and (ctx.assets_dir / projector["local"]).exists()
        models[model["id"]] = {
            "repo": model["repo"], "revision": model.get("revision", "main"),
            "files": [item["path"] for item in model["files"]], "bytes": sum(item["bytes"] for item in model["files"]),
            "kind": model["kind"], "projector": projector["local"] if have_projector else None,
            "engine": model["engine"], "roles": model.get("roles", []), "native_context": 0}
    default = (config.get("model") or {}).get("default")
    if default:
        state["roles"] = dict(state.get("roles") or {}, default=default)
    ctx.save_state(state)
    if not ctx.runner.dry_run:
        ROOT_NOTE.parent.mkdir(parents=True, exist_ok=True)
        ROOT_NOTE.write_text(str(ctx.root) + "\n", encoding="utf-8")
    say(f"Adopted {ctx.root}")
    say("  components: " + ", ".join(sorted(components)))
    say("  models:     " + (", ".join(sorted(models)) or "none from the catalogue"))
    return 0


def cmd_profiles(args) -> int:
    ctx = make_context(args)
    if args.context is not None:
        if args.context != "auto" and not (args.context.isdigit() and int(args.context) >= 2048):
            raise KitError("--context takes a number of tokens, such as 272000 or 131072, or the word auto")
        window = None if args.context == "auto" else int(args.context)
        if args.model:
            ctx.options["context_window_for"] = (args.model, window)
        else:
            ctx.options["context_window"] = window
    elif args.model:
        raise KitError("--model goes with --context: kit profiles --model ID --context 131072")
    stages.stage_profiles(ctx)
    say(f"  wrote {ctx.runtime_dir / 'launch-profiles.json'}. Restart to apply: coworker gateway restart --detach")
    return 0


def cmd_repin(args) -> int:
    """Put Hermes back on the pinned commit and re-apply the patch after a `hermes update`."""
    return repin(make_context(args))


def repin(ctx) -> int:
    pin = ctx.pins["hermes-agent"]
    step("Returning Hermes to the pinned commit")
    dirty = ctx.runner.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ctx.checkout,
                           capture=True, quiet=True, check=False)
    if dirty is not None and dirty.stdout.strip():
        ctx.runner.run(["git", "stash", "push", "-m", "kit repin"], cwd=ctx.checkout)
        warn("local changes in the Hermes checkout were stashed (git stash list shows them)")
    ctx.runner.run(["git", "fetch", "--filter=blob:none", "origin", pin["commit"]], cwd=ctx.checkout, check=False)
    ctx.runner.run(["git", "checkout", "--detach", pin["commit"]], cwd=ctx.checkout)
    stages.apply_patches(ctx, ctx.checkout, ctx.kit / "patches" / "hermes-agent", pin["patches"])
    say("  done. Restart: coworker gateway restart --detach")
    return 0


# ------------------------------------------------------------------ update / refresh / uninstall / report
def cmd_update(args) -> int:
    """Replace the kit with the newest release, then bring the install in line with it."""
    home = selfupdate.managed_home()
    latest = selfupdate.latest_version()
    if not selfupdate.newer(latest):
        say(f"Local Coworker {__version__} is the newest release.")
        return 0
    if args.check:
        say(f"Local Coworker {latest} is available (this is {__version__}). Run: kit update")
        return 0
    if home is None:
        say(f"Local Coworker {latest} is available (this is {__version__}).\n"
            f"This kit is a source checkout at {KIT_ROOT}, so it is not replaced for you: "
            "update it with `git pull`, then run `kit refresh`.")
        return 0
    step(f"Updating the kit from {__version__} to {latest}")
    if args.dry_run:
        say(f"  would download, check and unpack local-coworker-{latest}.tar.gz into {home / 'versions' / latest}")
        return 0
    selfupdate.install_release(home, latest)
    say(f"  the kit is now {latest}")
    root = (Path(args.root).expanduser() if args.root else default_root()).resolve()
    if not (root / "kit-state.json").is_file():
        say(f"  no install was found at {root}, so there is nothing else to update.")
        return 0
    # The new kit applies its own pins: this process is still the old one.
    return subprocess.call([str(home / "current" / "kit.sh"), "refresh", "--root", str(root), "--ui", "none"])


def cmd_refresh(args) -> int:
    """Bring an install in line with this kit's pins: Hermes and its patch, the kit's own files, and
    the small components. Anything that would need a rebuild or a large download is named, not done."""
    ctx = make_context(args)
    state = ctx.state()
    components = state.get("components", {})
    if not ctx.hermes_bin.exists() and not ctx.runner.dry_run:
        raise KitError(f"Hermes is not installed at {ctx.checkout}. Run the installer first.")
    pin = ctx.pins["hermes-agent"]
    if not ctx.runner.dry_run and stages._head(ctx.checkout) != pin["commit"]:
        repin(ctx)
    else:
        stages.apply_patches(ctx, ctx.checkout, ctx.kit / "patches" / "hermes-agent", pin["patches"])
    stages.stage_overlay(ctx)
    if state.get("models"):
        stages.stage_profiles(ctx)
    for name in ("addons", "skills", "plugins", "traces"):
        if name in components:
            if name == "plugins":
                ctx.options["plugin_packs"] = list((components["plugins"] or {}).get("installed") or [])
            if name == "skills":
                # Only the packs this install took, not every pack the new kit knows.
                have = set((components["skills"] or {}).get("installed") or [])
                ctx.options["skill_packs"] = [pack for pack, spec in ctx.pins["skill-packs"].items()
                                              if have & {skill["name"] for skill in spec["skills"]}]
                if not ctx.options["skill_packs"]:
                    continue
            stages.STAGES[name](ctx)
    advice = []
    engine = components.get("engine") or {}
    if engine.get("kind") == "tandem" and engine.get("commit") and \
            not ctx.pins["tandem.cpp"]["commit"].startswith(str(engine["commit"])):
        advice.append("the Tandem engine pin changed: kit add engine --rebuild   (about 10 minutes)")
    desktop = components.get("desktop") or {}
    if desktop.get("commit") and desktop["commit"] != ctx.pins["deskdive"]["commit"]:
        advice.append("the DeskDive pin changed: kit add desktop --rebuild")
    if advice:
        say("\nNot done for you, because each takes a build:\n  " + "\n  ".join(advice))
    if ctx.runner.dry_run:
        return 0
    step("Checking")
    say("  restart the agent's background process to load the changes: coworker gateway restart --detach")
    return doctor.report(doctor.run(ctx))


def cmd_uninstall(args) -> int:
    root = (Path(args.root).expanduser() if args.root else default_root())
    uninstall.check(root)
    root = root.resolve()
    home = selfupdate.managed_home()
    remove_kit = bool(args.kit and home)
    found = uninstall.plan(root, KIT_ROOT, Path.home() / ".local" / "bin", home, purge=args.purge,
                           remove_kit=remove_kit)
    say(uninstall.describe(found, home, remove_kit) + "\n")
    runner = Runner(dry_run=args.dry_run)
    if not args.yes and not args.dry_run:
        interface = ui_mod.pick("plain" if args.ui in ("auto", "tui", "dialog") else args.ui)
        if not interface.interactive:
            raise KitError("no terminal to ask on. Add --yes to go ahead, or --dry-run to see what would happen.")
        question = (f"Delete {root} and everything in it? This cannot be undone." if args.purge
                    else f"Remove the program files from {root}?")
        if not interface.confirm("go", question, default=False):
            say("Nothing was removed.")
            return 0

    def stop():
        hermes = root / "hermes-agent" / ".hermes" / "bin" / "hermes"
        if hermes.exists():
            env = {"HERMES_HOME": str(root)}
            for action in ("stop", "uninstall"):
                # Stops the background process and removes the login service, if there is one.
                runner.run([hermes, "gateway", action], env=env, check=False, capture=True, quiet=True, timeout=120)

    uninstall.run(found, runner, stop)
    if not args.dry_run and ROOT_NOTE.is_file() and ROOT_NOTE.read_text(encoding="utf-8").strip() == str(root):
        ROOT_NOTE.unlink()
    if remove_kit:
        say(f"  removing the kit at {home}")
        if not args.dry_run:
            shutil.rmtree(home, ignore_errors=True)
    say("\nDone." if not args.dry_run else "\nDry run: nothing was removed.")
    if not args.purge:
        say(f"Your notes, keys, settings and chat history are still in {root}. Install into the same folder to "
            "use them again, or run `kit uninstall --purge` to delete them.")
    say("Left as they are: the download caches of uv and npm (~/.cache/uv, ~/.npm), and the line that puts "
        "~/.local/bin on your PATH.")
    return 0


def cmd_deps(args) -> int:
    """Show what the kit needs from the machine, and what of it is missing here."""
    data = deps.manifest()
    if args.markdown:
        say(deps.markdown())
        return 0
    if args.apt is not None or args.dnf is not None:
        names = args.apt if args.apt is not None else args.dnf
        unknown = [name for name in names if name not in data]
        if unknown:
            raise KitError(f"unknown component: {', '.join(unknown)}. There are: {', '.join(data)}")
        say(" ".join(deps.packages(names or ["core"], "apt" if args.apt is not None else "dnf")))
        return 0
    lacking = 0
    for name, part in data.items():
        say(f"\n{part['what']} ({name})")
        for need in part["needs"]:
            ok, found = deps.present(need)
            if need.get("provided_by"):
                status = "comes with Hermes"
            elif ok:
                status = "ok"
            elif need.get("optional"):
                status = "optional, not found"
            else:
                status, lacking = "MISSING", lacking + (1 if name == "core" else 0)
            say(f"  {status:<19} {deps.label(need):<22} {need['why']}")
    say("\n`kit deps --apt core engine` prints the Ubuntu packages for those components.")
    return 1 if lacking else 0


def cmd_report(args) -> int:
    from . import report
    ctx = make_context(args)
    say(report.build(ctx))
    say("\nRead it before you post it. Names, the home folder and key-shaped text were replaced, "
        "but only you know what else is private.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="kit", description="Install and maintain a local Hermes agent.")
    parser.add_argument("--version", action="version", version=f"local-coworker {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p):
        p.add_argument("--root", help="install folder (default: ~/coworker, or the last one installed)")
        p.add_argument("--dry-run", action="store_true", help="print what would be done and change nothing")
        p.add_argument("--ui", choices=["auto", "tui", "dialog", "plain", "none"], default="auto",
                       help="how to ask questions (default: full screen on a terminal, else boxes, else prompts)")
        p.add_argument("--yes", action="store_true", help="ask nothing and take every default")
        p.add_argument("--models-from", metavar="DIR", help="link model files already under DIR instead of downloading")
        p.add_argument("--engine-binary", metavar="PATH", help="use this llama-server instead of building Tandem")
        p.add_argument("--deskdive-binary", metavar="PATH", help="use this DeskDive binary instead of building it")
        p.add_argument("--tandem-source", metavar="DIR", help="a prepared tandem.cpp tree to copy instead of cloning")
        p.add_argument("--deskdive-source", metavar="DIR", help="a prepared DeskDive tree to copy instead of cloning")
        p.add_argument("--voice-weights", metavar="DIR", help="an existing Qwen3-TTS model folder to link")
        p.add_argument("--no-tandem", action="store_true", help="keep Hermes's own engine")
        p.add_argument("--no-links", action="store_true", help="do not create commands in ~/.local/bin")
        p.add_argument("--force-links", action="store_true",
                       help="point the ~/.local/bin commands here even if they belong to another install")
        p.add_argument("--rebuild", action="store_true", help="build the engine again even if it is already built")
        p.add_argument("--cuda-arch", metavar="CAPS",
                       help="compile the engine for these CUDA compute capabilities (89, or 75;86;89) instead of "
                            "this machine's GPU; with no GPU here the engine is built and checked but not used")
        p.add_argument("--browser", metavar="PATH", help="the browser Playwright should drive, instead of testing for one")
        p.add_argument("--no-vision", action="store_true", help="skip image projectors")
        p.add_argument("--tts", help="speech engine for `add voice`: qwen3-tts (default), piper, kittentts")
        p.add_argument("--asr", help="recogniser for `add listen`: nemotron (default), whisper-base, whisper-small, "
                                     "whisper-medium, whisper-large-v3-turbo")

    p = sub.add_parser("install", help="ask a few questions and install")
    common(p)
    p.add_argument("--answers", metavar="FILE", help="JSON or TOML file with the answers; asks nothing")
    p.add_argument("--assume-vram", type=float, metavar="GIB",
                   help="with --dry-run: plan for an NVIDIA GPU with this much memory instead of this machine's")
    p.add_argument("--assume-ram", type=float, metavar="GIB",
                   help="with --dry-run: plan for this much system memory")
    p.set_defaults(func=cmd_install)
    for name, func, text in (("add", cmd_add, "add one component: model, key, browser, desktop, voice, addons, ..."),
                             ("remove", cmd_remove, "remove a model, browser, desktop or voice")):
        p = sub.add_parser(name, help=text)
        common(p)
        p.add_argument("component")
        p.add_argument("args", nargs="*")
        p.set_defaults(func=func)
    p = sub.add_parser("list", help="show what the kit installed")
    common(p)
    p.set_defaults(func=cmd_list)
    p = sub.add_parser("doctor", help="check the install and say how to fix what is wrong")
    common(p)
    p.add_argument("--live", action="store_true", help="also load the default model and ask it to answer")
    p.set_defaults(func=cmd_doctor)
    p = sub.add_parser("probe", help="show what the kit sees on this machine")
    p.add_argument("--root", help="measure free disk space where this folder is (default: your home folder)")
    p.add_argument("--json", action="store_true", help="print the scan as JSON")
    p.set_defaults(func=cmd_probe)
    p = sub.add_parser("models", help="catalog | llmfit [use-case] | suggest [words] | inspect LINK | verify")
    common(p)
    p.add_argument("action", choices=["catalog", "llmfit", "suggest", "inspect", "verify"])
    p.add_argument("args", nargs="*")
    p.set_defaults(func=cmd_models)
    p = sub.add_parser("default", help="show or set the default model and its reasoning level")
    common(p)
    p.add_argument("model", nargs="?")
    p.add_argument("--effort", choices=["none", "minimal", "low", "medium", "high", "xhigh"])
    p.set_defaults(func=cmd_default)
    p = sub.add_parser("adopt", help="record an existing hand-built install so the kit can manage it")
    common(p)
    p.set_defaults(func=cmd_adopt)
    p = sub.add_parser("profiles", help="rewrite the launch profiles for the installed models")
    common(p)
    p.add_argument("--context", metavar="TOKENS",
                   help="context window for every model, such as 272000 or 131072; auto picks the largest that fits")
    p.add_argument("--model", metavar="ID", help="with --context: change the window of this one model only")
    p.set_defaults(func=cmd_profiles)
    p = sub.add_parser("update", help="replace the kit with the newest release and bring the install in line")
    common(p)
    p.add_argument("--check", action="store_true", help="only say whether a newer release exists")
    p.set_defaults(func=cmd_update)
    p = sub.add_parser("refresh", help="bring the install in line with this kit's pins (after an update or a git pull)")
    common(p)
    p.set_defaults(func=cmd_refresh)
    p = sub.add_parser("uninstall", help="remove the program files; your notes, keys and settings stay unless --purge")
    common(p)
    p.add_argument("--purge", action="store_true", help="delete the whole install folder, your notes and keys included")
    p.add_argument("--kit", action="store_true", help="also delete the kit itself, when get.sh installed it")
    p.set_defaults(func=cmd_uninstall)
    p = sub.add_parser("deps", help="what the kit needs from the machine, and what of it is missing here")
    p.add_argument("--markdown", action="store_true", help="print the list as a page (docs/dependencies.md)")
    p.add_argument("--apt", nargs="*", metavar="COMPONENT", help="print Ubuntu/Debian package names for components")
    p.add_argument("--dnf", nargs="*", metavar="COMPONENT", help="print Fedora package names for components")
    p.set_defaults(func=cmd_deps)
    p = sub.add_parser("report", help="print a description of the install that is safe to paste into an issue")
    common(p)
    p.set_defaults(func=cmd_report)
    p = sub.add_parser("repin", help="return Hermes to the pinned commit and re-apply the patch")
    common(p)
    p.set_defaults(func=cmd_repin)
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    # A full-screen interface left open would swallow the error message, so close it on any exit.
    import atexit
    import curses

    def _restore():
        try:
            if not curses.isendwin():
                curses.endwin()
        except curses.error:
            pass

    atexit.register(_restore)
    try:
        return args.func(args) or 0
    except ui_mod.Cancelled:
        say("Cancelled.")
        return 130
    except KitError as error:
        print(f"\nerror: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nInterrupted. Run the same command again to continue: finished steps are skipped.", file=sys.stderr)
        return 130
    except BrokenPipeError:
        # The reader went away (`kit list | head`). Exit quietly instead of printing a traceback.
        try:
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        except OSError:
            pass
        return 141
    except Exception as error:  # noqa: BLE001 - a traceback is not an answer; say what happened and where to look
        if os.environ.get("KIT_DEBUG"):
            raise
        root = getattr(args, "root", None) or str(default_root())
        print(f"\nerror: unexpected failure ({type(error).__name__}: {error}).\n"
              f"This is a bug in the installer. Please report it with the last lines of "
              f"{Path(root).expanduser() / 'logs' / 'kit.log'}.\nRun again with KIT_DEBUG=1 for the full trace.",
              file=sys.stderr)
        return 2
