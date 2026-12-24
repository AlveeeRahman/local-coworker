"""An automatic record of each chat in the project's Obsidian folder.

Nothing here asks a model anything: the record is made from what was said and which files were
changed, so it costs no GPU time and cannot invent. It is written after one long request or two
short ones, before the conversation is compacted, and when the chat ends. After a compaction the
agent gets the record back, and a new chat can carry on from it with ``/brain continue``.

A note is rebuilt from ``Sessions/.log/<chat>.jsonl`` each time, so a chat resumed tomorrow goes on
in the same note. Text you add under ``## My notes`` stays; the rest is written again by each save.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

LONG_REQUEST = 400          # characters; about seventy words
SAVE_EVERY = 2              # one long request counts as two short ones
KEEP_REQUEST, KEEP_ANSWER, KEEP_WORKER = 2000, 1500, 400
NOTE_BYTES = 60_000
MINE = "My notes"
WRITES = {"write_file", "patch", "edit_file", "create_file"}
_PATCHED = re.compile(r"^\*\*\* (?:Add|Update|Delete) File: (.+)$", re.MULTILINE)


def clip(text: str, limit: int) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else text[: limit - 2].rstrip() + " …"


def _calls(messages: list) -> list[tuple[str, dict]]:
    found = []
    for message in messages:
        for call in (message.get("tool_calls") or []) if isinstance(message, dict) else []:
            function = call.get("function") or {} if isinstance(call, dict) else {}
            try:
                args = json.loads(function.get("arguments") or "{}")
            except (TypeError, ValueError):
                continue
            if isinstance(args, dict):
                found.append((str(function.get("name") or ""), args))
    return found


def last_turn(messages: list) -> list:
    """The messages since the last request."""
    for index in range(len(messages) - 1, -1, -1):
        if isinstance(messages[index], dict) and messages[index].get("role") == "user":
            return messages[index:]
    return messages


def changed_files(messages: list) -> list[str]:
    files: list[str] = []
    for name, args in _calls(messages):
        if name in WRITES:
            files += [str(args[key]) for key in ("path", "file_path") if args.get(key)]
            files += _PATCHED.findall(str(args.get("patch") or ""))
    return list(dict.fromkeys(files))[:30]


def open_tasks(messages: list) -> list[str] | None:
    """What is still open on the agent's task list, or None when this turn did not touch the list."""
    for message in reversed(messages):
        if not isinstance(message, dict) or message.get("role") != "tool":
            continue
        try:
            items = json.loads(message.get("content") or "")["todos"]
            return [clip(str(item["content"]), 200) for item in items if item.get("status") in ("pending", "in_progress")]
        except (TypeError, ValueError, KeyError):
            continue
    return None


