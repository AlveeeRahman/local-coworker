"""What Local Coworker needs from the machine, checked against ``config/dependencies.json``.

That file is the list of claimed dependencies. Keeping it honest is the point:
a unit test fails when the code calls a program that is not declared there, the
installer runs :func:`missing` before it changes anything and names everything
that is absent in one go, and CI installs exactly the declared packages into an
otherwise empty container before it runs the install.
"""

from __future__ import annotations

import re
from pathlib import Path

from ..utils.system import CONFIG, load_json, output, which


def manifest() -> dict:
    return load_json(CONFIG / "dependencies.json")["components"]


def _version(text: str) -> tuple:
    found = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", text or "")
    return tuple(int(part or 0) for part in found.groups()) if found else ()


def _library(name: str) -> bool:
    for tool in ("ldconfig", "/sbin/ldconfig", "/usr/sbin/ldconfig"):
        listing = output([tool, "-p"]) if (which(tool) or Path(tool).exists()) else ""
        if listing:
            return name in listing
    return True     # cannot ask: do not claim it is missing


def present(need: dict) -> tuple[bool, str]:
    """Whether one declared need is met here, and a word about what was found."""
    if "command" in need:
        names = [need["command"], *need.get("alternatives", [])]
        found = next((name for name in names if which(name)), None)
        if not found:
            return False, "not found"
        if need.get("min"):
            have = _version(output([found, "--version"]))
            want = _version(need["min"])
            if have and have[:len(want)] < want:
                return False, f"{'.'.join(map(str, have[:2]))} is older than {need['min']}"
        return True, found
    if "library" in need:
        return (True, need["library"]) if _library(need["library"]) else (False, "not found")
    if "file" in need:
        paths = [need["file"], *need.get("alternatives", [])]
        found = next((path for path in paths if Path(path).exists()), None)
        return (True, found) if found else (False, "not found")
    return True, ""


def label(need: dict) -> str:
    return need.get("command") or need.get("library") or need.get("file", "")


def missing(components: list[str], include_optional: bool = False) -> list[dict]:
    """Declared needs of ``components`` that are not met on this machine."""
    data, out, seen = manifest(), [], set()
    for name in components:
        for need in data[name]["needs"]:
            if need.get("provided_by") or (need.get("optional") and not include_optional):
                continue
            ok, found = present(need)
            if not ok and label(need) not in seen:
                seen.add(label(need))
                out.append({**need, "component": name, "found": found})
    return out


def packages(components: list[str], manager: str = "apt", include_optional: bool = False) -> list[str]:
    """Package names that satisfy ``components`` on a distribution, in a stable order, each once."""
    data, out = manifest(), []
    for name in components:
        for need in data[name]["needs"]:
            package = need.get(manager, "")
            if need.get("provided_by") or (need.get("optional") and not include_optional) or not package:
                continue
            if re.fullmatch(r"[a-z0-9][a-z0-9.+-]*", package) and package not in out:
                out.append(package)
    return out


def advice(needs: list[dict]) -> str:
    """How to get what is missing: one line a person can run, plus what a package name cannot say."""
    lines = []
    for need in needs:
        lines.append(f"  {label(need)}: {need['found']} ({need['why']})")
    apt = sorted({need["apt"] for need in needs if re.fullmatch(r"[a-z0-9][a-z0-9.+-]*", need.get("apt", ""))})
    dnf = sorted({need["dnf"] for need in needs if re.fullmatch(r"[a-z0-9][a-z0-9.+-]*", need.get("dnf", ""))})
    other = [need for need in needs if need.get("apt") and not re.fullmatch(r"[a-z0-9][a-z0-9.+-]*", need["apt"])]
    if apt:
        lines.append("  Ubuntu or Debian: sudo apt install " + " ".join(apt))
    if dnf:
        lines.append("  Fedora: sudo dnf install " + " ".join(dnf))
    for need in other:
        lines.append(f"  {label(need)}: {need['apt']}")
    return "\n".join(lines)


def wanted(options: dict) -> list[str]:
    """The manifest components an install with these options depends on."""
    parts = ["core"]
    if options.get("brain") != "cloud" and options.get("tandem") and not options.get("engine_binary"):
        parts.append("engine")
    if options.get("desktop") and not options.get("deskdive_binary"):
        parts.append("desktop")
    if options.get("reader"):
        parts.append("reader")
    return parts


def markdown() -> str:
    """The manifest as a page for people."""
    lines = ["# What Local Coworker needs from the machine", "",
             "Generated from `config/dependencies.json` by `local-coworker dependencies --markdown`; edit that file, not this one. "
             "A test fails when the installer's code calls a program that is not listed here, and CI installs "
             "exactly the required packages below into an empty container before it runs the install.", ""]
    for name, part in manifest().items():
        lines += [f"## {part['what']} (`{name}`)", "", "| Needs | Ubuntu or Debian | Fedora | Required | Why |", "|---|---|---|---|---|"]
        for need in part["needs"]:
            what = f"`{label(need)}`" + (f" {need['min']}+" if need.get("min") else "")
            if need.get("alternatives"):
                what += " or " + ", ".join(f"`{item}`" for item in need["alternatives"])
            required = "comes with Hermes" if need.get("provided_by") else ("optional" if need.get("optional") else "yes")
            lines.append(f"| {what} | {need.get('apt', '')} | {need.get('dnf', '')} | {required} | {need['why']} |")
        lines.append("")
    return "\n".join(lines)
