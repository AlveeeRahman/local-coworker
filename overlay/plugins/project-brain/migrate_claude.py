"""One-way import of Claude Code user skills and curated Markdown project notes."""

import re
import shutil
from pathlib import Path

from brain import EXCLUDED, SECRET, brain_dir, project_root, save_note

HOME = Path(__file__).resolve().parents[2]
USER = Path.home()
SOURCE = USER / ".claude"
# Skill names never to import: one per line in $HERMES_HOME/project-brain-skip.txt.
def _names(filename: str) -> set:
    try:
        return {line.strip().casefold() for line in (HOME / filename).read_text(encoding="utf-8").splitlines()
                if line.strip() and not line.startswith("#")}
    except OSError:
        return set()


SKIP = _names("project-brain-skip.txt")
# Hermes equivalents for Claude-only tools, appended to a skill of that name when it is imported.
OVERRIDES = {
    "built-in-browser": "Use Hermes `browser_exec` for browser interaction or the installed Playwright checks for repeatable tests. Claude's browser tabs, sessions, and permissions do not transfer.",
    "chrome-browser": "Use Hermes `browser_exec`, or Playwright for repeatable tests. Claude-in-Chrome's browser extension and logged-in Chrome session are not available here.",
    "computer-use": "Use the DeskDive desktop tools when they are installed; otherwise Hermes browser control only covers web pages. Do not claim access to desktop applications you cannot reach.",
    "google-workspace": "Claude's Google connectors are not installed. Use connected Hermes tools only if separately configured; otherwise work on local files or return the prepared draft.",
    "deep-research": "Use Hermes web search and extraction, then check primary sources. If search is unavailable, state that instead of substituting unsupported connectors.",
}


def existing() -> set:
    """Skill names this install already has. An import never replaces one of them."""
    return {path.parent.name for path in (HOME / "skills").glob("**/SKILL.md")
            if "claude-import" not in path.parts}


SKIP_NOTES = {"memory.md"} | _names("project-brain-skip-notes.txt")


def _slug(name: str) -> str:
    """Claude Code names a project folder after its path, with every other character as a dash."""
    return re.sub(r"[^A-Za-z0-9]", "-", name)


def workspace_for(slug: str) -> Path | None:
    """The directory a Claude Code project slug stands for, or None when it is gone.

    ``-home-ann-my-app`` could be /home/ann/my-app or /home/ann/my/app, so the
    path is rebuilt against the directories that exist.
    """
    def walk(folder: Path, rest: str) -> Path | None:
        if not rest:
            return folder
        try:
            children = sorted((child for child in folder.iterdir() if child.is_dir()),
                              key=lambda child: -len(child.name))
        except OSError:
            return None
        for child in children:
            name = _slug(child.name)
            if rest == name or rest.startswith(name + "-"):
                found = walk(child, rest[len(name) + 1:])
                if found is not None:
                    return found
        return None

    return walk(Path("/"), slug.lstrip("-")) if slug.startswith("-") else None


def projects() -> dict:
    found = {}
    for folder in sorted((SOURCE / "projects").glob("*")):
        if (folder / "memory").is_dir():
            workspace = workspace_for(folder.name)
            if workspace is not None:
                found[folder.name] = workspace
    return found


def migrate_skills():
    converted = []
    skipped = []
    have = existing()
    paths = sorted({p for pattern in ("skills/*/SKILL.md", "skills/synced/*/*/SKILL.md") for p in SOURCE.glob(pattern)})
    for path in paths:
        name = path.parent.name
        if name in SKIP or name in have or path.resolve() != path:
            skipped.append(name)
            continue
        source = path.read_text(encoding="utf-8")
        if SECRET.search(source) or EXCLUDED.search(source):
            skipped.append(name)
            continue
        target_name = "claude-humanizer" if name == "humanizer" else name
        target = HOME / "skills" / "claude-import" / target_name
        match = re.fullmatch(r"---\n(.*?)\n---\n(.*)", source, re.S)
        if not match:
            skipped.append(name)
            continue
        header, body = match.groups()
        header = re.sub(r"^name:.*$", f"name: {target_name}", header, count=1, flags=re.M)
        bridge = (
            "## Hermes compatibility\n\nThis copy is adapted from the local Claude Code skill. "
            "Use Hermes tool names: `terminal`, `read_file`, `write_file`, `patch`, `search_files`, "
            "`skill_view` and `delegate_task` only when available. Do not run Claude-only slash commands, "
            "hooks, or MCP servers. Check local commands and connector availability before using them. "
            "Use current repository instructions for the project, and inspect any bundled scripts before running them."
        )
        if name in OVERRIDES:
            bridge += "\n\n" + OVERRIDES[name]
        # Preserve the portable reference tree; never copy installed dependencies, credentials or symlinks.
        for item in path.parent.rglob("*"):
            relative = item.relative_to(path.parent)
            if (item == path or not item.is_file() or item.resolve() != item or
                any(part.startswith(".") or part in {"node_modules", "__pycache__", "venv"} for part in relative.parts)
                or item.suffix.lower() in {".pem", ".key", ".sqlite", ".db", ".pyc"}
                or item.stat().st_size > 2_000_000):
                continue
            data = item.read_bytes()
            if b"\x00" not in data:
                text = data.decode("utf-8", errors="replace")
                if SECRET.search(text) or EXCLUDED.search(text):
                    continue
            out = target / relative
            if not out.exists():
                out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(item, out)
        output = target / "SKILL.md"
        if not output.exists():
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(f"---\n{header}\n---\n\n{bridge}\n\n{body}", encoding="utf-8")
        converted.append(target_name)
    return converted, skipped


def migrate_notes():
    imported = []
    skipped = []
    for slug, cwd in projects().items():
        src = SOURCE / "projects" / slug / "memory"
        root = project_root(cwd)
        folder = brain_dir(HOME, root)
        for path in sorted(src.glob("*.md")):
            if path.name.casefold() in SKIP_NOTES or path.resolve() != path:
                continue
            data = path.read_text(encoding="utf-8")
            try:
                save_note(folder / "Claude Code" / cwd.name / path.name, data, replace=True)
            except (ValueError, FileExistsError):
                skipped.append(f"{cwd.name}/{path.name}")
                continue
            imported.append((cwd.name, path.name))
    return imported, skipped


if __name__ == "__main__":
    skills, skipped_skills = migrate_skills()
    notes, skipped_notes = migrate_notes()
    print(f"Skills ({len(skills)}): {', '.join(skills)}")
    print(f"Not copied (already present, filtered or malformed): {', '.join(skipped_skills) or 'none'}")
    print(f"Project notes ({len(notes)}): {', '.join(f'{project}/{name}' for project, name in notes)}")
    print(f"Unmapped or filtered project notes: {', '.join(skipped_notes) or 'none'}")