class Record:
    """One chat's log. ``clean`` removes secrets and returns None for a topic that must not be kept."""

    def __init__(self, folder: Path, chat: str, clean, save):
        self.folder, self.chat, self.clean, self.save_note = folder / "Sessions", chat, clean, save
        safe = re.sub(r"[^\w-]+", "-", chat)[:80] or "chat"
        self.log = self.folder / ".log" / f"{safe}.jsonl"
        self.turns: list[dict] = []
        self.weight = 0
        self.open: dict | None = None
        try:
            lines = self.log.read_text(encoding="utf-8").splitlines()
        except OSError:
            lines = []
        for line in lines:
            try:
                turn = json.loads(line)
            except ValueError:
                continue
            if isinstance(turn, dict) and turn.get("asked"):
                self.turns.append(turn)
        self.written = len(self.turns)

    def ask(self, text: str) -> None:
        """A request came in."""
        self.close()
        cleaned = self.clean(clip(text, KEEP_REQUEST))
        if cleaned:
            self.open = {"at": time.strftime("%Y-%m-%d %H:%M"), "asked": cleaned, "answer": "", "files": [], "workers": []}
            self.weight += SAVE_EVERY if len(text) >= LONG_REQUEST else 1

    def worker(self, task: str, result: str) -> None:
        if self.open is not None and (line := self.clean(f"{clip(task, 200)} → {clip(result, KEEP_WORKER)}")):
            self.open["workers"].append(line)

    def answer(self, text: str, messages: list) -> None:
        if self.open is None:
            return
        recent = last_turn(messages)
        self.open["answer"] = self.clean(clip(text, KEEP_ANSWER)) or ""
        self.open["files"] = [path for path in changed_files(recent) if self.clean(path)]
        tasks = open_tasks(recent)
        if tasks is not None:
            self.open["tasks"] = [task for task in tasks if self.clean(task)]
        self.close()

    def close(self) -> None:
        """The current request is over, with or without an answer."""
        if self.open is not None:
            self.turns.append(self.open)
            self.open = None

    def due(self) -> bool:
        return self.weight >= SAVE_EVERY

    # ---- writing -----------------------------------------------------------
    @property
    def note(self) -> Path:
        """``2026-12-22 1905 fix the parser.md``: found again by its first request."""
        first = self.turns[0]
        words = re.sub(r"[^\w -]+", " ", first["asked"].splitlines()[0])
        title = " ".join(words.split())[:60].strip() or "chat"
        return self.folder / f"{first['at'].replace(':', '')} {title}.md"

    def flush(self) -> Path | None:
        """Write what is new. A request still being answered is included as such."""
        turns = self.turns + ([self.open] if self.open else [])
        if not turns:
            return None
        if len(self.turns) > self.written:
            self.log.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with open(self.log, "a", encoding="utf-8") as handle:
                handle.writelines(json.dumps(turn, ensure_ascii=False) + "\n" for turn in self.turns[self.written:])
            self.log.chmod(0o600)
            self.written = len(self.turns)
        self.turns, kept = turns, self.turns
        try:
            path = self.note
            mine = section(path.read_text(encoding="utf-8", errors="replace"), MINE) if path.is_file() else ""
            self.save_note(path, self.render(mine), replace=True)
        finally:
            self.turns = kept
        self.weight = 0
        return path

    def standing(self) -> str:
        """Where things stand, in a few lines."""
        last = self.turns[-1]
        files = list(dict.fromkeys(path for turn in self.turns for path in turn.get("files") or []))
        tasks = next((turn["tasks"] for turn in reversed(self.turns) if "tasks" in turn), [])
        lines = [f"**Last request:** {clip(last['asked'], 600)}", "",
                 f"**Last answer:** {clip(last.get('answer') or '(not answered yet)', 900)}"]
        if tasks:
            lines += ["", "**Still open:**", *[f"- {task}" for task in tasks[:15]]]
        if files:
            lines += ["", "**Files changed in this chat:**", *[f"- `{path}`" for path in files[-25:]]]
        return "\n".join(lines)

    def requests(self, limit: int = 300) -> str:
        return "\n".join(f"{number}. {clip(' '.join(turn['asked'].split()), limit)}"
                         for number, turn in enumerate(self.turns, 1))

    def render(self, mine: str = "") -> str:
        first, last = self.turns[0], self.turns[-1]
        head = "\n".join(["---", f"chat: {self.chat}", f"started: {first['at']}", f"updated: {last['at']}",
                          f"requests: {len(self.turns)}", "tags: [coworker-session]", "---", "",
                          "# " + clip(" ".join(first["asked"].split()), 80), "",
                          "Written automatically. The project's files are the truth; this is the way back in.", "",
                          f"## {MINE}", "", mine, "",
                          "## Where it stands", "", self.standing(), "", "## Requests", ""])
        requests = self.requests()
        if len(requests.encode()) > NOTE_BYTES // 3:            # a very long chat: the newest ones matter
            requests = "(earlier requests left out)\n" + requests.encode()[-NOTE_BYTES // 3:].decode(errors="ignore")
        room = NOTE_BYTES - len((head + requests).encode()) - 200
        log: list[str] = []
        for number, turn in reversed(list(enumerate(self.turns, 1))):
            block = [f"### {number}. {turn['at']}", "", turn["asked"], "",
                     turn.get("answer") or "(stopped before an answer)"]
            if turn.get("workers"):
                block += ["", "Workers:", *[f"- {line}" for line in turn["workers"]]]
            if turn.get("files"):
                block += ["", "Changed: " + ", ".join(f"`{path}`" for path in turn["files"])]
            text = "\n".join(block)
            room -= len(text.encode()) + 2
            if room < 0:
                log.append("(older entries are in the chat history: /resume)")
                break
            log.append(text)
        return head + requests + "\n\n## Log, newest first\n\n" + "\n\n".join(log)

    def after_compaction(self, limit: int = 6000) -> str:
        """What the agent is given once its conversation was shortened."""
        requests = self.requests(200)
        return (self.standing() + "\n\n**Everything asked so far:**\n"
                + (requests if len(requests) <= limit else "…" + requests[-limit:]))


def newest(folder: Path) -> list[Path]:
    """The project's chat notes, newest first."""
    try:
        notes = [path for path in (folder / "Sessions").glob("*.md") if path.is_file() and not path.is_symlink()]
        return sorted(notes, key=lambda path: path.stat().st_mtime, reverse=True)
    except OSError:
        return []


def section(text: str, heading: str) -> str:
    found = re.search(rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)", text, re.DOTALL | re.MULTILINE)
    return found.group(1).strip() if found else ""
