"""Carry an install made before 1.5 over to the names used now. Safe to run on any install, any number of times.

In an update this runs after the backup, which holds everything it changes, so an update that is undone also
leaves the names the earlier version looks for.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

OLD_STATE = "kit-state.json"
# Plugins that are no longer offered, with the settings each one made that must go with it.
RETIRED_PLUGINS = {"hermes-lcm": ["context.engine"]}
MAP_MARKS = (("<!-- kit:skill-map start. Written by `kit` from what is installed; your edits here are replaced. -->",
              "<!-- local-coworker:skill-map start. Written from what is installed; your edits here are replaced. -->"),
             ("<!-- kit:skill-map end -->", "<!-- local-coworker:skill-map end -->"))


def state_file(root: Path, name: str) -> Path:
    """The install's record, under its old name when it was not carried over yet."""
    return root / (OLD_STATE if not (root / name).exists() and (root / OLD_STATE).is_file() else name)


def current_names(state: dict) -> dict:
    """A record with the component names used now."""
    components = state.get("components") or {}
    if "overlay" in components:
        components["agent-files"] = components.pop("overlay")
    return state


def run(ctx) -> None:
    old = ctx.root / OLD_STATE
    if old.is_file() and not ctx.state_file.exists():
        ctx.save_state(ctx.state())
        old.unlink()
    # The marker that says a Python environment is complete. Without it, gigabytes would be fetched again.
    # The one of 1.0.x stays beside it: that version looks for it after going back.
    for marker in ctx.root.glob("tools/*/venv/.kit-installed"):
        if not marker.with_name(".installed").exists():
            shutil.copy2(marker, marker.with_name(".installed"))
    soul = ctx.root / "SOUL.md"
    if soul.is_file():
        text = fresh = soul.read_text(encoding="utf-8")
        for before, after in MAP_MARKS:
            fresh = fresh.replace(before, after)
        if fresh != text:
            ctx.runner.write(soul, fresh, mode=0o600)
    log = ctx.root / "logs" / "kit.log"
    if log.is_file() and not (ctx.root / "logs" / "install.log").exists():
        log.rename(log.with_name("install.log"))


def old_command(ctx) -> None:
    """Take away the command called kit, once nothing can lead back to the version that had it. One that still leads
    somewhere is left alone."""
    for link in (ctx.root / "bin" / "kit", Path.home() / ".local" / "bin" / "kit"):
        if link.is_symlink() and not link.exists() and Path(os.readlink(link)).name == "kit.sh":
            link.unlink()
