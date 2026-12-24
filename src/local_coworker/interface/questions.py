"""Questions for the person installing. Three backends behind one interface.

- ``Dialog``: full-screen boxes drawn by whiptail, when it is installed and a terminal is attached.
- ``Plain``: numbered prompts on the terminal.
- ``Answers``: no questions; values come from a file, defaults fill the rest.

Prompts read the terminal device, not stdin, so ``curl ... | bash`` still works.
"""

from __future__ import annotations

import os
import subprocess

from ..handlers.errors import Cancelled, CoworkerError
from ..utils.system import which


class _Terminal:
    """The controlling terminal, read and written through separate handles.

    A terminal cannot be opened ``r+`` in text mode: it is not seekable.
    """

    def __init__(self):
        # Both stay open for as long as the program asks questions.
        self._in = open("/dev/tty", encoding="utf-8", errors="replace")  # noqa: SIM115
        self._out = open("/dev/tty", "w", encoding="utf-8", errors="replace")  # noqa: SIM115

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

    # The step list and busy line only exist on screen. Every front end accepts the calls.
    def plan(self, names):
        pass

    def section(self, name):
        pass

    def status(self, text):
        print(text, flush=True)

    def close(self):
        pass

    def _get(self, key, default):
        return self.values.get(key, default)

    def info(self, title, text):
        print(f"\n{title}\n{text}", flush=True)

    def confirm(self, key, question, default=True, detail=""):
        value = self._get(key, default)
        if not isinstance(value, bool):
            raise CoworkerError(f"the answer for '{key}' must be true or false, not {value!r}")
        return value

    def text(self, key, question, default="", detail=""):
        value = self._get(key, default)
        if not isinstance(value, str):
            raise CoworkerError(f"the answer for '{key}' must be text, not {value!r}")
        return value

    def secret(self, key, question, detail=""):
        return str(self._get(key, ""))

    def choose(self, key, question, options, default=None, detail=""):
        value = self._get(key, default if default is not None else options[0][0])
        if isinstance(value, int) and not isinstance(value, bool):
            value = str(value)          # "context_window": 131072 means the choice "131072"
        if value not in [tag for tag, _ in options]:
            raise CoworkerError(f"answer '{value}' for {key} is not one of: {', '.join(tag for tag, _ in options)}")
        return value

    def checklist(self, key, question, options, detail=""):
        """``options``: (tag, label, on). Returns the chosen tags."""
        value = self._get(key, None)
        if value is None:
            return [tag for tag, _, on in options if on]
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            raise CoworkerError(f"the answer for '{key}' must be a list of names, for example [\"a\", \"b\"]")
        known = [tag for tag, _, _ in options]
        unknown = [tag for tag in value if tag not in known]
        if unknown:
            raise CoworkerError(f"answers for {key} name unknown choices: {', '.join(unknown)}")
        return list(value)


class Plain:
    """Numbered prompts. Enter takes the default shown in brackets."""

    interactive = True

    def __init__(self):
        self.tty = _tty()
        if self.tty is None:
            raise CoworkerError("no terminal to ask questions on. Use --answers FILE or --yes.")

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

    def plan(self, names):
        self._sections = list(names)

    def section(self, name):
        names = getattr(self, "_sections", [])
        if name in names and not isinstance(self, Dialog):
            self._show(f"\n== {names.index(name) + 1}/{len(names)}  {name} ==")

    def status(self, text):
        self._show(text)

    def close(self):
        pass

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
            raise CoworkerError("whiptail is not installed")

    def _box(self, args: list[str]) -> tuple[int, str]:
        # whiptail draws on the terminal and writes the answer to stderr.
        tty = os.open("/dev/tty", os.O_RDWR)
        try:
            done = subprocess.run([self.binary, "--title", self.title, "--backtitle",
                                   "Local Coworker installer   (Tab moves, Space selects, Esc goes back)",
                                   *args], stdin=tty, stdout=tty, stderr=subprocess.PIPE, text=True, check=False)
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
            args += [tag, self._label(label, self.WIDTH - 10)]
        code, value = self._box(args)
        if code != 0:
            raise Cancelled("cancelled")
        return value

    @staticmethod
    def _label(text: str, room: int) -> str:
        """A label whiptail cannot mistake for one of its own options."""
        from ..utils.system import safe_text
        text = safe_text(text, room)
        return " " + text if text.startswith("-") else text

    def checklist(self, key, question, options, detail=""):
        body = f"{question}\n\n{detail}" if detail else question
        rows = min(len(options), 14)
        args = ["--notags", "--separate-output", "--checklist", body,
                str(self._height(body, 8 + rows)), str(self.WIDTH), str(rows)]
        for tag, label, on in options:
            args += [tag, self._label(label, self.WIDTH - 12), "ON" if on else "OFF"]
        code, value = self._box(args)
        if code != 0:
            raise Cancelled("cancelled")
        return [line for line in value.splitlines() if line]


def pick(mode: str = "auto", answers: dict | None = None):
    """``mode``: auto, tui, dialog, plain or none.

    auto: the full-screen interface on a real terminal, then whiptail boxes,
    then plain prompts, then no questions at all.
    """
    if mode == "none" or (answers is not None and mode == "auto"):
        return Answers(answers)
    if mode in ("auto", "tui") and os.environ.get("TERM", "dumb") != "dumb":
        try:
            from .full_screen import Tui
            return Tui()
        except Exception as error:
            if mode == "tui":
                raise CoworkerError(f"the full-screen interface is not available: {error}") from error
    if mode in ("auto", "dialog") and which("whiptail") and os.environ.get("TERM", "dumb") != "dumb":
        try:
            return Dialog()
        except CoworkerError:
            if mode == "dialog":
                raise
    try:
        return Plain()
    except CoworkerError:
        if mode == "plain":
            raise
        return Answers(answers or {})


class Remembering:
    """Wraps a front end so that going through the questions again starts from the last answers.

    Secrets are never remembered here; the caller keeps the keys it was given.
    """

    def __init__(self, inner):
        self.inner = inner
        self.last: dict = {}

    @property
    def interactive(self):
        return self.inner.interactive

    def confirm(self, key, question, default=True, detail=""):
        self.last[key] = self.inner.confirm(key, question, self.last.get(key, default), detail)
        return self.last[key]

    def text(self, key, question, default="", detail=""):
        self.last[key] = self.inner.text(key, question, self.last.get(key) or default, detail)
        return self.last[key]

    def choose(self, key, question, options, default=None, detail=""):
        self.last[key] = self.inner.choose(key, question, options, self.last.get(key, default), detail)
        return self.last[key]

    def checklist(self, key, question, options, detail=""):
        if key in self.last:
            options = [(tag, label, tag in self.last[key]) for tag, label, _ in options]
        self.last[key] = self.inner.checklist(key, question, options, detail)
        return self.last[key]

    def __getattr__(self, name):
        return getattr(self.inner, name)


class Lazy:
    """A front end that is only started when the first question is asked.

    Commands such as ``local-coworker list`` never ask anything, and must not take over the screen.
    """

    def __init__(self, mode: str = "auto", answers: dict | None = None):
        self._mode, self._answers, self._real = mode, answers, None
        self.interactive = mode != "none" and answers is None and _tty_available()

    def _start(self):
        if self._real is None:
            self._real = pick(self._mode, self._answers)
        return self._real

    def close(self):
        if self._real is not None:
            self._real.close()

    def __getattr__(self, name):
        return getattr(self._start(), name)


def _tty_available() -> bool:
    try:
        os.close(os.open("/dev/tty", os.O_RDWR))
        return True
    except OSError:
        return False
