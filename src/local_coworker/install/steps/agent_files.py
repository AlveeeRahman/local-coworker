"""Setup step: the files this project adds to Hermes, the launcher, and the commands in ~/.local/bin."""

from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

from ...handlers import doctor
from ...utils.system import say, sha256_file, step, warn
from .. import hermes_update, update
from ..context import Context
from .common import plugins_there, put_to_use, skill_bundles, skill_register, skills_of, to_switch_on, tool_was_used
from .models import mend_provider, mend_workers
from .skills import write_skill_map

# Earlier versions loaded these in full with every chat, where each costs its length again in every request. The model
# opens them when a job calls for one, and the skill map in SOUL.md says which.
NOT_AT_LAUNCH = {"engineering-loop", "project-brain", "obsidian", "agent-reach", "playwright", "deskdive", "desktop-control"}


LAUNCHERS = ["engineering-loop", "project-brain", "deskdive-local", "playwright-local", "session-display.sh",
             "read-document", "local_engine.py", "qwen3-tts-say.py"]


# The chat's names before 1.5. Kept up to date where they exist; not made for a new install.
OLD_COMMANDS = ("coworker", "hermes-coworker")
# Up to 1.0.3 the section in SOUL.md ended with this, and named a tool that is off once Playwright is installed.
OLD_BROWSER_LINE = ("Native browser automation is `browser_exec` with Hermes-managed Chromium; "
                    "use a repo's Playwright suite when it exists.")
NEW_BROWSER_LINE = "For web pages follow the `playwright` skill, and for the user's own screen the `deskdive` skill, when they are installed."
# The whole section as 1.0.0 to 1.0.3 wrote it (SHA-256, first 16 digits). Unedited, it is replaced by the new one.
OLD_MODE_SECTIONS = {"be3a42df935665f7"}
MODE_SECTION = re.compile(r"^## Local coworker mode\n.*?(?=\n+(?:## |<!-- )|\s*\Z)", re.MULTILINE | re.DOTALL)
# What a bare `/` lists first. Every other command is still found by typing its first letters.
SLASH_MENU = ["new", "resume", "compact", "context", "model", "effort", "brain", "read", "playwright", "deskdive",
              "agents", "goal", "plan", "rewind", "diff", "stop", "tools", "skills", "doctor", "help", "exit"]


# Built-in commands that are off: for a chat on one's own computer they do nothing, or do it worse than something
# else here. One setting, `slash_commands.disabled`; an empty list turns them all on again.
TURNED_OFF = ["update", "login", "billing", "fast", "platforms", "handoff", "topic", "start", "sethome", "mute",
              "approve", "deny", "restart", "footer", "pet", "wake", "moa", "kanban", "curator", "whoami"]
# Written once, so that somebody who changes one afterwards keeps their choice through every update.
CHOSEN_ONCE = {"slash_commands.disabled": TURNED_OFF,
               # Plugins are pinned like Hermes. Hermes would otherwise update them in the background, daily.
               "plugins.auto_update_check_hours": 0, "plugins.auto_apply": False}
# Written once as well, and only where nothing is set: a limit somebody chose before stays.
FILLED_ONCE = {"agent.max_turns": 90,                    # model calls for one request; Hermes sets no limit
               "agent.budget_warning_ratio": 0.75,       # the model hears at 68 that the end is near
               "skills.write_approval": True,            # the agent's changes to a skill wait under `/skills pending`
               "skills.saved_only": True}                # and only skills that were installed or saved are used


LAUNCHER = """#!/usr/bin/env bash
# Daily launcher. Finds the install from its own location, so the folder can move.
# Whatever HERMES_HOME says already: that may name another Hermes on this computer.
set -euo pipefail
HERMES_HOME="$(cd -- "$(dirname -- "$(readlink -f -- "$0")")/.." && pwd -P)"
export HERMES_HOME
export OBSIDIAN_VAULT_PATH="${OBSIDIAN_VAULT_PATH:-$HERMES_HOME/ObsidianVault}"
chat="$(cat "$HERMES_HOME/bin/.default-chat" 2>/dev/null || true)"      # set by `local-coworker default-chat`
if [[ "${1:-}" == raven || ( $# == 0 && "$chat" == raven ) ]]; then
  exec "$HERMES_HOME/bin/raven-local" "${@:2}"
fi
if (( $# == 0 )); then
  set -- --tui
fi
skills="$(cat "$HERMES_HOME/bin/.launch-skills" 2>/dev/null || true)"
exec "$HERMES_HOME/hermes-agent/.hermes/bin/hermes" ${skills:+--skills "$skills"} "$@"
"""


