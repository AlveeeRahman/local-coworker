"""Turn raw speech-recognition text into typed text.

A recogniser returns what was said. Voice typing needs what the person meant to
type: tidy spacing and capitals, their own spellings for names the recogniser
gets wrong, and optionally spoken commands such as "new line".

Standard library only, so it can be imported by any transcriber and tested alone.

Personal dictionary: one rule per line in ``$HERMES_HOME/voice-dictionary.txt``::

    # heard => written
    hermes agent => Hermes Agent
    desk dive => DeskDive

Matching ignores case and only replaces whole words.
"""

from __future__ import annotations

import re
from pathlib import Path

# Spoken commands, longest first so "new paragraph" wins over "new".
COMMANDS = (
    ("new paragraph", "\n\n"), ("new line", "\n"),
    ("question mark", "?"), ("exclamation mark", "!"), ("exclamation point", "!"),
    ("full stop", "."), ("semicolon", ";"), ("colon", ":"), ("comma", ","), ("period", "."),
    ("open parenthesis", "("), ("close parenthesis", ")"),
)
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\x1b]")


def load_dictionary(path: Path) -> list[tuple[re.Pattern, str]]:
    rules = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return rules
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=>" not in line:
            continue
        heard, written = (part.strip() for part in line.split("=>", 1))
        if heard and written and len(heard) <= 200 and len(written) <= 200:
            words = r"\s+".join(re.escape(word) for word in heard.split())
            rules.append((re.compile(rf"(?<![\w']){words}(?![\w'])", re.IGNORECASE), written))
    # Longer phrases first, so "hermes agent" is replaced before "hermes".
    rules.sort(key=lambda rule: -len(rule[0].pattern))
    return rules


def apply_commands(text: str) -> str:
    for spoken, written in COMMANDS:
        words = r"\s+".join(re.escape(word) for word in spoken.split())
        # A command may be followed by punctuation the recogniser added on its own.
        text = re.sub(rf"[ \t]*(?<![\w']){words}(?![\w'])[.,]?[ \t]*", lambda _m, w=written: w + (" " if w.strip() else ""),
                      text, flags=re.IGNORECASE)
    return text


def tidy(text: str) -> str:
    """Spacing and capitals. Line breaks made by commands are kept."""
    text = _CONTROL.sub("", text)
    lines = []
    for line in text.split("\n"):
        line = re.sub(r"[ \t]+", " ", line).strip()
        line = re.sub(r"\s+([,.;:!?)])", r"\1", line)          # no space before closing punctuation
        line = re.sub(r"([(])\s+", r"\1", line)                 # none after an opening bracket
        line = re.sub(r"([,;:!?])(?=[^\s\d)\"'])", r"\1 ", line)  # one after punctuation
        line = re.sub(r"\bi\b(?!')", "I", line)
        line = re.sub(r"\bi'(m|ll|ve|d)\b", lambda m: "I'" + m.group(1), line)
        line = re.sub(r"(^|[.!?]\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), line)
        lines.append(line)
    return "\n".join(lines).strip(" \t")


def process(text: str, dictionary: list[tuple[re.Pattern, str]] | None = None, commands: bool = False) -> str:
    """Raw transcript in, typed text out."""
    if commands:
        text = apply_commands(text)
    text = tidy(text)
    for pattern, written in dictionary or []:
        text = pattern.sub(lambda _m, w=written: w, text)
    return text
