"""Command line: install, add, remove, list, doctor, report, update, refresh, uninstall, and the rest."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
from pathlib import Path

from . import __version__
from .handlers import doctor
from .handlers.errors import CoworkerError, run_safely
from .install import dependencies, hermes_update, migrate, steps, uninstall, update, wizard
from .install.context import Context, is_install
from .interface import questions
from .llm import catalog, huggingface, llmfit, providers
from .utils import hardware
from .utils.system import PROJECT_ROOT, Runner, human, say, setting, step, warn

ROOT_NOTE = Path.home() / ".config" / "local-coworker" / "root"
UPDATE_UNDONE = 3          # what `refresh` answers when its change failed and everything was put back
# Words this program had before 1.5.
OLD_WORDS = {"probe": "hardware", "deps": "dependencies", "repin": "restore-hermes"}
OLD_COMPONENTS = {"overlay": "agent-files"}


def default_root() -> Path:
    given = os.environ.get("HERMES_HOME")
    # An official Hermes sets this too. Its folder is not ours to change.
    if given and is_install(Path(given).expanduser()):
        return Path(given).expanduser()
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
                raise CoworkerError("a TOML answers file needs Python 3.11 or newer; use a .json file instead") from error
            answers = tomllib.loads(text)
        else:
            answers = json.loads(text)
    except OSError as error:
        raise CoworkerError(f"cannot read the answers file {file}: {error.strerror or error}") from error
    except ValueError as error:
        raise CoworkerError(f"the answers file {file} is not valid {'TOML' if path.endswith('.toml') else 'JSON'}: {error}") from error
    if not isinstance(answers, dict):
        raise CoworkerError(f"the answers file {file} must hold one table of answers")
    if any(str(key).startswith("key_") for key in answers) and file.stat().st_mode & 0o077:
        warn(f"{file} holds API keys and other users on this machine can read it. Run: chmod 600 {file}")
    return answers


def links_from_answers(answers: dict | None) -> list[str]:
    """Models by link are not a question of their own, so an answers file names them in model_links."""
    links = (answers or {}).get("model_links") or []
    if not isinstance(links, list) or not all(isinstance(item, str) for item in links):
        raise CoworkerError('model_links in the answers file must be a list of links, for example ["user/repo:Q4_K_M"]')
    return links


def make_context(args, *, root: Path | None = None, answers: dict | None = None) -> Context:
    root = (root or (Path(args.root).expanduser() if getattr(args, "root", None) else default_root())).resolve()
    dry = bool(getattr(args, "dry_run", False))
    runner = Runner(dry_run=dry, log=None if dry else root / "logs" / "install.log")
    mode = getattr(args, "ui", "auto")
    if getattr(args, "yes", False):
        mode, answers = "none", answers or {}
    interface = questions.Lazy(mode, answers)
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
    steps.check_root(root)
    ctx = Context(root=root, runner=runner, ui=interface, hw=hardware.scan(root), options=options)
    if not dry and is_install(root) and args.command != "refresh":        # a refresh makes its backup first
        migrate.run(ctx)
        migrate.old_command(ctx)
    return ctx


# ------------------------------------------------------------------ install
def cmd_install(args) -> int:
    answers = load_answers(args.answers)
    hw = hardware.scan(Path(args.root).expanduser() if args.root else None)
    if args.assume_vram is not None or args.assume_ram is not None:
        # "What would this choose on a machine I do not have?" Planning only, so only with --dry-run.
        if not args.dry_run:
            raise CoworkerError("--assume-vram and --assume-ram describe hardware you do not have, so they only "
                           "work with --dry-run")
        hw = hardware.assume(hw, args.assume_vram, args.assume_ram)
    if hw["os"] != "Linux" or hw["arch"] != "x86_64":
        raise CoworkerError(f"Local Coworker installs on Linux x86_64 today; this is {hw['os']} {hw['arch']}. "
                       "Other platforms need testers: see CONTRIBUTING.md.")
    mode = "none" if args.yes else args.ui
    interface = questions.Remembering(questions.pick(mode, answers if answers is not None else ({} if args.yes else None)))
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
            steps.check_root(root)
            for key in ("voice_clip", "voice_words", "default_model", "cloud_default", "browser_hidden"):
                if answers and key in answers:
                    options[key] = answers[key]
            # A wrong default model is caught now, not after an hour of downloads.
            chosen = list(options.get("models") or [])
            wanted = options.get("default_model")
            if wanted and wanted not in chosen and not options.get("model_links"):
                raise CoworkerError(f"default_model '{wanted}' is not one of the chosen models: " + (", ".join(chosen) or "none"))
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
                raise questions.Cancelled("cancelled")
    except questions.Cancelled:
        interface.close()
        say("Cancelled. Nothing was changed.")
        return 130
    finally:
        interface.close()   # give the terminal back before any step prints
    say("\n" + plan)
    # Everything the chosen install needs from this machine, checked before anything is changed,
    # so a missing program is one message now and not a failure half way through.
    lacking = dependencies.missing(dependencies.wanted(options))
    if lacking:
        text = "this machine lacks what the chosen install needs:\n" + dependencies.advice(lacking)
        if args.dry_run:
            say("\nNote: " + text + "\n  A real install would stop here.")
        else:
            raise CoworkerError(text + "\nNothing was changed. Install those and run the same command again.")
    runner = Runner(dry_run=args.dry_run, log=None if args.dry_run else root / "logs" / "install.log")
    ctx = Context(root=root, runner=runner, ui=interface, hw=hw, options=options)
    if not args.dry_run and is_install(root):
        migrate.run(ctx)
        migrate.old_command(ctx)
    order = [name for name in steps.STEPS if _wanted(name, options)]
    if not args.dry_run:
        # Remembered from the start, so `local-coworker doctor` finds this folder even if the install stops half way.
        ROOT_NOTE.parent.mkdir(parents=True, exist_ok=True)
        ROOT_NOTE.write_text(str(root) + "\n", encoding="utf-8")
        runner.note(f"install started: {', '.join(order)}")
    if args.dry_run:
        say("\nDry run: these steps would run, in this order: " + ", ".join(order))
    for index, name in enumerate(order, 1):
        say(f"\n[{index}/{len(order)}] {name}")
        try:
            steps.STEPS[name](ctx)
        except CoworkerError as error:
            runner.note(f"step {name} failed: {error}")
            raise CoworkerError(f"{error}\n\nThe install stopped at step '{name}' ({index} of {len(order)}). Fix the "
                           "problem and run the same install command again: finished work is detected and "
                           f"skipped. The log is {root / 'logs' / 'install.log'}") from error
    if args.dry_run:
        say("\nDry run finished. Nothing was changed.")
        return 0
    # What this install was made with: the versions that were actually on the machine.
    state = ctx.state()
    state["environment"] = hardware.environment(hw, __version__)
    if not options.get("desktop") and not options.get("desktop_block") and "desktop" not in state.get("components", {}):
        state["left_out"] = sorted({*state.get("left_out", []), "desktop"})      # by the user, not for want of a model that sees
    ctx.save_state(state)
    if options.get("test_models") and (ctx.state().get("models") or {}):
        from .llm import model_test
        step("Testing the models")
        try:
            model_test.run(ctx, fix=True)
        except CoworkerError as error:
            say(f"  not tested: {error}\n  Later: local-coworker doctor --models")
    step("Checking the install")
    code = doctor.report(doctor.run(ctx, live=False))
    say(f"\nStart the agent with:  local-coworker        (or {PROJECT_ROOT / 'bin' / 'local-coworker'})\n"
        "Switch models in chat with /model. Add or remove parts with `local-coworker add` and `local-coworker remove`.\n"
        "`local-coworker doctor --live` loads the default model and asks it to answer.")
    return code


def _wanted(name: str, options: dict) -> bool:
    if name in ("hermes", "agent-files", "skill-creator", "roles", "swarm", "service"):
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
    what, extra = OLD_COMPONENTS.get(args.component, args.component), args.args
    if what == "model":
        if not extra:
            rows = wizard.catalogue_rows(ctx.hw, bool(steps.engine_facts(ctx)))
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
        steps.set_up_models(ctx)
        steps.set_up_roles(ctx)
        steps.set_up_swarm(ctx)
    elif what == "key":
        keys = {}
        wanted = extra or ctx.ui.checklist("providers", "Which keys do you want to add?", [
            (item["id"], f"{item['name']:<44} {item['where']}", False) for item in providers.PROVIDERS])
        for pid in wanted:
            item = providers.provider(pid)
            key = setting(f"KEY_{pid.upper()}") or ctx.ui.secret(f"key_{pid}", f"{item['name']} key",
                                                                             detail=f"Create one at {item['where']}")
            if key:
                keys[pid] = key
        ctx.options["keys"] = keys
        ctx.ui.close()
        steps.set_up_keys(ctx)
    elif what in steps.STEPS:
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
        steps.STEPS[what](ctx)
        if what == "addons" and (ctx.state().get("models") or {}):
            steps.set_up_roles(ctx)      # the add-ons bring the named routes for workers
        if what == "engine" and ctx.options.get("cuda_arch") and (ctx.hw.get("gpu") or {}).get("vendor") != "nvidia":
            return 0    # built for a GPU that is not here: there is no install to check
        if what == "engine" and (ctx.state().get("models") or {}):
            steps.set_up_profiles(ctx)   # how a model is started depends on the engine's version
            steps.set_up_swarm(ctx)      # and so does what a worker costs
        if what in ("engine", "browser", "desktop", "plugins"):
            say("  restart the agent's background process to load it: local-coworker gateway restart --detach")
    else:
        raise CoworkerError(f"cannot add '{what}'. Choose from: model, key, " + ", ".join(sorted(steps.STEPS)))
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
                raise CoworkerError(f"'{model_id}' was not installed by Local Coworker. `local-coworker list` shows what was.")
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
        steps.set_up_profiles(ctx)
        # The default, the worker routes and the reasoning levels may all have named the removed model.
        ctx.merge_config({"remove": [["agent", "reasoning_overrides", model_id] for model_id in extra]})
        if state.get("models"):
            ctx.options.pop("default_model", None)
            steps.set_up_roles(ctx)
            steps.set_up_swarm(ctx)
        else:
            ctx.merge_config({"set": {"model": {"default": ""}}, "remove": [
                "delegation.backends.model_map", "delegation.backend", "delegation.provider", "delegation.model"]})
            steps.set_up_swarm(ctx)       # takes the table away
            say("  no local model is left. Add one with `local-coworker add model`, or pick a cloud model with `local-coworker model`.")
        return 0
    servers = {"browser": "playwright", "desktop": "deskdive"}
    if what in servers:
        patch = {"remove": [f"mcp_servers.{servers[what]}"]}
        if what == "browser":
            patch["drop"] = {"agent.disabled_toolsets": ["browser"]}      # Hermes's own browser tool again
        else:
            patch["drop"] = {"plugins.enabled": ["desktop-control"],
                             "agent.disabled_toolsets": ["computer_use"]}      # with DeskDive gone, Hermes's own tool again
        ctx.merge_config(patch)
        # Its skill would send the model to tools that are gone.
        skill = ctx.root / "skills" / {"browser": "web/playwright", "desktop": "productivity/deskdive"}[what]
        if skill.is_dir() and not skill.is_symlink() and not ctx.runner.dry_run:
            shutil.rmtree(skill)
            steps.write_skill_map(ctx)
    elif what == "raven":
        steps.set_default_chat(ctx, "hermes")
        venv = ctx.root / "tools" / "raven" / "venv"
        if venv.is_dir() and not ctx.runner.dry_run:
            shutil.rmtree(venv)
        state.get("components", {}).pop("raven", None)
        ctx.save_state(state)
        say(f"  Raven removed. Its chats and settings are still in {ctx.root / 'raven'}.")
        return 0
    elif what == "voice":
        ctx.merge_config({"remove": ["tts.providers.qwen3-tts"], "set": {"tts": {"provider": "edge"}}})
    elif what == "skills":
        steps.remove_skills(ctx)
    elif what == "plugins":
        gone = steps.remove_plugins(ctx, list(extra) or None)
        left = [name for name in (state.get("components", {}).get("plugins") or {}).get("installed") or []
                if name not in gone]
        if left:
            state["components"]["plugins"] = {"installed": left}
            ctx.save_state(state)
            say(f"  removed: {', '.join(gone) or 'nothing'}. Restart: local-coworker gateway restart --detach")
            return 0
        say(f"  removed: {', '.join(gone) or 'nothing'}. Restart: local-coworker gateway restart --detach")
    else:
        raise CoworkerError("can remove: model ID, browser, desktop, raven, voice, skills, plugins [name ...]")
    state.get("components", {}).pop(what, None)
    if what == "desktop":
        # Part of every install, so the health check and updates have to know that it was taken out on purpose.
        state["left_out"] = sorted({*state.get("left_out", []), what})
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
    if args.test_models is not None:
        from .llm import model_test
        say(f"Testing the models of {ctx.root}, one to five minutes each")
        return model_test.run(ctx, args.test_models, full=args.full, fix=args.fix)
    say(f"Checking {ctx.root}\n")
    return doctor.report(doctor.run(ctx, live=args.live))


def cmd_hardware(args) -> int:
    hw = hardware.scan(Path(args.root).expanduser() if args.root else None)
    if args.json:
        say(json.dumps(hw, indent=2))
    else:
        say("\n".join(hardware.summary(hw)))
        tools = ", ".join(f"{name} {version}" for name, version in hw["tools"].items() if version)
        say(f"Tools    {tools}")
        say("Browsers " + (", ".join(hw["browsers"]) or "none from a system package"))
    return 0


def cmd_models(args) -> int:
    hw = hardware.scan()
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
            say(f"      add with: local-coworker add model {item['link']}")
    elif args.action == "llmfit":
        use_case = args.args[0] if args.args else ""
        if use_case and use_case not in llmfit.USE_CASES:
            raise CoworkerError("use case is one of: " + ", ".join(llmfit.USE_CASES))
        for row in llmfit.recommend(use_case=use_case):
            say("  " + llmfit.label(row))
            say(f"      add with: local-coworker add model {row['repo']}")
        say("\nScored by llmfit for stock llama.cpp; it does not know the Tandem engine.")
    elif args.action == "inspect":
        if not args.args:
            raise CoworkerError("usage: local-coworker models inspect LINK")
        ctx = make_context(args)
        for model in steps.model_from_link(ctx, args.args[0]):
            verdict = model["verdict"]
            say(f"  {model['id']}\n      {human(sum(item['bytes'] for item in model['files']))} in "
                f"{len(model['files'])} file(s), {model['kind']}, native context {model['native_context'] or 'unknown'}, "
                f"projector: {'yes' if model['projector'] else 'no'}\n      {verdict.speed}: {verdict.text} ({verdict.reason})")
    elif args.action == "verify":
        bad = 0
        for model in catalog.models():
            tree = {item["path"]: item["bytes"] for item in huggingface.repo_tree(model["repo"], model.get("revision", "main"), token)}
            wanted = list(model["files"]) + ([model["projector"]] if model.get("projector") else [])
            wrong = [f"{item['path']} (catalogue {item['bytes']}, hub {tree.get(item['path'], 'missing')})"
                     for item in wanted if tree.get(item["path"]) != item["bytes"]]
            bad += bool(wrong)
            say(f"  {'ok  ' if not wrong else 'DIFF'}  {model['id']}" + ("".join(f"\n        {line}" for line in wrong)))
        return 1 if bad else 0
    return 0


def cmd_worker(args) -> int:
    """Show or set the model that runs the workers of a swarm."""
    ctx = make_context(args)
    state = ctx.state()
    models = state.get("models") or {}
    if not args.model:
        roles = state.get("roles") or {}
        say(f"Main model:   {roles.get('default') or 'none'}\nWorker model: {roles.get('worker') or 'none'}")
        say("\nSet with: local-coworker worker MODEL     or    local-coworker worker main   (workers share the main model)")
        return 0
    if args.model != "main" and args.model not in models:
        raise CoworkerError(f"'{args.model}' is not installed. Installed: " + (", ".join(models) or "none"))
    ctx.options["worker_model"] = args.model
    steps.set_up_roles(ctx)
    steps.set_up_profiles(ctx)        # the worker gets more than one conversation at once
    steps.set_up_swarm(ctx)           # and its own table of how much each worker gets
    say("  Restart to apply: local-coworker gateway restart --detach")
    return 0


def cmd_swarm(args) -> int:
    """Show how much context the workers of a swarm get here, or change a row, or measure it again."""
    ctx = make_context(args)
    state = ctx.state()
    if args.context is not None and args.workers is None:
        raise CoworkerError("--context goes with --workers: local-coworker swarm --workers 4 --context 100000")
    if args.workers is not None and args.context is None:
        raise CoworkerError(f"--workers goes with --context: local-coworker swarm --workers {args.workers} --context 100000   (or auto)")
    if args.reset or args.context is not None:
        rows = {} if args.reset else dict(state.get("swarm_rows") or {})
        if args.context is not None:
            share = steps.share_from(ctx, args.workers, args.context)
            rows.pop(str(args.workers), None)
            if share:
                rows[str(args.workers)] = share
        state["swarm_rows"] = rows
        ctx.save_state(state)
    elif not args.measure and steps.read_table(ctx):
        steps.show_table(steps.read_table(ctx))
        return 0
    ctx.options["measure_again"] = args.measure
    if steps.set_up_swarm(ctx):
        say("  The next swarm uses it. Nothing has to be restarted.")
        if args.measure and (why := steps.cannot_measure(ctx)):
            say(f"  Not measured: {why}. When a row does not fit, the swarm takes the next smaller one by itself.")
    return 0


def cmd_default_chat(args) -> int:
    """Show or set which chat opens by itself: Hermes's own, or Raven with Hermes under it."""
    ctx = make_context(args)
    if not args.chat:
        now = "raven" if (ctx.root / "bin" / ".default-chat").exists() else "hermes"
        say(f"`local-coworker` opens: {now}\n\nSet with: local-coworker default-chat hermes|raven\n"
            "Either way, `local-coworker --tui` opens Hermes and `local-coworker raven` opens Raven.")
        return 0
    if args.chat == "raven" and "raven" not in ctx.state().get("components", {}):
        raise CoworkerError("Raven is not installed. Add it first: local-coworker add raven")
    steps.set_default_chat(ctx, args.chat)
    say(f"  `local-coworker` now opens {args.chat.capitalize()}")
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
        say("\nSet with: local-coworker default MODEL [--effort low|medium|high]")
        return 0
    if models and args.model not in models:
        raise CoworkerError(f"'{args.model}' is not installed. Installed: " + (", ".join(models) or "none"))
    patch = {"set": {"model": {"default": args.model, "provider": "llamacpp"}}}
    if args.effort:
        patch["set"]["agent"] = {"reasoning_overrides": {args.model: args.effort}}
    changed = ctx.merge_config(patch)
    state = ctx.state()
    state["roles"] = dict(state.get("roles") or {}, default=args.model)
    ctx.save_state(state)
    if args.model in models:
        steps.set_up_swarm(ctx)       # a worker that is now the main model as well shares its window, and the other way round
    say(f"Default model: {args.model}" + (f", reasoning {args.effort}" if args.effort else "")
        + ("" if changed or ctx.runner.dry_run else "  (already set)"))
    say("New chats use it. In a chat, /model switches models and /effort <level> changes the thinking level.")
    return 0


