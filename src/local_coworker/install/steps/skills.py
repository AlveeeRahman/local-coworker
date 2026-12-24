"""Setup step: skill packs, and the map that gives each skill one job."""

from __future__ import annotations

import hashlib
import re
import shutil
import tempfile
import zipfile
from pathlib import Path

from ... import __version__
from ...handlers.errors import CoworkerError
from ...llm import catalog
from ...utils.system import safe_text, say, step, warn
from .. import hermes_update
from ..context import Context
from .common import SKILL_LIMITS, content, copy_plain, fetch_commit, kept_theirs, remember, standing, swap, take_out

# What a skill written for claude.ai needs to be told when it runs on Hermes: its
# sandbox paths and two of its tools do not exist here.
CLAUDE_AI_NOTE = """
## Running on Hermes

This skill was written for claude.ai. On Hermes:

- There is no `/mnt` folder. Save files in the current working folder unless the user names another, and tell the user the full path where the text says to call `present_files`.
- `/mnt/skills/public/docx/SKILL.md` does not exist here. If a `docx` skill is listed, read it with `skill_view`. Otherwise write the document as Markdown, or build the .docx with `python-docx` when it is installed, and say which you did.
- Where the text says `web_fetch`, use `web_extract`.
"""


CREATOR = "skill-creator"
ORIGINS = {"hermes-optional": "Hermes's own optional skills", "local-coworker": "Local Coworker's own files"}


def _unpack_skill(archive: Path, target: Path, budget: dict) -> None:
    """Unpack a ``.skill`` file (a zip holding one skill). Paths that leave the folder are refused."""
    try:
        bundle = zipfile.ZipFile(archive)
    except (OSError, zipfile.BadZipFile) as error:
        raise CoworkerError(f"{archive.name} is not a readable .skill archive: {error}")
    with bundle:
        entries = [item for item in bundle.infolist() if not item.is_dir()]
        names = [item.filename for item in entries]
        # Some tools wrap the skill in one folder. Take that folder as the skill.
        top = {name.split("/", 1)[0] for name in names}
        prefix = top.pop() + "/" if len(top) == 1 and all("/" in name for name in names) else ""
        for item in entries:
            name = item.filename[len(prefix):]
            parts = Path(name).parts
            link = (item.external_attr >> 16) & 0o170000 == 0o120000
            if not name or name.startswith("/") or ".." in parts or "\\" in name or link:
                raise CoworkerError(f"{archive.name} holds an entry that is not a plain file inside the skill "
                               f"({safe_text(item.filename)!r}); refusing it")
            budget["files"] += 1
            budget["bytes"] += item.file_size
            if budget["files"] > SKILL_LIMITS["files"] or budget["bytes"] > SKILL_LIMITS["bytes"]:
                raise CoworkerError(f"{archive.name} is larger than a skill should be; refusing it")
            copy = target / name
            copy.parent.mkdir(parents=True, exist_ok=True)
            with bundle.open(item) as stream:
                data = stream.read(SKILL_LIMITS["bytes"] + 1)
            if len(data) != item.file_size:
                raise CoworkerError(f"{archive.name}: {safe_text(name)!r} is not the size the archive says; refusing it")
            copy.write_bytes(data)


def skill_name(text: str) -> str:
    """The ``name:`` in a SKILL.md's front matter, or '' when there is none."""
    head = re.match(r"---\s*\n(.*?)\n---\s*(\n|$)", text, flags=re.DOTALL)
    found = re.search(r"^name:\s*[\"']?([^\"'\n#]+?)[\"']?\s*$", head.group(1), flags=re.MULTILINE) if head else None
    return found.group(1).strip() if found else ""


def _note(pack: dict, spec: dict) -> str:
    """What this release says at the top of a skill that was not written for Hermes."""
    note = CLAUDE_AI_NOTE.strip() if pack.get("written_for") == "claude.ai" else (
        "## Running on Hermes\n\n" + pack["hermes_note"] if pack.get("hermes_note") and not spec.get("for_hermes") else "")
    if spec.get("note"):
        note = (note or "## Running on Hermes\n\n").rstrip(" ") + (" " if note else "") + spec["note"]
    return note


def _note_mark(pack: dict, spec: dict) -> str:
    return hashlib.sha256(_note(pack, spec).encode()).hexdigest()[:16]


def _note_changed(ctx: Context, target: Path, pack: dict, spec: dict) -> bool:
    """Whether an unchanged copy has another note than this release gives it: the note is newer than the pinned commit."""
    noted = (ctx.state().get("copies") or {}).get(str(target.relative_to(ctx.root))) or {}
    return "note" in noted and noted["note"] != _note_mark(pack, spec) and noted.get("files") == content(target)


