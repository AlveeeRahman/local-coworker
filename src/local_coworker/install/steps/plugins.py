"""Setup step: extra Hermes plugins."""

from __future__ import annotations

import re
import shutil
import tempfile
from pathlib import Path

from ...handlers.errors import CoworkerError
from ...llm import providers
from ...utils.system import output, safe_text, say, step, warn
from .. import dependencies, migrate
from ..context import Context
from .common import (
    copy_plain,
    fetch_commit,
    install_from_catalogue,
    kept_theirs,
    plugins_there,
    put_to_use,
    remember,
    standing,
    swap,
    take_out,
    to_switch_on,
)
from .skills import _skill_elsewhere, build_skill, write_skill_map

PLUGIN_LIMITS = {"files": 3000, "bytes": 64 << 20}


def plugin_name(text: str) -> str:
    """The ``name:`` at the top level of a plugin.yaml, or ''."""
    found = re.search(r"^name:\s*[\"']?([^\"'\n#]+?)[\"']?\s*$", text, flags=re.MULTILINE)
    return found.group(1).strip() if found else ""


def build_plugin(source: Path, pack: dict, staged: Path, stamp: str) -> None:
    """Assemble a pack's plugin in ``staged`` from the checkout at ``source``. Touches nothing else."""
    spec = pack["plugin"]
    base = source if spec.get("from", ".") == "." else source / spec["from"]
    if not base.is_dir():
        raise CoworkerError(f"{spec['name']}: the folder {spec.get('from')} is not in the pinned commit")
    budget = {"files": 0, "bytes": 0}
    skip = set(spec.get("leave_out") or []) | {".git"}
    for entry in sorted(item.name for item in base.iterdir() if item.name not in skip):
        copy_plain(base / entry, staged / entry, budget, PLUGIN_LIMITS)
    manifest = staged / "plugin.yaml"
    if not manifest.is_file() or not (staged / "__init__.py").is_file():
        raise CoworkerError(f"{spec['name']}: no plugin.yaml and __init__.py were found, so this is not a Hermes plugin")
    named = plugin_name(manifest.read_text(encoding="utf-8", errors="replace"))
    if named != spec["name"]:
        raise CoworkerError(f"{spec['name']}: its plugin.yaml names itself {safe_text(named)!r}; refusing it")
    licence = next((source / name for name in ("LICENSE", "LICENSE.md", "LICENSE.txt") if (source / name).is_file()), None)
    if licence and not (staged / "LICENSE").exists():
        shutil.copyfile(licence, staged / "LICENSE")
    (staged / "UPSTREAM.md").write_text(stamp, encoding="utf-8")


