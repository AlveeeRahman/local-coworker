"""Take an install out again, without touching anything that is not part of it.

Deleting files is the one thing this kit does that cannot be undone, so the
rules are narrow. The folder must be recognisably an install; it must not be a
link, the home folder or a system folder. By default only what was downloaded
or built is removed, and what the person made (notes, keys, settings, chat
history, their own skills) stays where it is. ``purge`` removes the folder.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from .util import KitError, human, say, warn

LINKS = ("coworker", "hermes-coworker", "hermes-loop", "hermes-brain", "kit")
# Downloaded, built or generated: all of it comes back with a new install.
PROGRAM = ("hermes-agent", "installs", "engine", "tools", "runtimes", "runtime", "cache", "audio_cache", "image_cache",
           "lsp", "logs", "checks", "bin", "telemetry")


def check(root: Path) -> None:
    """Refuse a folder that this kit should never delete from."""
    home = Path.home().resolve()
    if root.is_symlink():
        raise KitError(f"{root} is a link. Give the folder it points at.")
    resolved = root.resolve()
    if not resolved.is_dir():
        raise KitError(f"there is no install at {root}")
    if resolved == home or resolved in home.parents or len(resolved.parts) < 3:
        raise KitError(f"refusing to remove {resolved}: it is a home or system folder, not an install")
    looks_installed = (resolved / "kit-state.json").is_file() or (
        (resolved / "hermes-agent").is_dir() and (resolved / "config.yaml").is_file())
    if not looks_installed:
        raise KitError(f"{resolved} does not look like a Local Coworker install (no kit-state.json, and no "
                       "hermes-agent folder with a config.yaml). Nothing was removed.")


def size_of(path: Path) -> int:
    """Bytes under ``path``, not following links (a linked model file belongs to someone else)."""
    if path.is_symlink() or not path.exists():
        return 0
    if path.is_file():
        return path.stat().st_size
    total = 0
    for folder, _, files in os.walk(path, followlinks=False):
        for name in files:
            try:
                item = Path(folder, name)
                if not item.is_symlink():
                    total += item.stat().st_size
            except OSError:
                pass
    return total


def _model_files(root: Path) -> list[Path]:
    """Model files the kit put in: the ones its state file records, and the speech models."""
    try:
        state = json.loads((root / "kit-state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    found = []
    for record in (state.get("models") or {}).values():
        for name in record.get("files") or []:
            found.append(root / "models" / str(name).rsplit("/", 1)[-1])
        if record.get("projector"):
            found.append(root / "models" / "assets" / str(record["projector"]).rsplit("/", 1)[-1])
    # The speech models are the kit's; the voice someone recorded for Qwen3-TTS to copy is theirs.
    speech = root / "models" / "speech"
    if speech.is_dir() and not speech.is_symlink():
        found += [item for item in sorted(speech.iterdir()) if item.name != "voices"]
    inside = (root / "models").resolve()
    return [item for item in found
            if (item.exists() or item.is_symlink()) and inside in item.absolute().parents]


def plan(root: Path, kit_root: Path, links_dir: Path, kit_home: Path | None, purge: bool,
         remove_kit: bool = False) -> dict:
    """What an uninstall would do, as data: nothing is changed here.

    A command in ``links_dir`` goes only if it points into the install being
    removed. The ``kit`` command points at the kit, which may serve other
    installs and is needed to install again, so it goes only with the kit.
    """
    root = root.resolve()
    links = []
    bases = [root]
    if remove_kit:
        bases += [kit_root.resolve()] + ([kit_home.resolve()] if kit_home else [])
    for name in LINKS:
        link = links_dir / name
        if link.is_symlink():
            target = Path(os.path.realpath(link))
            if any(base == target or base in target.parents for base in bases):
                links.append(link)
    if purge:
        targets = [root]
    else:
        targets = [root / name for name in PROGRAM if (root / name).exists() or (root / name).is_symlink()]
        targets += _model_files(root)
    return {"root": root, "purge": purge, "links": links, "targets": targets,
            "bytes": sum(size_of(item) for item in targets)}


def describe(found: dict, kit_home: Path | None, remove_kit: bool) -> str:
    root = found["root"]
    if found["purge"]:
        lines = [f"Delete        {root}, with everything in it: notes, keys, settings, chat history "
                 f"({human(found['bytes'])})"]
    else:
        names = ", ".join(sorted({str(item.relative_to(root)).split("/")[0] for item in found["targets"]})) or "nothing"
        lines = [f"Delete        from {root}: {names}  ({human(found['bytes'])})",
                 "Keep          your notes, keys, settings, chat history, skills and plugins, in that folder"]
    lines.append("Links         model files that are links to files elsewhere: only the links go")
    if found["links"]:
        lines.append("Remove links  " + ", ".join(str(link) for link in found["links"]))
    if kit_home:
        lines.append(("Delete kit    " if remove_kit else "Keep kit      ") + str(kit_home))
    return "\n".join(lines)


def run(found: dict, runner, stop=None) -> None:
    """Carry out ``found``."""
    if stop:
        stop()
    for link in found["links"]:
        say(f"  removing link {link}")
        if not runner.dry_run:
            link.unlink()
    for item in found["targets"]:
        say(f"  removing {item}")
        if runner.dry_run:
            continue
        if item.is_symlink() or item.is_file():
            item.unlink()
        elif item.is_dir():
            # rmtree removes links themselves and never what they point at.
            _rmtree(item)
    if found["purge"] and not runner.dry_run and found["root"].exists():
        warn(f"some files under {found['root']} could not be removed (see above). Delete the folder by hand.")


def _rmtree(folder: Path) -> None:
    """Remove a folder, reporting what could not be removed. The error hook changed name in
    Python 3.12 and the old one is going away, so both are handled."""
    import sys
    if sys.version_info >= (3, 12):
        shutil.rmtree(folder, onexc=lambda function, path, error: warn(f"could not remove {path}: {error}"))
    else:
        shutil.rmtree(folder, onerror=lambda function, path, info: warn(f"could not remove {path}: {info[1]}"))