def cmd_adopt(args) -> int:
    """Record an install that was set up by hand, so `local-coworker add`, `remove` and `doctor` can manage it."""
    ctx = make_context(args)
    if not ctx.hermes_bin.exists():
        raise CoworkerError(f"no Hermes install at {ctx.root}")
    config = doctor.read_config(ctx)
    state = ctx.state()
    components = state.setdefault("components", {})
    pin = ctx.pins["hermes-agent"]
    components["hermes"] = {"commit": steps.current_commit(ctx.checkout), "version": pin["version"]}
    binary = (config.get("local_runtime") or {}).get("engine_binary") or ""
    if binary and Path(binary).is_file():
        tag, commit = steps.engine_version(Path(binary))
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
        components["agent-files"] = {"installed": True}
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
            raise CoworkerError("--context takes a number of tokens, such as 272000 or 131072, or the word auto")
        window = None if args.context == "auto" else int(args.context)
        if args.model:
            ctx.options["context_window_for"] = (args.model, window)
        else:
            ctx.options["context_window"] = window
    elif args.model and not args.tools:
        raise CoworkerError("--model goes with --context or --tools: local-coworker profiles --model ID --context 131072")
    if args.tools:
        state = ctx.state()
        record = (state.get("models") or {}).get(args.model or "")
        if record is None:
            raise CoworkerError("--tools needs the model it is for: local-coworker profiles --model ID --tools on\n"
                                "  Installed: " + (", ".join(state.get("models") or {}) or "none"))
        if args.tools == "auto":
            record.pop("tools", None)
        else:
            record["tools"] = args.tools
        ctx.save_state(state)
        from .llm import model_test
        off = model_test.tools_off({args.model: record})
        say(f"  tools for {args.model}: " + (f"off ({off[args.model]})" if off else "on"))
    steps.set_up_profiles(ctx)
    if ctx.state().get("models"):
        steps.set_up_swarm(ctx)       # one or two workers get the worker model's usual window
    say(f"  wrote {ctx.runtime_dir / 'launch-profiles.json'}. Restart to apply: local-coworker gateway restart --detach")
    return 0