def sandbox_problem() -> str:
    """Why the bubblewrap sandbox would not start here, or '' if a trial run works."""
    import subprocess
    try:
        trial = subprocess.run(["bwrap", "--ro-bind", "/", "/", "--unshare-user", "--unshare-pid", "--dev", "/dev",
                                "--proc", "/proc", "true"], capture_output=True, text=True, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        return f"bwrap could not be run ({error})"
    if trial.returncode == 0:
        return ""
    restricted = output(["sysctl", "-n", "kernel.apparmor_restrict_unprivileged_userns"]) == "1"
    return ("a trial sandbox did not start: " + (trial.stderr.strip().splitlines() or ["no message"])[-1]
            + ("\n  This system restricts unprivileged user namespaces (kernel.apparmor_restrict_unprivileged_userns=1, "
               "the default on Ubuntu 24.04 and later). The plugin's README explains how to allow them for bwrap: "
               "https://github.com/NousResearch/hermes-official-plugins/tree/main/bubblewrap" if restricted else ""))


def set_up_plugins(ctx: Context) -> None:
    packs = ctx.pins["plugin-packs"]
    wanted = ctx.options.get("plugin_packs")
    if wanted is None:
        wanted = [name for name, pack in packs.items() if pack.get("default")]
    unknown = [name for name in wanted if name not in packs]
    if unknown:
        raise CoworkerError(f"unknown plugin: {', '.join(safe_text(name) for name in unknown)}. "
                       f"There are: {', '.join(packs)}")
    step("Extra plugins (" + (", ".join(wanted) or "none chosen") + ")")
    installed = list((ctx.state().get("components", {}).get("plugins") or {}).get("installed") or [])
    there = plugins_there(ctx)
    for name in wanted:
        pack, target = packs[name], ctx.root / "plugins" / name
        state = standing(ctx, target, pack["commit"]) if name in there else "older"
        skill_home = ctx.root / "skills" / "upstream"
        on = bool(to_switch_on(ctx, [name], there))
        if pack.get("requires") and on and not ctx.runner.dry_run:
            # A plugin that changes how commands run is switched on only where it can work:
            # a sandbox that cannot start would leave the agent unable to run anything.
            lacking = dependencies.missing([pack["requires"]])
            problem = ("it needs:\n" + dependencies.advice(lacking)) if lacking else (
                sandbox_problem() if pack["requires"] == "sandbox" else "")
            if problem and ctx.options.get("refresh"):
                warn(f"{name} was not turned on, because it could not work here: {problem}")
                continue                  # one plugin is no reason to undo an update
            if problem:
                raise CoworkerError(f"{name} was not turned on, because it could not work here: {problem}\n"
                               "Nothing was changed.")
        if state == "current":
            say(f"  have {name}")
        elif state == "theirs":
            kept_theirs(target, f"local-coworker add plugins {name}")
        elif pack.get("catalog"):
            done = install_from_catalogue(ctx, name, pack["commit"], there)
            if done is not None and done.returncode != 0:
                raise CoworkerError(f"Hermes could not install its {name} plugin:\n" + (done.stdout or "").strip()[-600:])
            say(f"  installed {name} {pack.get('version', '')} (at {pack['commit'][:10]}, through Hermes's catalogue)")
        elif ctx.runner.dry_run:
            fetch_commit(ctx, pack["repo"], pack["commit"], Path(f"<tmp>/{name}"), pack.get("sparse"))
        else:
            (ctx.root / "cache").mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=ctx.root / "cache") as tmp:
                source = Path(tmp) / "source"
                fetch_commit(ctx, pack["repo"], pack["commit"], source, pack.get("sparse"))
                stamp = f"{pack['repo']} · {pack['commit']} · {pack.get('license', 'see LICENSE')}\n"
                staged = Path(tmp) / "staged" / name
                build_plugin(source, pack, staged, stamp)
                built = []
                for spec in pack.get("skills") or []:
                    where = skill_home / spec["name"]
                    other = _skill_elsewhere(ctx, spec["name"], where)
                    if where.joinpath("SKILL.md").exists() or other:
                        continue
                    build_skill(source, pack, spec, Path(tmp) / "skills" / spec["name"], stamp)
                    built.append(spec["name"])
                swap(staged, target, Path(tmp))
                for skill in built:
                    swap(Path(tmp) / "skills" / skill, skill_home / skill, Path(tmp))
                    put_to_use(ctx, skill_home / skill)
            say(f"  installed {name} {pack.get('version', '')} (at {pack['commit'][:10]})")
        installed.append(name)
        if state == "older":
            remember(ctx, target, pack["commit"])
        if not on:
            continue                      # its settings are the user's by now
        patch = dict(pack.get("config") or {})
        patch["append"] = {**(patch.get("append") or {}), "plugins.enabled": [name]}
        ctx.merge_config(patch)
        if pack.get("env"):
            providers.set_env(ctx.root / ".env", pack["env"], dry_run=ctx.runner.dry_run)
        if pack.get("note"):
            warn(pack["note"])
    ctx.mark("plugins", installed=sorted(set(installed)))
    write_skill_map(ctx)


def remove_plugins(ctx: Context, names: list[str] | None = None) -> list[str]:
    """Take out plugins the packs put in: disabled, their settings undone, their files deleted.
    Only folders that carry Local Coworker's UPSTREAM.md stamp are deleted."""
    installed = (ctx.state().get("components", {}).get("plugins") or {}).get("installed") or []
    # An earlier version may have put in plugins that are no longer offered. They can always be taken out.
    packs = {**{name: {"unconfig": {"remove": migrate.RETIRED_PLUGINS.get(name, [])}, "skills": [{"name": name}]}
                for name in installed}, **ctx.pins["plugin-packs"]}
    removed = []
    for name in names or list(packs):
        if name not in packs:
            raise CoworkerError(f"unknown plugin: {safe_text(name)}. There are: {', '.join(packs)}")
        pack, folder = packs[name], ctx.root / "plugins" / name
        ours = folder.joinpath("UPSTREAM.md").is_file() or (pack.get("catalog") and folder.is_dir())
        if not ours or folder.is_symlink():
            continue
        # Settings first: a sandbox back end must stop being the back end before its plugin goes.
        patch = dict(pack.get("unconfig") or {})
        patch["drop"] = {"plugins.enabled": [name]}
        ctx.merge_config(patch)
        say(f"  removing {folder}")
        if pack.get("catalog"):
            ctx.hermes("plugins", "remove", name, check=False, capture=True)
        if not ctx.runner.dry_run:
            if folder.is_dir():
                take_out(ctx, folder)
            for spec in pack.get("skills") or []:
                skill = ctx.root / "skills" / "upstream" / spec["name"]
                if skill.joinpath("UPSTREAM.md").is_file() and not skill.is_symlink():
                    take_out(ctx, skill)
        removed.append(name)
    write_skill_map(ctx)
    return removed
