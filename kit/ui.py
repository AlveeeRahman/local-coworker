"""Questions for the person installing. Three backends behind one interface.

- ``Dialog``: full-screen boxes drawn by whiptail, when it is installed and a terminal is attached.
- ``Plain``: numbered prompts on the terminal.
- ``Answers``: no questions; values come from a file, defaults fill the rest.

Prompts read the terminal device, not stdin, so ``curl ... | bash`` still works.
"""

from __future__ import annotations

import os
import subprocess
import sys

from .util import KitError, which


class Cancelled(KitError):
    pass


class _Terminal:
    """The controlling terminal, read and written through separate handles.

    A terminal cannot be opened ``r+`` in text mode: it is not seekable.
    """

    def __init__(self):
        self._in = open("/dev/tty", "r", encoding="utf-8", errors="replace")
        self._out = open("/dev/tty", "w", encoding="utf-8", errors="replace")

    def write(self, text: str) -> None:
        self._out.write(text)

    def flush(self) -> None:
        self._out.flush()

    def readline(self) -> str:
        return self._in.readline()

    def fileno(self) -> int:
        return self._in.fileno()


def _tty():
    try:
        return _Terminal()
    except OSError:
        return None


class Answers:
    """Non-interactive. ``values`` maps question keys to answers."""

    interactive = False

    def __init__(self, values: dict | None = None):
        self.values = values or {}

    def _get(self, key, default):
        return self.values.get(key, default)

    def info(self, title, text):
        print(f"\n{title}\n{text}", flush=True)

    def confirm(self, key, question, default=True, detail=""):
        return bool(self._get(key, default))

    def text(self, key, question, default="", detail=""):
        return str(self._get(key, default))

    def secret(self, key, question, detail=""):
        return str(self._get(key, ""))

    def choose(self, key, question, options, default=None, detail=""):
        value = self._get(key, default if default is not None else options[0][0])
        if value not in [tag for tag, _ in options]:
            raise KitError(f"answer '{value}' for {key} is not one of: {', '.join(tag for tag, _ in options)}")
        return value

    def checklist(self, key, question, options, detail=""):
        """``options``: (tag, label, on). Returns the chosen tags."""
        value = self._get(key, None)
        if value is None:
            return [tag for tag, _, on in options if on]
        known = [tag for tag, _, _ in options]
        unknown = [tag for tag in value if tag not in known]
        if unknown:
            raise KitError(f"answers for {key} name unknown choices: {', '.join(unknown)}")
        return list(value)


class Plain:
    """Numbered prompts. Enter takes the default shown in brackets."""

    interactive = True

    def __init__(self):
        self.tty = _tty()
        if self.tty is None:
            raise KitError("no terminal to ask questions on. Use --answers FILE or --yes.")

    def _ask(self, prompt: str) -> str:
        self.tty.write(prompt)
        self.tty.flush()
        line = self.tty.readline()
        if line == "":
            raise Cancelled("input closed")
        return line.strip()

    def _show(self, text: str) -> None:
        self.tty.write(text + "\n")
        self.tty.flush()

    def info(self, title, text):
        self._show(f"\n{title}\n{'-' * len(title)}\n{text}")

    def confirm(self, key, question, default=True, detail=""):
        if detail:
            self._show("\n" + detail)
        while True:
            reply = self._ask(f"{question} [{'Y/n' if default else 'y/N'}] ").lower()
            if not reply:
                return default
            if reply in ("y", "yes"):
                return True
            if reply in ("n", "no"):
                return False

    def text(self, key, question, default="", detail=""):
        if detail:
            self._show("\n" + detail)
        reply = self._ask(f"{question} [{default}] " if default else f"{question} ")
        return reply or default

    def secret(self, key, question, detail=""):
        if detail:
            self._show("\n" + detail)
        import termios
        fd = self.tty.fileno()
        old = termios.tcgetattr(fd)
        new = termios.tcgetattr(fd)
        new[3] &= ~termios.ECHO
        try:
            termios.tcsetattr(fd, termios.TCSADRAIN, new)
            reply = self._ask(f"{question} (hidden, Enter to skip) ")
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)
            self._show("")
        return reply

    def choose(self, key, question, options, default=None, detail=""):
        if detail:
            self._show("\n" + detail)
        self._show(f"\n{question}")
        tags = [tag for tag, _ in options]
        default = default if default in tags else tags[0]
        for index, (tag, label) in enumerate(options, 1):
            self._show(f"  {index}. {label}{'  (default)' if tag == default else ''}")
        while True:
            reply = self._ask(f"Choice [{tags.index(default) + 1}] ")
            if not reply:
                return default
            if reply.isdigit() and 1 <= int(reply) <= len(tags):
                return tags[int(reply) - 1]

    def checklist(self, key, question, options, detail=""):
        if detail:
            self._show("\n" + detail)
        self._show(f"\n{question}")
        chosen = {tag for tag, _, on in options if on}
        tags = [tag for tag, _, _ in options]
        while True:
            for index, (tag, label, _) in enumerate(options, 1):
                self._show(f"  {index}. [{'x' if tag in chosen else ' '}] {label}")
            reply = self._ask("Numbers to switch on or off, separated by spaces. Enter to accept: ")
            if not reply:
                return [tag for tag in tags if tag in chosen]
            for part in reply.replace(",", " ").split():
                if part.isdigit() and 1 <= int(part) <= len(tags):
                    chosen ^= {tags[int(part) - 1]}


