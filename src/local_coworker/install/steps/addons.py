"""Setup step: workflow add-ons."""

from __future__ import annotations

import re
import shutil
import tempfile
from pathlib import Path

from ...utils.system import say, step, warn
from ..context import Context
from .common import (
    install_from_catalogue,
    kept_theirs,
    patch_copy,
    pinned_clone,
    plugins_there,
    remember,
    run_git,
    standing,
    swap,
    to_switch_on,
)
from .skills import write_skill_map


def _build_addon(ctx: Context, name: str, source: Path, staged: Path) -> None:
    """Assemble one add-on in ``staged``. Nothing here touches the install."""
    stamp = " · ".join(str(ctx.pins[name].get(key, "")) for key in ("repo", "tag", "commit")) + "\n"
    if name == "ponytail":
        shutil.copytree(source, staged, ignore=shutil.ignore_patterns(".git"))
        return
    staged.mkdir(parents=True)
    if name == "superpowers":
        for item in ("plugin.yaml", "__init__.py"):
            shutil.copyfile(source / ".hermes-plugin" / item, staged / item)
        shutil.copytree(source / "skills", staged / "skills")
        # Upstream's example prints the whole environment. Keep the workflow,
        # but never show a command that dumps secret values into a log.
        skill = staged / "skills" / "systematic-debugging" / "SKILL.md"
        if skill.exists():
            skill.write_text(re.sub(
                r"^([ \t]*)printenv\b[^\n]*",
                r"\1# Check only the names of required variables; never print their values.",
                skill.read_text(encoding="utf-8"), flags=re.MULTILINE), encoding="utf-8")
    else:
        upstream = source / "SKILL.md" if name == "humanizer" else source / "skills" / name / "SKILL.md"
        text = upstream.read_text(encoding="utf-8")
        if name == "humanizer":
            text = re.sub(r"^name: humanizer\s*$", "name: humanizer-upstream", text, count=1, flags=re.MULTILINE)
        (staged / "SKILL.md").write_text(text, encoding="utf-8")
    shutil.copyfile(source / "LICENSE", staged / "LICENSE")
    (staged / "UPSTREAM.md").write_text(stamp)


def set_up_addons(ctx: Context) -> None:
    step("Workflow add-ons (Ponytail, Superpowers, Humanizer, Caveman, official plugins)")
    enabled, there, again = [], plugins_there(ctx), "local-coworker add addons"
    for name, commit in ctx.pins["hermes-plugins"].items():
        folder = ctx.root / "plugins" / name
        state = standing(ctx, folder, commit) if folder.exists() else ""
        if state in ("current", "theirs"):
            if state == "theirs":
                kept_theirs(folder, again)
            else:
                say(f"  have plugin {name}")
            enabled.append(name)
            continue
        done = install_from_catalogue(ctx, name, commit, there)
        if done is None or done.returncode == 0:
            enabled.append(name)
            if done is not None:
                say(f"  {'updated' if state else 'installed'} plugin {name} (at {commit[:10]})")
                remember(ctx, folder, commit)
        elif state:
            warn(f"Hermes could not update its {name} plugin; the one from before stays. Retry with `{again}`.\n"
                 + (done.stdout or "").strip()[-400:])
            enabled.append(name)
        else:
            warn(f"Hermes could not install its {name} plugin; it is left out. Retry with `local-coworker add addons`.\n"
                 + (done.stdout or "").strip()[-400:])
    plugins, skills = ctx.root / "plugins", ctx.root / "skills" / "upstream"
    targets = {"ponytail": plugins / "ponytail", "superpowers": plugins / "superpowers",
               "humanizer": skills / "humanizer-upstream", "caveman": skills / "caveman"}
    todo, theirs = [], []
    for name, target in targets.items():
        state = standing(ctx, target, ctx.pins[name]["commit"]) if target.exists() else "older"
        if state == "older":
            todo.append(name)
        elif state == "theirs":
            theirs.append(name)
            kept_theirs(target, again)
    if not todo:
        say("  add-ons already present")
    if todo and ctx.runner.dry_run:
        for name in todo:
            run_git(ctx, "clone", "--filter=blob:none", "--no-checkout", ctx.pins[name]["repo"], f"<tmp>/{name}")
    elif todo:
        (ctx.root / "cache").mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=ctx.root / "cache") as tmp:
            work = Path(tmp)
            for name in todo:
                # Built beside the install and moved in with one rename, so an interrupted run
                # never leaves half an add-on for the next run to mistake for a finished one.
                staged = work / "staged" / name
                _build_addon(ctx, name, pinned_clone(ctx, name, work), staged)
                swap(staged, targets[name], work)
                remember(ctx, targets[name], ctx.pins[name]["commit"])
                say(f"  installed {name} {ctx.pins[name].get('tag') or ctx.pins[name].get('version', '')}")
    if "ponytail" not in theirs:
        patch_copy(ctx, targets["ponytail"], "ponytail")      # as it comes, it adds its rules to every chat by itself
    enabled += [name for name in ("ponytail", "superpowers") if ctx.runner.dry_run or targets[name].exists()]
    ctx.merge_config({"set": {"plugins": {"entries": {"ponytail": {"allow_tool_override": False},
                                                       "superpowers": {"allow_tool_override": False}}}},
                      # Their opening text. Superpowers' tells the model to load a skill on "even a 1% chance", against
                      # the skill map; its skills are listed all the same. Ponytail's comes only when the user asks
                      # for it, and stays out of the workers' chats even then.
                      "default": {"plugins": {"entries": {"ponytail": {"chat_text": "main"},
                                                          "superpowers": {"chat_text": "off"}}}},
                      "append": {"plugins.enabled": to_switch_on(ctx, enabled, there)}})
    ctx.mark("addons")
    write_skill_map(ctx)
