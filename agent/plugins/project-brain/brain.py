"""Local, project-scoped retrieval over the Obsidian Markdown source of truth."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import tempfile
from pathlib import Path

MAX_FILE = 64_000
MAX_NOTES = 256
TERMS = re.compile(r"[^\W_]+", re.UNICODE)
STOP = set(["a", "an", "and", "are", "as", "at", "be", "by", "can", "did", "do", "does", "for", "from", "had", "has", "have", "how", "i", "in", "is", "it", "me", "my", "of", "on", "or", "our", "please", "that", "the", "their", "this", "to", "use", "was", "we", "what", "when", "where", "which", "who", "will", "with", "you", "your"])


def _excluded() -> re.Pattern:
    """Topics kept out of project memory. One regular expression per line in
    ``$HERMES_HOME/project-brain-exclude.txt``; with no file nothing is excluded."""
    home = Path(os.environ.get("HERMES_HOME") or Path(__file__).resolve().parents[2])
    try:
        lines = [line.strip() for line in (home / "project-brain-exclude.txt").read_text(encoding="utf-8").splitlines()]
        patterns = [line for line in lines if line and not line.startswith("#")]
        return re.compile("|".join(f"(?:{pattern})" for pattern in patterns), re.IGNORECASE) if patterns else re.compile(r"(?!)")
    except (OSError, re.error):
        return re.compile(r"(?!)")


EXCLUDED = _excluded()
SECRET = re.compile(
    r"-----BEGIN [^-]+PRIVATE KEY-----|\b(?:sk-(?:proj-|ant-)?[\w-]{16,}|"
    r"gh[pousr]_[A-Za-z0-9]{20,}|AKIA[A-Z0-9]{16})\b|"
    r"\b(?:api[_ -]?key|password|access[_ -]?token|client[_ -]?secret)\s*[:=]\s*['\"]?[^\s'\"]{8,}", re.IGNORECASE
)


def project_root(cwd: Path, home: Path | None = None) -> Path:
    cwd = cwd.resolve(strict=True)
    if not cwd.is_dir():
        raise ValueError(f"Not a workspace directory: {cwd}")
    try:
        result = subprocess.run(
            ["git", "-C", str(cwd), "rev-parse", "--path-format=absolute", "--git-common-dir", "--show-toplevel"],
            env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
            capture_output=True, text=True, timeout=1, check=True,
        )
        common, top = map(Path, result.stdout.splitlines())
        # A regular repository and all linked worktrees report the same .git.
        return (common.parent if common.name == ".git" else top).resolve()
    except (OSError, ValueError, subprocess.SubprocessError):
        if home is not None:
            for parent in cwd.parents:
                # The home-directory import is intentionally reachable only from $HOME.
                if parent in {Path.home(), Path("/")}:
                    break
                if brain_dir(home, parent).is_dir():
                    return parent
        return cwd


def namespace(root: Path) -> str:
    label = re.sub(r"[^a-z0-9-]+", "-", root.name.casefold()).strip("-") or "workspace"
    return f"{label[:48]}-{digest(str(root))[:12]}"


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def brain_dir(home: Path, root: Path) -> Path:
    base = home / "ObsidianVault" / "Projects"
    target = base / namespace(root)
    if base.resolve() != base or target.resolve() != target:
        raise ValueError("Project Brain does not follow vault symlinks")
    return target


def read_note(path: Path) -> str:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_FILE:
        return ""
    text = path.read_text(encoding="utf-8", errors="replace")
    return "" if SECRET.search(text) or EXCLUDED.search(text) else text


def recall(folder: Path, query: str, limit: int = 4, *, chats: bool = True) -> list[tuple[str, str]]:
    """``chats=False`` leaves the automatic chat records out: decisions are recalled by themselves,
    old conversations only when asked for."""
    tokens = list(dict.fromkeys(t for t in TERMS.findall(query[:6000].casefold()) if t not in STOP))[:24]
    if not tokens or not folder.is_dir():
        return []
    with sqlite3.connect(":memory:") as db:
        db.execute("CREATE VIRTUAL TABLE notes USING fts5(path UNINDEXED, title, body)")
        paths = sorted(
            p for p in folder.rglob("*.md")
            if p.name != "PROJECT.md" and p.absolute() == p.resolve()
            and (chats or p.relative_to(folder).parts[0] != "Sessions")
        )[:MAX_NOTES]
        for path in paths:
            if text := read_note(path):
                db.execute("INSERT INTO notes VALUES (?, ?, ?)", (str(path.relative_to(folder)), path.stem.replace("-", " "), text))
        return db.execute(
            "SELECT path, snippet(notes, 2, '', '', ' … ', 45) FROM notes "
            "WHERE notes MATCH ? ORDER BY bm25(notes, 0, 3, 1), path LIMIT ?",
            (" OR ".join(f'"{token}"' for token in tokens), min(10, max(1, limit))),
        ).fetchall()


def save_note(path: Path, text: str, *, replace: bool = False) -> None:
    if path.absolute() != path.resolve() or len(text.encode()) > MAX_FILE or SECRET.search(text) or EXCLUDED.search(text):
        raise ValueError("Refusing an unsafe, excluded, or oversized note")
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        tmp = Path(handle.name)
        handle.write(text.rstrip() + "\n")
    try:
        if replace:
            tmp.replace(path)
        else:
            try:
                os.link(tmp, path)
            except FileExistsError:
                if path.read_text(encoding="utf-8") != text.rstrip() + "\n":
                    raise
    finally:
        tmp.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--cwd", type=Path, default=Path.cwd())
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("path")
    search = sub.add_parser("search")
    search.add_argument("query")
    remember = sub.add_parser("remember")
    remember.add_argument("title")
    remember.add_argument("text")
    args = parser.parse_args()
    home = args.home.resolve()
    folder = brain_dir(home, project_root(args.cwd, home))
    if args.command == "path":
        print(folder)
    elif args.command == "search":
        print(json.dumps(recall(folder, args.query), ensure_ascii=False, indent=2))
    else:
        title = " ".join(args.title.split())
        if not title or not args.text.strip():
            parser.error("title and note must be nonempty")
        filename = f"note-{digest(title + chr(10) + args.text)[:16]}.md"
        path = folder / "Notes" / filename
        save_note(path, f"# {title}\n\n{args.text}")
        print(path)


if __name__ == "__main__":
    main()