def cmd_restore_hermes(args) -> int:
    """Put Hermes back on the pinned version with its patches, whatever happened to its files."""
    ctx = make_context(args)
    hermes_update.updated(ctx, lambda: hermes_update.put_in_place(ctx, always=True))
    say("  done. Restart: local-coworker gateway restart --detach")
    return 0


def cmd_rollback(args) -> int:
    """Undo the last update: Hermes, settings, skills and plugins go back to the backup made before it."""
    ctx = make_context(args)
    found = hermes_update.backups(ctx)
    if args.list:
        for folder in found:
            note = json.loads((folder / "backup.json").read_text(encoding="utf-8"))
            say(f"  {folder.name}   made {note['made']}, Hermes {note['commit'][:10]}")
        say(f"{len(found)} backup(s) in {ctx.root / 'backups'}")
        return 0
    if os.environ.get("HERMES_TURN_LINEAGE"):       # set for every command that the agent starts
        raise CoworkerError("a rollback also brings back skills that you deleted, so only you can start it, not the agent.\n"
                            "In your own terminal: local-coworker rollback")
    chosen = None
    if args.backup:
        chosen = next((folder for folder in found if folder.name == args.backup), None)
        if chosen is None:
            raise CoworkerError(f"there is no backup named {args.backup}. See them with: local-coworker rollback --list")
    folder = hermes_update.roll_back(ctx, chosen)
    home, version = update.managed_home(), hermes_update.program_version(folder)
    version = version or earlier_version(home)
    if home and version and version != __version__ and (home / "versions" / version).is_dir() and not args.dry_run:
        update.switch(home, version)
        say(f"  Local Coworker is {version} again")
    return 0