def write_launch_skills(ctx: Context) -> None:
    """The list of skills a chat starts with. It is the user's: empty in a new install, and Local Coworker takes out
    once what earlier versions had put in."""
    page = ctx.root / "bin" / ".launch-skills"
    state = ctx.state()
    chosen = state.setdefault("chosen_once", [])
    skills = []
    if page.is_file():
        gone = {"desktop-control"} if "launch_skills" in chosen else NOT_AT_LAUNCH
        names = page.read_text(encoding="utf-8").strip().split(",")
        skills = [name for name in dict.fromkeys(names) if re.fullmatch(r"[\w:.-]+", name) and name not in gone]
    ctx.runner.write(page, ",".join(skills) + "\n")
    if "launch_skills" not in chosen:
        chosen.append("launch_skills")
        ctx.save_state(state)


def copy_skill(ctx: Context, skill: str) -> None:
    """Put one of Local Coworker's own skills in place, but never over somebody's changes.

    The agent improves its skills while it works, and people edit them. What Local Coworker wrote last is
    remembered; a file that no longer matches it is kept, and Local Coworker's version is laid beside it.
    """
    source = ctx.project / "agent" / "skills" / skill
    page = ctx.root / "skills" / skill / "SKILL.md"
    new = sha256_file(source / "SKILL.md")
    state = ctx.state()
    written = state.setdefault("skill_files", {})
    now = sha256_file(page) if page.is_file() else None
    if now and now != new and written.get(skill) not in (None, now):
        ctx.runner.copy(source / "SKILL.md", page.with_name("SKILL.md.new"))
        say(f"  kept {page}: it was changed here. Local Coworker's version is beside it, as SKILL.md.new")
        return
    if now and now != new and skill not in written:
        # From before Local Coworker remembered: changed or just older, so nothing is lost either way.
        ctx.runner.copy(page, page.with_name("SKILL.md.before"))
    register = skill_register(ctx)
    clean = not page.parent.exists() or not register or register.known(ctx.root, page.parent)
    ctx.runner.copy(source, page.parent)
    # A file that somebody else added to the folder is not made part of the skill by an update.
    if register and (clean or register.form(page.parent) == register.form(source)):
        put_to_use(ctx, page.parent)
    written[skill] = new
    ctx.save_state(state)


def keep_skills_in_use(ctx: Context) -> None:
    """The register of the skills the agent may use. Hermes's own are known by their content, so its copying of them goes
    on as before. What an install has when the register is made is taken over, once; after that only the installer's own
    files and what the user saves come in."""
    register = skill_register(ctx)
    if register is None:
        return
    with hermes_update.as_released(ctx, "skills", "plugins") as released:
        register.ship(ctx.root, register.found_in(released))
    state = ctx.state()
    if "skill_register" in state.setdefault("chosen_once", []):
        return
    homes = [ctx.root, *(folder for folder in ctx.root.glob("profiles/*") if folder.is_dir())]
    settings = {home: doctor.read_config(ctx, home).get("skills") or {} for home in homes}

    def named(*keys: str) -> list[Path]:
        return [home / os.path.expandvars(os.path.expanduser(str(name))) for home in homes for key in keys
                if (value := settings[home].get(key)) for name in (value if isinstance(value, list) else [value])]
    # In a trusted project, skills are loaded from these two folders only: the rest of it is not searched.
    there = [*(skill for home in homes for skill in skills_of(home, register)), *(skill for folder in (
        *named("external_dirs", "create_dir"), *(folder / below for folder in named("trusted_project_dirs")
                                                 for below in (".hermes/skills", ".agents/skills")))
        for skill in register.found_in(folder))]
    register.save(ctx.root, [*there, *(page for home in homes for page in skill_bundles(home))])
    say(f"  {len(there)} skills are in use. A new one comes in through skill-creator, and you are asked Y or N.")
    state["chosen_once"].append("skill_register")
    ctx.save_state(state)