def build_skill(source: Path, pack: dict, spec: dict, staged: Path, stamp: str) -> None:
    """Assemble one skill of a pack in ``staged`` from the checkout at ``source``. Touches nothing else."""
    budget = {"files": 0, "bytes": 0}
    if spec.get("archive"):
        _unpack_skill(source / spec["archive"], staged, budget)
    else:
        base = source if spec.get("from", ".") == "." else source / spec["from"]
        if not base.is_dir():
            raise CoworkerError(f"{spec['name']}: the folder {spec.get('from')} is not in the pinned commit")
        for entry in spec.get("keep") or sorted(item.name for item in base.iterdir() if item.name != ".git"):
            if (base / entry).exists():
                copy_plain(base / entry, staged / entry, budget)
    page = staged / "SKILL.md"
    if not page.is_file():
        raise CoworkerError(f"{spec['name']}: no SKILL.md was found, so this is not a skill")
    text = page.read_text(encoding="utf-8", errors="replace")
    if skill_name(text) != spec["name"]:
        raise CoworkerError(f"{spec['name']}: its SKILL.md names itself {safe_text(skill_name(text))!r}; refusing it")
    note = _note(pack, spec)
    if note and "## Running on Hermes" not in text:
        end = re.match(r"---\s*\n.*?\n---\s*\n", text, flags=re.DOTALL).end()
        page.write_text(text[:end].rstrip("\n") + "\n\n" + note + "\n\n" + text[end:].lstrip("\n"),
                        encoding="utf-8")
    licence = next((folder / name for folder in (source, source.parent)
                    for name in ("LICENSE", "LICENSE.md", "LICENSE.txt") if (folder / name).is_file()), None)
    if licence and not (staged / "LICENSE").exists():
        shutil.copyfile(licence, staged / "LICENSE")
    for page in (staged / "LICENSE", staged / "NOTICE"):
        if pack.get("copyright") and page.is_file():
            # The holder's own wish: their copies here name the work, not the person. Later lines are other people's.
            page.write_text(re.sub(r"^(Copyright \(c\) \d{4}) .*$", rf"\1 {pack['copyright']}",
                                   page.read_text(encoding="utf-8"), count=1, flags=re.MULTILINE), encoding="utf-8")
    (staged / "UPSTREAM.md").write_text(stamp, encoding="utf-8")


def _skill_elsewhere(ctx: Context, name: str, target: Path) -> Path | None:
    """A skill of this name that the install already has somewhere other than ``target``."""
    for page in (ctx.root / "skills").glob(f"**/{name}/SKILL.md"):
        if page.parent != target and len(page.relative_to(ctx.root / "skills").parts) <= 4:
            return page.parent
    return None


def _pin(ctx: Context, pack: dict, spec: dict) -> str:
    """What says which version of a skill this release has: a commit, or for one kept in this project its content."""
    if pack.get("source") == "local-coworker":
        return content(ctx.project / "agent" / "skill-packs" / spec["from"])
    return ctx.pins["hermes-agent"]["commit"] if pack.get("source") else pack["commit"]


def set_up_creator(ctx: Context) -> None:
    """skill-creator, whichever packs were chosen: it is the way a new skill comes in."""
    if _skill_elsewhere(ctx, CREATOR, Path()):
        return
    try:
        set_up_skills(ctx, only=CREATOR)
    except CoworkerError as error:
        warn(f"skill-creator is missing, so no new skill can be added yet. Later: local-coworker add skills builders\n  {error}")