# ------------------------------------------------------------------ update / refresh / uninstall / report
def cmd_update(args) -> int:
    """Replace Local Coworker with the newest release, then bring the install in line with it."""
    home = update.managed_home()
    latest = update.latest_version()
    if not update.newer(latest):
        say(f"Local Coworker {__version__} is the newest release.")
        return 0
    if args.check:
        say(f"Local Coworker {latest} is available (this is {__version__}). Run: local-coworker update")
        return 0
    if home is None:
        say(f"Local Coworker {latest} is available (this is {__version__}).\n"
            f"Local Coworker is a source checkout at {PROJECT_ROOT}, so it is not replaced for you: "
            "update it with `git pull`, then run `local-coworker refresh`.")
        return 0
    step(f"Updating Local Coworker from {__version__} to {latest}")
    if args.dry_run:
        say(f"  would download, check and unpack local-coworker-{latest}.tar.gz into {home / 'versions' / latest}")
        return 0
    update.install_release(home, latest)
    say(f"  Local Coworker is now {latest}")
    root = (Path(args.root).expanduser() if args.root else default_root()).resolve()
    if not is_install(root):
        say(f"  no install was found at {root}, so there is nothing else to update.")
        return 0
    # The new version applies its own pins: this process is still the old one.
    code = to_the_end([str(home / "current" / "bin" / "local-coworker"), "refresh", "--root", str(root), "--ui", "none"])
    if code == UPDATE_UNDONE and (home / "versions" / __version__).is_dir():
        update.switch(home, __version__)
        raise CoworkerError(f"the update to {latest} was undone. Local Coworker is {__version__} as before.")
    if code < 0:
        raise CoworkerError(f"the update to {latest} was stopped from outside (signal {-code}) and may be half done.\n"
                            "Finish it:  local-coworker refresh\nOr go back: local-coworker rollback")
    return code