def current_mode_section(text: str, shipped: str) -> str | None:
    """SOUL.md with this release's section, or None when nothing has to change. A section the user edited stays;
    only the sentence that names a tool that is off is corrected in it."""
    found = MODE_SECTION.search(text)
    if found and hashlib.sha256(found.group().strip().encode()).hexdigest()[:16] in OLD_MODE_SECTIONS:
        return text[:found.start()] + MODE_SECTION.search(shipped).group().strip() + text[found.end():]
    return text.replace(OLD_BROWSER_LINE, NEW_BROWSER_LINE) if OLD_BROWSER_LINE in text else None


def set_up_agent_files(ctx: Context) -> None:
    step("Launchers, plugins, skills and checks")
    there = plugins_there(ctx)
    files = ctx.project / "agent"
    for name in LAUNCHERS:
        ctx.runner.copy(files / "scripts" / name, ctx.root / "bin" / name, mode=0o755)
    ctx.runner.write(ctx.root / "bin" / "coworker", LAUNCHER, mode=0o755)
    write_launch_skills(ctx)
    for name in ("__init__.py", "brain.py", "session_log.py", "plugin.yaml"):
        ctx.runner.copy(files / "plugins" / "project-brain" / name, ctx.root / "plugins" / "project-brain" / name)
    ctx.runner.copy(files / "plugins" / "local-coworker", ctx.root / "plugins" / "local-coworker")
    ctx.runner.link(update.stable_script(ctx.project), ctx.root / "bin" / "local-coworker")     # `/doctor` calls it
    keep_skills_in_use(ctx)
    for skill in ("software-development/engineering-loop", "software-development/project-brain",
                  "research/agent-reach"):
        copy_skill(ctx, skill)
    ctx.runner.copy(files / "checks", ctx.root / "checks")
    # The name and banner of the chat. Chosen once; a look the user picks afterwards stays.
    skin = ctx.root / "skins" / "local-coworker.yaml"
    named = skin.exists()
    ctx.runner.copy(files / "skins" / skin.name, skin)
    soul = ctx.root / "SOUL.md"
    if ctx.runner.dry_run or not soul.exists() or "Local coworker mode" not in soul.read_text(encoding="utf-8"):
        base = soul.read_text(encoding="utf-8") if soul.exists() else ""
        addition = (files / "prompts" / "SOUL.md").read_text(encoding="utf-8")
        marker = "## Local coworker mode"
        text = (base.rstrip() + "\n\n\n" + addition[addition.index(marker):]) if base else addition
        ctx.runner.write(soul, text, mode=0o600)
    else:
        text = current_mode_section(soul.read_text(encoding="utf-8"),
                                    (files / "prompts" / "SOUL.md").read_text(encoding="utf-8"))
        if text is not None:
            ctx.runner.write(soul, text, mode=0o600)
    ctx.runner.mkdir(ctx.root / "ObsidianVault" / "Projects")
    # An install sets these. A refresh only fills in what is missing: by then they are the user's.
    first = {"local_runtime": {"enabled": True}, "goals": {"max_turns": 8}, "terminal": {"lifetime_seconds": 300},
             "code_execution": {"timeout": 300, "max_tool_calls": 50}}
    refresh = bool(ctx.options.get("refresh"))
    patch = {"set": {**({} if refresh else first),
                     "plugins": {"entries": {
                         "project-brain": {"allow_tool_override": False, "allow_gateway_injection": True},
                         "local-coworker": {"allow_gateway_injection": True,
                                            "granted_capabilities": ["conversation.cards"]}}}},
             # Hermes asks "Help improve Hermes?" on a first run. A private local install answers
             # no for the user, unless they have already answered. `local-coworker setup telemetry` changes it.
             "default": {**(first if refresh else {}),
                         # Also when the file was made anew: without these two, Hermes updates plugins by itself.
                         "plugins": {"auto_update_check_hours": 0, "auto_apply": False},
                         "telemetry": {"shared_metrics": {"enabled": False, "send": False}},
                         # Each rule once, and no skill list for workers: see docs/concepts/prompt.md.
                         "agent": {"prompt_style": "short"},
                         # Hermes sets no limit on a worker's steps; a small model that is stuck never stops by itself.
                         # Two or more workers in a git project each get their own copy of it.
                         "delegation": {"max_summary_chars": 8000, "max_iterations": 60, "worktree_isolation": "swarm"},
                         "display": {"slash_menu": SLASH_MENU},
                         # A conversation that cannot be shortened any further is kept, not emptied.
                         "compression": {"on_exhausted": "keep"},
                         # `/read` hands a document over through a hook; the default of 10,000 characters cuts it.
                         "hooks": {"output_spill": {"max_chars": 65000}}},
             "append": {"plugins.enabled": to_switch_on(ctx, ("project-brain", "local-coworker"), there)}}
    if not named and ((doctor.read_config(ctx).get("display") or {}).get("skin") or "default") == "default":
        patch["set"]["display"] = {"skin": "local-coworker"}
    if ctx.options.get("memory", not refresh or "project-brain" not in there):
        patch["set"]["memory"] = {"provider": "project-brain"}
    # Hermes's own check for a newer Hermes. The version comes with Local Coworker, so there is nothing to look for.
    patch["set"]["updates"] = {"check": False}
    state = ctx.state()
    chosen = state.setdefault("chosen_once", [])
    for dotted, value in CHOSEN_ONCE.items():
        if dotted not in chosen:
            section, leaf = dotted.split(".")
            patch["set"].setdefault(section, {})[leaf] = value
            chosen.append(dotted)
    for dotted, value in FILLED_ONCE.items():
        if dotted not in chosen:
            section, leaf = dotted.split(".")
            patch["default"].setdefault(section, {})[leaf] = value
            chosen.append(dotted)
    if "connections" not in chosen:
        chosen.append("connections")
        if tool_was_used(ctx, "manage_connections"):
            say("  Hermes's hosted connections stay on: they were used here. Every other install has them off.")
        else:
            patch["append"]["agent.disabled_toolsets"] = ["connections"]
    ctx.merge_config(patch)
    ctx.save_state(state)
    mend_provider(ctx)
    mend_workers(ctx)
    if ctx.options.get("links", True):
        local_bin = Path.home() / ".local" / "bin"
        for name, script in (("local-coworker", None), ("hermes-loop", "engineering-loop"), ("hermes-brain", "project-brain"),
                             *((old, "coworker") for old in OLD_COMMANDS if (local_bin / old).is_symlink())):
            source = update.stable_script(ctx.project) if script is None else ctx.root / "bin" / script
            target = local_bin / name
            if target.exists() and not target.is_symlink():
                warn(f"{target} exists and is not a link; left alone")
                continue
            if target.is_symlink() and not ctx.options.get("force_links"):
                # A command that already points at another install stays with it. Replacing it
                # here would silently move the command to this folder.
                points_at = Path(os.path.realpath(target))
                ours = any(base.resolve() in points_at.parents for base in (ctx.root, ctx.project))
                if not ours and points_at.exists():
                    warn(f"{target} already points at {points_at}; left alone. "
                         "Use --force-links to point it at this install.")
                    continue
            ctx.runner.link(source, target)
        if str(local_bin) not in os.environ.get("PATH", "").split(":"):
            warn(f"{local_bin} is not on your PATH. Add it, or call {ctx.project / 'bin' / 'local-coworker'} directly.")
    ctx.mark("agent-files")
    write_skill_map(ctx)


def set_default_chat(ctx: Context, chat: str) -> None:
    """Which chat opens when `local-coworker` is given nothing else."""
    note = ctx.root / "bin" / ".default-chat"
    if chat == "raven":
        ctx.runner.write(note, "raven\n")
    elif note.exists() and not ctx.runner.dry_run:
        note.unlink()