class Dialog(Plain):
    """whiptail boxes. Falls back to the plain prompt for anything whiptail refuses."""

    WIDTH = 96

    def __init__(self, title: str = "Local Coworker"):
        super().__init__()
        self.title = title
        self.binary = which("whiptail")
        if not self.binary:
            raise KitError("whiptail is not installed")

    def _box(self, args: list[str]) -> tuple[int, str]:
        # whiptail draws on the terminal and writes the answer to stderr.
        tty = os.open("/dev/tty", os.O_RDWR)
        try:
            done = subprocess.run([self.binary, "--title", self.title, "--backtitle",
                                   "Local Coworker installer   (Tab moves, Space selects, Esc goes back)",
                                   *args], stdin=tty, stdout=tty, stderr=subprocess.PIPE, text=True)
        finally:
            os.close(tty)
        if done.returncode == 255 and not done.stderr.strip():
            raise Cancelled("cancelled")
        return done.returncode, done.stderr.strip()

    @staticmethod
    def _height(text: str, extra: int = 8, floor: int = 10, cap: int = 40) -> int:
        lines = sum(1 + len(line) // 90 for line in text.splitlines()) if text else 0
        return max(floor, min(cap, lines + extra))

    def info(self, title, text):
        self._box(["--msgbox", f"{title}\n\n{text}", str(self._height(text, 10)), str(self.WIDTH)])

    def confirm(self, key, question, default=True, detail=""):
        body = f"{question}\n\n{detail}" if detail else question
        args = ["--yesno", body, str(self._height(body)), str(self.WIDTH)]
        if not default:
            args.insert(0, "--defaultno")
        code, _ = self._box(args)
        return code == 0

    def text(self, key, question, default="", detail=""):
        body = f"{question}\n\n{detail}" if detail else question
        code, value = self._box(["--inputbox", body, str(self._height(body)), str(self.WIDTH), default])
        if code != 0:
            raise Cancelled("cancelled")
        return value or default

    def secret(self, key, question, detail=""):
        body = f"{question}\n\n{detail}\n\nLeave empty to skip." if detail else f"{question}\n\nLeave empty to skip."
        code, value = self._box(["--passwordbox", body, str(self._height(body)), str(self.WIDTH)])
        if code != 0:
            return ""
        return value

    def choose(self, key, question, options, default=None, detail=""):
        body = f"{question}\n\n{detail}" if detail else question
        rows = min(len(options), 14)
        args = ["--notags", "--menu", body, str(self._height(body, 8 + rows)), str(self.WIDTH), str(rows)]
        if default:
            args = ["--default-item", default, *args]
        for tag, label in options:
            args += [tag, label[: self.WIDTH - 10]]
        code, value = self._box(args)
        if code != 0:
            raise Cancelled("cancelled")
        return value

    def checklist(self, key, question, options, detail=""):
        body = f"{question}\n\n{detail}" if detail else question
        rows = min(len(options), 14)
        args = ["--notags", "--separate-output", "--checklist", body,
                str(self._height(body, 8 + rows)), str(self.WIDTH), str(rows)]
        for tag, label, on in options:
            args += [tag, label[: self.WIDTH - 12], "ON" if on else "OFF"]
        code, value = self._box(args)
        if code != 0:
            raise Cancelled("cancelled")
        return [line for line in value.splitlines() if line]


def pick(mode: str = "auto", answers: dict | None = None):
    """``mode``: auto, dialog, plain or none."""
    if mode == "none" or answers is not None and mode == "auto" and not sys.stdout.isatty():
        return Answers(answers)
    if mode == "none" or (answers is not None and mode == "auto"):
        return Answers(answers)
    if mode in ("auto", "dialog") and which("whiptail") and os.environ.get("TERM", "dumb") != "dumb":
        try:
            return Dialog()
        except KitError:
            if mode == "dialog":
                raise
    try:
        return Plain()
    except KitError:
        if mode == "plain":
            raise
        return Answers(answers or {})