def to_the_end(command: list[str]) -> int:
    """Run ``command`` and wait, whatever is pressed. Ctrl-C reaches it as well, and it then puts everything back,
    which takes longer than the moment `subprocess.call` would give it."""
    # The same for a terminal window that is closed. A program that is started gets the usual handling again.
    before = {number: signal.signal(number, lambda *_: None) for number in (signal.SIGINT, signal.SIGHUP)}
    try:
        child = subprocess.Popen(command)
        before[signal.SIGTERM] = signal.signal(signal.SIGTERM, lambda *_: child.terminate())
        return child.wait()
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)


def earlier_version(home) -> str | None:
    """The newest Local Coworker before this one that is still here. 1.0.x did not write down which version made an install."""
    older = [folder.name for folder in (home / "versions").iterdir()
             if re.fullmatch(r"\d+\.\d+\.\d+", folder.name) and update.newer(__version__, folder.name)] if home else []
    return max(older, key=update.parse_version, default=None)


def undone(ctx, before: str | None) -> int:
    """The answer of a refresh that put everything back. An install that belongs to an earlier Local Coworker gets that
    one again: the `update` of 1.0.x started this process and does not know that it has to."""
    home = update.managed_home()
    before = before or earlier_version(home)
    if home and before and before != __version__ and (home / "versions" / before).is_dir():
        update.switch(home, before)
        print(f"Local Coworker is {before} again.", file=sys.stderr)
    return UPDATE_UNDONE


