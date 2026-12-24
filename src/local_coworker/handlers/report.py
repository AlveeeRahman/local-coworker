"""A description of an install that is safe to paste into a public issue.

It says what a maintainer needs (versions, hardware class, what is installed,
what the checks found, the end of the install log) and leaves out who you are:
the home folder, the account name, the machine name and anything shaped like a
key are replaced before a line is printed.
"""

from __future__ import annotations

import getpass
import re
import socket
from pathlib import Path

from .. import __version__
from ..install.context import Context
from ..utils import hardware
from ..utils.system import safe_text
from . import doctor

# Provider keys, bearer tokens, and NAME=value lines whose name says the value is a secret.
_SECRETS = [
    re.compile(r"\b(sk|pk|rk|hf|ghp|gho|ghs|ghu|github_pat|xox[abprs]|AIza|nvapi|gsk|tvly|fc)[-_][A-Za-z0-9_\-]{12,}"),
    re.compile(r"(?i)\b(bearer|token|authorization)[\"'=: ]+[A-Za-z0-9._\-]{16,}"),
    re.compile(r"(?i)\b([A-Z0-9_]*(KEY|TOKEN|SECRET|PASSWORD)[A-Z0-9_]*)\s*[=:]\s*\S+"),
]
# Account names so common that replacing them would only mangle ordinary words.
_ORDINARY = {"root", "user", "ubuntu", "admin", "runner", "test", "home", "local", "coworker"}


def redact(text: str, home: Path | None = None) -> str:
    """``text`` with the home folder, account, machine name and key-shaped strings replaced."""
    home = home or Path.home()
    text = text.replace(str(home), "~")
    try:
        text = text.replace(str(home.resolve()), "~")
    except OSError:
        pass
    for pattern in _SECRETS:
        text = pattern.sub(lambda found: (found.group(1) + "=[removed]") if found.re is _SECRETS[2] else "[removed]",
                           text)
    names = []
    try:
        names.append(getpass.getuser())
    except (KeyError, OSError):
        pass
    names.append(socket.gethostname().split(".")[0])
    for name in names:
        if name and len(name) >= 3 and name.lower() not in _ORDINARY:
            text = re.sub(rf"\b{re.escape(name)}\b", "[name]", text)
    return text


def build(ctx: Context, log_lines: int = 60) -> str:
    hw = ctx.hw
    state = ctx.state()
    pins = ctx.pins
    lines = ["### Local Coworker report", "",
             f"- Local Coworker {__version__}; Hermes pin {pins['hermes-agent']['version']} ({pins['hermes-agent']['commit'][:10]}); "
             f"Tandem pin {pins['tandem.cpp']['commit'][:10]}",
             "- components: " + (", ".join(sorted(state.get("components", {}))) or "none recorded"),
             "- models: " + (", ".join(sorted(state.get("models", {}))) or "none recorded"),
             "- installed with: " + (", ".join(
                 f"{key} {value}" for key, value in (state.get("environment") or {}).items()
                 if key in ("recorded", "version", "python", "distro", "driver", "toolkit_cuda") and value)
                 or "not recorded (installed before this was kept)"), "",
             "```", *hardware.summary(hw),
             "Tools    " + ", ".join(f"{name} {version}" for name, version in hw["tools"].items() if version), "```", ""]
    if ctx.hermes_bin.exists():
        rows = doctor.run(ctx)
        lines += ["```"] + [f"{status:4}  {check}  {detail}" for status, check, detail, _ in rows] + ["```", ""]
    else:
        lines += ["Hermes is not installed at the install folder, so the checks were not run.", ""]
    log = ctx.root / "logs" / "install.log"
    try:
        tail = log.read_text(encoding="utf-8", errors="replace").splitlines()[-log_lines:]
    except OSError:
        tail = []
    if tail:
        lines += [f"Last {len(tail)} lines of the install log:", "```", *(safe_text(line, 400) for line in tail), "```"]
    return redact("\n".join(lines))
