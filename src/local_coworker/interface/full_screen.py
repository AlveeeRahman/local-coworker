"""Full-screen installer interface, drawn with the standard library's curses.

It needs nothing installed, which is the point: an installer cannot ask for
Node, Rust or a Python package before it has asked its first question. The
same question methods as the other front ends in ``ui.py``, plus ``section``
and ``status`` for the step list and the busy line.

Every string that came from the network or a file is passed through
``safe_text`` before it is drawn.
"""

from __future__ import annotations

import curses
import locale
import os
import sys
import textwrap

from ..handlers.errors import CoworkerError
from ..utils.system import safe_text
from .questions import Cancelled

MIN_ROWS, MIN_COLS = 20, 72
SIDEBAR = 22
ESCAPE, ENTER_KEYS = 27, (10, 13, curses.KEY_ENTER)


class Tui:
    interactive = True

    def __init__(self, title: str = "Local Coworker"):
        if not sys.stdout.isatty():
            raise CoworkerError("the full-screen interface needs a terminal")
        if not sys.stdin.isatty():
            # Started as `curl ... | bash`: the keyboard is the terminal, not stdin.
            try:
                os.dup2(os.open("/dev/tty", os.O_RDONLY), 0)
            except OSError as error:
                raise CoworkerError("no terminal to ask questions on") from error
        locale.setlocale(locale.LC_ALL, "")
        self.title = title
        self.sections: list[str] = []
        self.current = ""
        self.note = ""
        self.screen = None
        os.environ.setdefault("ESCDELAY", "25")
        self.screen = curses.initscr()
        try:
            curses.noecho()
            curses.cbreak()
            self.screen.keypad(True)
            self._colours()
            rows, cols = self.screen.getmaxyx()
            if rows < MIN_ROWS or cols < MIN_COLS:
                raise CoworkerError(f"the terminal is {cols}x{rows}; the full-screen interface needs "
                               f"{MIN_COLS}x{MIN_ROWS}. Enlarge it, or use --ui plain.")
        except Exception:
            self.close()
            raise

    # ------------------------------------------------------------------ plumbing
    def _colours(self) -> None:
        self.accent = self.dim = self.good = curses.A_NORMAL
        try:
            curses.curs_set(0)
            if curses.has_colors():
                curses.start_color()
                curses.use_default_colors()
                curses.init_pair(1, curses.COLOR_CYAN, -1)
                curses.init_pair(2, curses.COLOR_GREEN, -1)
                self.accent, self.good = curses.color_pair(1) | curses.A_BOLD, curses.color_pair(2)
            self.dim = curses.A_DIM
        except curses.error:
            pass

    def close(self) -> None:
        """Give the terminal back. Safe to call twice."""
        if self.screen is not None:
            try:
                self.screen.keypad(False)
                curses.nocbreak()
                curses.echo()
                curses.endwin()
            except curses.error:
                pass
            self.screen = None

    def plan(self, names: list[str]) -> None:
        self.sections = list(names)

    def section(self, name: str) -> None:
        self.current = name
        self.note = ""

    def status(self, text: str) -> None:
        """A line saying what is happening while the interface waits on the network."""
        self.note = safe_text(text.strip(), 200)
        self._frame("Working", self.note)
        self.screen.refresh()

    def _put(self, row: int, col: int, text: str, attr=curses.A_NORMAL, width: int | None = None) -> None:
        rows, cols = self.screen.getmaxyx()
        if row < 0 or row >= rows or col >= cols:
            return
        room = cols - col - 1 if width is None else min(width, cols - col - 1)
        if room <= 0:
            return
        try:
            self.screen.addstr(row, col, safe_text(text, 400)[:room], attr)
        except curses.error:
            pass

    def _frame(self, heading: str, body: str = "") -> tuple[int, int, int]:
        """Draw the header, the step list and the question. Returns (first free row, left column, width)."""
        self.screen.erase()
        rows, cols = self.screen.getmaxyx()
        self._put(0, 1, f" {self.title} installer ", curses.A_REVERSE | curses.A_BOLD)
        if self.current in self.sections:
            place = f"step {self.sections.index(self.current) + 1} of {len(self.sections)}"
            self._put(0, max(1, cols - len(place) - 2), place, self.dim)
        seen = self.sections.index(self.current) if self.current in self.sections else -1
        for index, name in enumerate(self.sections):
            mark, attr = ("✓", self.good) if index < seen else ("▸", self.accent) if index == seen else (" ", self.dim)
            self._put(2 + index, 1, f"{mark} {name}", attr, SIDEBAR - 2)
        for row in range(2, rows - 2):
            self._put(row, SIDEBAR, "│", self.dim)
        left, width = SIDEBAR + 2, max(20, cols - SIDEBAR - 4)
        row = 2
        for line in textwrap.wrap(safe_text(heading, 400), width) or [""]:
            self._put(row, left, line, curses.A_BOLD)
            row += 1
        row += 1
        for paragraph in str(body).split("\n"):
            for line in textwrap.wrap(safe_text(paragraph, 2000), width) or [""]:
                if row >= rows - 6:
                    break
                self._put(row, left, line)
                row += 1
        return row + 1, left, width

    def _keys(self, hint: str) -> None:
        rows, _ = self.screen.getmaxyx()
        self._put(rows - 1, 1, hint + "   Esc cancel", self.dim)

    def _key(self) -> int:
        try:
            key = self.screen.getch()
        except KeyboardInterrupt:
            raise Cancelled("cancelled") from None
        if key == ESCAPE:
            raise Cancelled("cancelled")
        return key

    # ------------------------------------------------------------------ questions
    def info(self, title, text):
        offset = 0
        while True:
            row, left, width = self._frame(title)
            rows, _ = self.screen.getmaxyx()
            lines = [line for paragraph in str(text).split("\n")
                     for line in (textwrap.wrap(safe_text(paragraph, 4000), width) or [""])]
            room = max(1, rows - row - 3)
            offset = max(0, min(offset, max(0, len(lines) - room)))
            for index, line in enumerate(lines[offset:offset + room]):
                self._put(row + index, left, line)
            more = "   ↑↓ scroll" if len(lines) > room else ""
            self._keys("Enter continue" + more)
            key = self._key()
            if key in ENTER_KEYS or key == ord(" "):
                return
            if key in (curses.KEY_DOWN, curses.KEY_NPAGE):
                offset += 1 if key == curses.KEY_DOWN else room
            elif key in (curses.KEY_UP, curses.KEY_PPAGE):
                offset -= 1 if key == curses.KEY_UP else room

    def confirm(self, key, question, default=True, detail=""):
        yes = bool(default)
        while True:
            row, left, _ = self._frame(question, detail)
            self._put(row, left, "  Yes  ", curses.A_REVERSE if yes else curses.A_NORMAL)
            self._put(row, left + 9, "  No  ", curses.A_REVERSE if not yes else curses.A_NORMAL)
            self._keys("←→ choose   Enter accept   y / n")
            pressed = self._key()
            if pressed in ENTER_KEYS:
                return yes
            if pressed in (curses.KEY_LEFT, curses.KEY_RIGHT, ord("\t")):
                yes = not yes
            elif pressed in (ord("y"), ord("Y")):
                return True
            elif pressed in (ord("n"), ord("N")):
                return False

    def _line(self, question, detail, initial: str, hidden: bool) -> str:
        value = list(initial)
        try:
            curses.curs_set(1)
        except curses.error:
            pass
        try:
            while True:
                row, left, width = self._frame(question, detail)
                shown = ("•" * len(value)) if hidden else "".join(value)
                box = max(10, width - 2)
                self._put(row, left, "> " + shown[-(box - 3):], curses.A_BOLD)
                self._keys("Type, then Enter" + ("   leave empty to skip" if hidden else "   Ctrl-U clear"))
                self.screen.move(row, min(left + 2 + len(shown[-(box - 3):]), self.screen.getmaxyx()[1] - 2))
                try:
                    pressed = self.screen.get_wch()
                except KeyboardInterrupt:
                    raise Cancelled("cancelled") from None
                except curses.error:
                    continue
                if pressed in ("\n", "\r") or pressed == curses.KEY_ENTER:
                    return "".join(value)
                if pressed == "\x1b":
                    raise Cancelled("cancelled")
                if pressed in ("\x7f", "\b") or pressed == curses.KEY_BACKSPACE:
                    if value:
                        value.pop()
                elif pressed == "\x15":
                    value.clear()
                elif isinstance(pressed, str) and pressed.isprintable():
                    value.append(pressed)
        finally:
            try:
                curses.curs_set(0)
            except curses.error:
                pass

    def text(self, key, question, default="", detail=""):
        return self._line(question, detail, default, hidden=False).strip() or default

    def secret(self, key, question, detail=""):
        return self._line(question, detail, "", hidden=True).strip()

    def _list(self, question, detail, labels, cursor, marks=None, hint=""):
        """Shared list widget. ``marks`` is a list of booleans for a checklist, None for a single choice."""
        top = 0
        while True:
            row, left, width = self._frame(question, detail)
            rows, _ = self.screen.getmaxyx()
            room = max(3, rows - row - 5)
            top = min(max(top, cursor - room + 1), cursor)
            for offset, label in enumerate(labels[top:top + room]):
                index = top + offset
                prefix = ("[x] " if marks[index] else "[ ] ") if marks is not None else ("(•) " if index == cursor else "( ) ")
                self._put(row + offset, left, prefix + label, curses.A_REVERSE if index == cursor else curses.A_NORMAL, width)
            if len(labels) > room:
                self._put(row + room, left, f"{cursor + 1} of {len(labels)}", self.dim)
            # The whole of the highlighted line, for rows too long to fit.
            for offset, line in enumerate(textwrap.wrap(safe_text(labels[cursor], 600), width)[:2]):
                self._put(rows - 4 + offset, left, line, self.dim)
            self._keys(hint)
            pressed = self._key()
            if pressed in (curses.KEY_UP, ord("k")):
                cursor = (cursor - 1) % len(labels)
            elif pressed in (curses.KEY_DOWN, ord("j")):
                cursor = (cursor + 1) % len(labels)
            elif pressed == curses.KEY_HOME:
                cursor = 0
            elif pressed == curses.KEY_END:
                cursor = len(labels) - 1
            elif pressed == ord(" ") and marks is not None:
                marks[cursor] = not marks[cursor]
            elif pressed in (ord("a"), ord("A")) and marks is not None:
                fill = not all(marks)
                marks[:] = [fill] * len(marks)
            elif pressed in ENTER_KEYS:
                return cursor

    def choose(self, key, question, options, default=None, detail=""):
        tags = [tag for tag, _ in options]
        cursor = tags.index(default) if default in tags else 0
        cursor = self._list(question, detail, [label for _, label in options], cursor,
                            hint="↑↓ move   Enter choose")
        return tags[cursor]

    def checklist(self, key, question, options, detail=""):
        if not options:
            return []
        marks = [bool(on) for _, _, on in options]
        self._list(question, detail, [label for _, label, _ in options], 0, marks,
                   hint="↑↓ move   Space select   a all   Enter accept")
        return [tag for (tag, _, _), on in zip(options, marks) if on]