def cmd_refresh(args) -> int:
    """Bring an install in line with Local Coworker's pins: Hermes and its patches, Local Coworker's own files, and
    the small components. A backup comes first, and a check after it decides whether the change stays.
    Anything that would need a long build or a large download is named, not done."""
    ctx = make_context(args)
    if not ctx.hermes_bin.exists() and not ctx.runner.dry_run:
        raise CoworkerError(f"Hermes is not installed at {ctx.checkout}. Run the installer first.")
    advice: list[str] = []
    ctx.options["refresh"] = True          # what the user switched off or chose since stays
    before = (ctx.state().get("components", {}).get("hermes") or {}).get("by")
    try:
        hermes_update.updated(ctx, lambda: (None if ctx.runner.dry_run else migrate.run(ctx), bring_in_line(ctx, advice)))
    except CoworkerError as error:
        ctx.runner.note(str(error))
        print(f"error: {error}", file=sys.stderr)
        return undone(ctx, before)
    except KeyboardInterrupt:
        print("Stopped by you. Everything is as it was before.", file=sys.stderr)
        return undone(ctx, before)
    if not ctx.runner.dry_run:
        migrate.old_command(ctx)
    bring_deskdive_in_line(ctx, advice)
    if advice:
        say("\nNot done for you, because each takes a build or a large download:\n  " + "\n  ".join(advice))
    if ctx.runner.dry_run:
        return 0
    step("Checking")
    say("  restart the agent's background process to load the changes: local-coworker gateway restart --detach")
    return doctor.report(doctor.run(ctx))


def bring_deskdive_in_line(ctx, advice: list[str]) -> None:
    """Build DeskDive again when its version or one of its patches changed. The program in use is replaced only
    by a finished build, so a failure leaves the one that worked."""
    state = ctx.state()
    desktop = (state.get("components") or {}).get("desktop")
    if desktop is None:
        if "desktop" not in state.get("left_out", []) and ctx.hw["display"] != "none" and doctor.sighted(state):
            advice.append("control of this screen is part of Local Coworker now: local-coworker add desktop   (a few minutes)")
    elif desktop.get("build") != steps.deskdive_build(ctx) and not ("build" in desktop and desktop["build"] is None):
        try:
            steps.set_up_desktop(ctx)
        except CoworkerError as error:
            advice.append(f"DeskDive was not rebuilt, and the one from before stays in use: {str(error).splitlines()[0]}\n"
                          "    Try again with: local-coworker add desktop")


def bring_in_line(ctx, advice: list[str]) -> None:
    """Everything a refresh puts in place, in order. What it leaves to the user goes into ``advice``."""
    state = ctx.state()
    components = state.get("components", {})
    hermes_update.put_in_place(ctx)
    steps.set_up_agent_files(ctx)
    if state.get("models"):
        steps.set_up_profiles(ctx)
        steps.set_up_swarm(ctx)
    if "browser" in components:
        ctx.options["browser_path"] = ctx.options.get("browser_path") or steps.browser_in_use(ctx)
    if "desktop" in components:
        steps.connect_desktop(ctx)
    for name in ("addons", "skills", "plugins", "traces", "browser"):
        if name in components:
            if name == "plugins":
                # A plugin that is no longer offered stays as it is; there is nothing here to refresh it from.
                ctx.options["plugin_packs"] = [plugin for plugin in (components["plugins"] or {}).get("installed") or []
                                               if plugin in ctx.pins["plugin-packs"]]
            if name == "skills":
                # Only the packs this install took, not every pack the new version knows.
                have = set((components["skills"] or {}).get("installed") or []) - {steps.CREATOR}    # that one always comes along
                ctx.options["skill_packs"] = [pack for pack, spec in ctx.pins["skill-packs"].items()
                                              if have & {skill["name"] for skill in spec["skills"]}]
                if not ctx.options["skill_packs"]:
                    continue
            steps.STEPS[name](ctx)
    steps.set_up_creator(ctx)
    if "raven" in components:
        ctx.runner.copy(ctx.project / "agent" / "scripts" / "raven-local", ctx.root / "bin" / "raven-local", mode=0o755)
        if not steps.raven_installed(ctx):
            advice.append("the Raven pin changed: local-coworker add raven   (about 1.1 GB)")
    engine = components.get("engine") or {}
    if engine.get("kind") == "tandem" and engine.get("commit") and \
            not ctx.pins["tandem.cpp"]["commit"].startswith(str(engine["commit"])):
        advice.append("the Tandem engine pin changed: local-coworker add engine --rebuild   (about 10 minutes)")