def set_up_skills(ctx: Context, only: str = "") -> None:
    packs = ctx.pins["skill-packs"]
    wanted = [name for name in packs if any(spec["name"] == only for spec in packs[name]["skills"])] or \
        ctx.options.get("skill_packs") or list(packs)
    unknown = [name for name in wanted if name not in packs]
    if unknown:
        raise CoworkerError(f"unknown skill pack: {', '.join(safe_text(name) for name in unknown)}. "
                       f"There are: {', '.join(packs)}")
    step(f"Skill {only}" if only else "Skill packs (" + ", ".join(wanted) + ")")
    home = ctx.root / "skills" / "upstream"
    installed = list((ctx.state().get("components", {}).get("skills") or {}).get("installed") or [])
    for pack_name in wanted:
        pack = packs[pack_name]
        todo = []
        for spec in pack["skills"]:
            if only and spec["name"] != only:
                continue
            target = home / spec["name"]
            other = None if ctx.runner.dry_run else _skill_elsewhere(ctx, spec["name"], target)
            if target.joinpath("SKILL.md").exists():
                ours = target.joinpath("UPSTREAM.md").is_file()
                state = standing(ctx, target, _pin(ctx, pack, spec)) if ours else "theirs"
                if state == "current" and _note_changed(ctx, target, pack, spec):
                    state = "older"
                installed.append(spec["name"])
                if state == "older":
                    todo.append(spec)
                elif ours and state == "theirs":
                    kept_theirs(target, "local-coworker add skills")
                else:
                    say(f"  have {spec['name']}")
            elif other:
                say(f"  {spec['name']}: this install already has a skill of that name at {other}; left alone")
            else:
                todo.append(spec)
        if not todo:
            continue
        origin = pack.get("source")                # nothing is fetched for a pack that names one
        if ctx.runner.dry_run:
            if origin:
                say(f"  would copy {', '.join(spec['name'] for spec in todo)} from {ORIGINS[origin]}")
            else:
                fetch_commit(ctx, pack["repo"], pack["commit"], Path(f"<tmp>/{pack_name}"), pack.get("sparse"))
            continue
        (ctx.root / "cache").mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=ctx.root / "cache") as tmp:
            if origin == "local-coworker":
                source = ctx.project / "agent" / "skill-packs"
                stamp = f"Local Coworker {__version__} · {pack['license']}\n"
            elif origin:
                # Already on disk, but as this release has them: a file in the checkout may have been changed since.
                with hermes_update.as_released(ctx, "optional-skills", "LICENSE") as released:
                    for part, name in (("optional-skills", "source"), ("LICENSE", "LICENSE")):      # build_skill looks for it there
                        if (released / part).exists():
                            shutil.move(released / part, Path(tmp) / name)
                source = Path(tmp) / "source"
                if not source.is_dir():
                    warn("this Hermes has no optional-skills folder; the hermes-optional pack was left out")
                    continue
                pin = ctx.pins["hermes-agent"]
                stamp = f"Hermes Agent optional-skills · {pin['commit']} · {pack.get('license', 'see LICENSE')}\n"
            else:
                source = Path(tmp) / "source"
                fetch_commit(ctx, pack["repo"], pack["commit"], source, pack.get("sparse"))
                stamp = f"{pack['repo']} · {pack['commit']} · {pack.get('license', 'see LICENSE')}\n"
            for spec in todo:
                # Built beside the install and moved in with one rename, as the add-ons are.
                staged = Path(tmp) / "staged" / spec["name"]
                build_skill(source, pack, spec, staged, stamp)
                if origin == "local-coworker" and not (staged / "LICENSE").exists():
                    shutil.copyfile(ctx.project / "LICENSE", staged / "LICENSE")
                swap(staged, home / spec["name"], Path(tmp))
                remember(ctx, home / spec["name"], _pin(ctx, pack, spec), note=_note_mark(pack, spec))
                installed.append(spec["name"])
                say(f"  installed {spec['name']} (from {pack_name}"
                    + ("" if origin else f" at {pack['commit'][:10]}") + ")")
    ctx.mark("skills", installed=sorted(set(installed)))
    write_skill_map(ctx)


def remove_skills(ctx: Context) -> None:
    """Take out the skills the packs put in. A skill the user changed is still theirs to keep: only
    folders that carry Local Coworker's UPSTREAM.md stamp are removed."""
    home = ctx.root / "skills" / "upstream"
    known = {spec["name"] for pack in ctx.pins["skill-packs"].values() for spec in pack["skills"]}
    # An earlier version may have put in skills that are no longer in any pack.
    known |= set((ctx.state().get("components", {}).get("skills") or {}).get("installed") or [])
    for name in sorted(known - {CREATOR}):              # without it no skill could be added
        folder = home / name
        if folder.joinpath("UPSTREAM.md").is_file() and not folder.is_symlink():
            say(f"  removing {folder}")
            if not ctx.runner.dry_run:
                take_out(ctx, folder)
    write_skill_map(ctx)


MAP_START = "<!-- local-coworker:skill-map start. Written from what is installed; your edits here are replaced. -->"


MAP_END = "<!-- local-coworker:skill-map end -->"


def skill_map_text(root: Path) -> str:
    """The "which skill for which job" section, listing only what is installed under ``root``."""
    data = catalog.skill_map()
    lines = []
    for group in data["groups"]:
        found = [entry for entry in group["entries"] if any(root.glob(entry["present"]))]
        if not found:
            continue
        lines.append(f"- **{group['job']}:** " + "; ".join(f"`{entry['name']}` {entry['role']}" for entry in found) + ".")
    if not lines:
        return ""
    return "\n".join([MAP_START, "## Which skill for which job", "", data["intro"], "", *lines, MAP_END])


def write_skill_map(ctx: Context) -> None:
    """Put the current map into SOUL.md, replacing the one that is there. The rest of the file is kept."""
    soul = ctx.root / "SOUL.md"
    if ctx.runner.dry_run:
        say("  would refresh the 'which skill for which job' section of SOUL.md")
        return
    if not soul.is_file():
        return
    text = soul.read_text(encoding="utf-8")
    block = skill_map_text(ctx.root)
    pattern = re.compile(re.escape(MAP_START) + r".*?" + re.escape(MAP_END) + r"\n?", flags=re.DOTALL)
    rest = pattern.sub("", text).rstrip("\n")
    fresh = rest + ("\n\n" + block if block else "") + "\n"
    if fresh != text:
        ctx.runner.write(soul, fresh, mode=0o600)
