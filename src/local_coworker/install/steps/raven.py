"""Setup step: Raven, a second chat in front of Hermes."""

from __future__ import annotations

from ...utils.system import say, sha256_file, step
from ..context import Context
from .agent_files import LAUNCHER
from .common import locked_environment


def raven_installed(ctx: Context) -> bool:
    """Whether the Raven in this install is the one Local Coworker pins."""
    marker = ctx.root / "tools" / "raven" / "venv" / ".installed"
    return marker.is_file() and marker.read_text(encoding="utf-8").strip() == sha256_file(ctx.project / ctx.pins["raven"]["lock"])


def set_up_raven(ctx: Context) -> None:
    """Raven in front of Hermes: `local-coworker raven`. The PyPI project called raven is something else."""
    pin = ctx.pins["raven"]
    step(f"Raven {pin['version']}")
    say("  about 1.1 GB of Python packages")
    locked_environment(ctx, ctx.root / "tools" / "raven" / "venv", pin)
    ctx.runner.copy(ctx.project / "agent" / "scripts" / "raven-local", ctx.root / "bin" / "raven-local", mode=0o755)
    ctx.runner.write(ctx.root / "bin" / "coworker", LAUNCHER, mode=0o755)        # it learned the word in 1.5
    ctx.mark("raven", version=pin["version"])
    say("  start it with: local-coworker raven      make it the one that opens by itself: local-coworker default-chat raven")