def cmd_uninstall(args) -> int:
    root = (Path(args.root).expanduser() if args.root else default_root())
    uninstall.check(root)
    root = root.resolve()
    home = update.managed_home()
    remove_program = bool(args.program and home)
    found = uninstall.plan(root, PROJECT_ROOT, Path.home() / ".local" / "bin", home, purge=args.purge,
                           remove_program=remove_program)
    say(uninstall.describe(found, home, remove_program) + "\n")
    runner = Runner(dry_run=args.dry_run)
    if not args.yes and not args.dry_run:
        interface = questions.pick("plain" if args.ui in ("auto", "tui", "dialog") else args.ui)
        if not interface.interactive:
            raise CoworkerError("no terminal to ask on. Add --yes to go ahead, or --dry-run to see what would happen.")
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
    if remove_program:
        say(f"  removing Local Coworker at {home}")
        if not args.dry_run:
            shutil.rmtree(home, ignore_errors=True)
    say("\nDone." if not args.dry_run else "\nDry run: nothing was removed.")
    if not args.purge:
        say(f"Your notes, keys, settings and chat history are still in {root}. Install into the same folder to "
            "use them again, or run `local-coworker uninstall --purge` to delete them.")
    say("Left as they are: the download caches of uv and npm (~/.cache/uv, ~/.npm), and the line that puts "
        "~/.local/bin on your PATH.")
    return 0


def cmd_dependencies(args) -> int:
    """Show what Local Coworker needs from the machine, and what of it is missing here."""
    data = dependencies.manifest()
    if args.markdown:
        say(dependencies.markdown())
        return 0
    if args.apt is not None or args.dnf is not None:
        names = args.apt if args.apt is not None else args.dnf
        unknown = [name for name in names if name not in data]
        if unknown:
            raise CoworkerError(f"unknown component: {', '.join(unknown)}. There are: {', '.join(data)}")
        say(" ".join(dependencies.packages(names or ["core"], "apt" if args.apt is not None else "dnf")))
        return 0
    lacking = 0
    for name, part in data.items():
        say(f"\n{part['what']} ({name})")
        for need in part["needs"]:
            ok, _ = dependencies.present(need)
            if need.get("provided_by"):
                status = "comes with Hermes"
            elif ok:
                status = "ok"
            elif need.get("optional"):
                status = "optional, not found"
            else:
                status, lacking = "MISSING", lacking + (1 if name == "core" else 0)
            say(f"  {status:<19} {dependencies.label(need):<22} {need['why']}")
    say("\n`local-coworker dependencies --apt core engine` prints the Ubuntu packages for those components.")
    return 1 if lacking else 0


def cmd_report(args) -> int:
    from .handlers import report
    ctx = make_context(args)
    say(report.build(ctx))
    say("\nRead it before you post it. Names, the home folder and key-shaped text were replaced, "
        "but only you know what else is private.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="local-coworker", formatter_class=argparse.RawDescriptionHelpFormatter,
        description="A coding and desktop agent on your own models. Without a command it opens the chat.",
        epilog="Everything else goes to Hermes, the agent underneath: `local-coworker gateway restart`,\n"
               "`local-coworker -z \"one question\"`. For a Hermes command that has the same name as one\n"
               "above, put hermes in front: `local-coworker hermes doctor`.")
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
                             ("remove", cmd_remove, "remove a model, browser, desktop, raven or voice")):
        p = sub.add_parser(name, help=text)
        common(p)
        p.add_argument("component")
        p.add_argument("args", nargs="*")
        p.set_defaults(func=func)
    p = sub.add_parser("list", help="show what Local Coworker installed")
    common(p)
    p.set_defaults(func=cmd_list)
    p = sub.add_parser("doctor", help="check the install and say how to fix what is wrong")
    common(p)
    p.add_argument("--live", action="store_true", help="also load the default model and ask it to answer")
    p.add_argument("--models", nargs="*", metavar="MODEL", dest="test_models",
                   help="start every model (or the ones named) at its context window and test it, one to five minutes each")
    p.add_argument("--full", action="store_true", help="with --models: also fill every window at once, which takes long")
    p.add_argument("--fix", action="store_true", help="with --models: lower a window that does not fit to one that does")
    p.set_defaults(func=cmd_doctor)
    p = sub.add_parser("hardware", help="show what Local Coworker sees on this machine")
    p.add_argument("--root", help="measure free disk space where this folder is (default: your home folder)")
    p.add_argument("--json", action="store_true", help="print the scan as JSON")
    p.set_defaults(func=cmd_hardware)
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
    p = sub.add_parser("worker", help="show or set the model that runs the workers of a swarm")
    common(p)
    p.add_argument("model", nargs="?", help="an installed model, or `main` to share the main model")
    p.set_defaults(func=cmd_worker)
    p = sub.add_parser("swarm", help="show or change how much context each worker of a swarm gets on this machine")
    common(p)
    p.add_argument("--workers", type=int, metavar="N", help="with --context: the row to change")
    p.add_argument("--context", metavar="TOKENS", help="tokens for each worker of that row, such as 100000; auto works it out again")
    p.add_argument("--reset", action="store_true", help="forget every row you changed")
    p.add_argument("--measure", action="store_true", help="load the worker model a few times and measure it again")
    p.set_defaults(func=cmd_swarm)
    p = sub.add_parser("default-chat", help="show or set which chat opens by itself: hermes or raven")
    common(p)
    p.add_argument("chat", nargs="?", choices=["hermes", "raven"])
    p.set_defaults(func=cmd_default_chat)
    p = sub.add_parser("adopt", help="record an existing hand-built install so Local Coworker can manage it")
    common(p)
    p.set_defaults(func=cmd_adopt)
    p = sub.add_parser("profiles", help="rewrite the launch profiles for the installed models")
    common(p)
    p.add_argument("--context", metavar="TOKENS",
                   help="context window for every model, such as 272000 or 131072; auto picks the largest that fits")
    p.add_argument("--model", metavar="ID", help="with --context or --tools: the one model to change")
    p.add_argument("--tools", choices=("on", "off", "auto"),
                   help="with --model: whether that model gets tools, whatever its test said; auto goes back to the test")
    p.set_defaults(func=cmd_profiles)
    p = sub.add_parser("update", help="replace Local Coworker with the newest release and bring the install in line")
    common(p)
    p.add_argument("--check", action="store_true", help="only say whether a newer release exists")
    p.set_defaults(func=cmd_update)
    p = sub.add_parser("refresh", help="bring the install in line with this version (after an update or a git pull)")
    common(p)
    p.set_defaults(func=cmd_refresh)
    p = sub.add_parser("rollback", help="undo the last update: Hermes, settings, skills and plugins as they were before it")
    common(p)
    p.add_argument("--list", action="store_true", help="show the backups that updates made")
    p.add_argument("--backup", metavar="NAME", help="go back to this one instead of the newest")
    p.set_defaults(func=cmd_rollback)
    p = sub.add_parser("uninstall", help="remove the program files; your notes, keys and settings stay unless --purge")
    common(p)
    p.add_argument("--purge", action="store_true", help="delete the whole install folder, your notes and keys included")
    p.add_argument("--program", action="store_true",
                   help="also delete the local-coworker program itself, when get.sh installed it")
    p.set_defaults(func=cmd_uninstall)
    p = sub.add_parser("dependencies", help="what Local Coworker needs from the machine, and what of it is missing here")
    p.add_argument("--markdown", action="store_true", help="print the list as a page (docs/dependencies.md)")
    p.add_argument("--apt", nargs="*", metavar="COMPONENT", help="print Ubuntu/Debian package names for components")
    p.add_argument("--dnf", nargs="*", metavar="COMPONENT", help="print Fedora package names for components")
    p.set_defaults(func=cmd_dependencies)
    p = sub.add_parser("report", help="print a description of the install that is safe to paste into an issue")
    common(p)
    p.set_defaults(func=cmd_report)
    p = sub.add_parser("restore-hermes", help="return Hermes to the pinned commit and re-apply the patches")
    common(p)
    p.set_defaults(func=cmd_restore_hermes)
    return parser


def own_commands(parser: argparse.ArgumentParser) -> set[str]:
    return {name for action in parser._subparsers._group_actions for name in action.choices} | set(OLD_WORDS)


def start_agent(words: list[str]) -> int:
    """Hand over to the agent: the chat, or one of Hermes's own commands. Does not return when that works."""
    root = default_root()
    launcher = root / "bin" / "coworker"
    if not launcher.is_file():
        raise CoworkerError(f"nothing is installed at {root} yet. Install first: local-coworker install")
    sys.stdout.flush()
    os.execv(launcher, [str(launcher), *words])


def main(argv=None) -> int:
    words = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser()
    if words[:1] == ["hermes"] or not words or (
            words[0] not in own_commands(parser) and words[0] not in ("--version", "--help", "-h")):
        return run_safely(lambda: start_agent(words[1:] if words[:1] == ["hermes"] else words), Path())
    words = [OLD_WORDS.get(words[0], words[0])] + ["--program" if word == "--kit" else word for word in words[1:]]
    args = parser.parse_args(words)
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
    root = Path(getattr(args, "root", None) or default_root()).expanduser()
    return run_safely(lambda: args.func(args), root / "logs" / "install.log")
