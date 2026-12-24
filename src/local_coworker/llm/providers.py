"""Cloud model providers: optional, and only when the user supplies a key.

Keys go into ``$HERMES_HOME/.env`` with mode 600, which is where Hermes reads
them. They are never written to config.yaml, a log, or Local Coworker's own files.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from ..handlers.errors import CoworkerError

PROVIDERS = [
    {"id": "anthropic", "name": "Anthropic (Claude)", "env": "ANTHROPIC_API_KEY", "prefix": "sk-ant-",
     "where": "https://console.anthropic.com/settings/keys", "example_model": "anthropic/claude-sonnet-4.6"},
    {"id": "openai", "name": "OpenAI", "env": "OPENAI_API_KEY", "prefix": "sk-",
     "where": "https://platform.openai.com/api-keys", "example_model": ""},
    {"id": "openrouter", "name": "OpenRouter (many models, one key)", "env": "OPENROUTER_API_KEY", "prefix": "sk-or-",
     "where": "https://openrouter.ai/keys", "example_model": ""},
    {"id": "google", "name": "Google Gemini", "env": "GEMINI_API_KEY", "prefix": "",
     "where": "https://aistudio.google.com/apikey", "example_model": ""},
    {"id": "huggingface", "name": "Hugging Face token (for gated model downloads)", "env": "HF_TOKEN", "prefix": "hf_",
     "where": "https://huggingface.co/settings/tokens", "example_model": ""},
]
_NAME = re.compile(r"^[A-Z][A-Z0-9_]*$")


def provider(pid: str) -> dict:
    for item in PROVIDERS:
        if item["id"] == pid:
            return item
    raise CoworkerError(f"unknown provider '{pid}'")


def check_key(item: dict, key: str) -> str | None:
    """A reason the key looks wrong, or None. Shape only: nothing is sent anywhere."""
    if not key:
        return "empty"
    if any(ch.isspace() for ch in key):
        return "contains a space or line break"
    if re.search(r"replace|your[-_ ]?key|example|xxxx|<.*>", key, re.IGNORECASE):
        return "is a placeholder, not a key"
    if len(key) < 12:
        return "too short to be a key"
    if item["prefix"] and not key.startswith(item["prefix"]):
        return f"does not start with {item['prefix']}"
    return None


def read_env(path: Path) -> dict:
    values = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            name, _, value = stripped.partition("=")
            values[name.strip()] = value.strip().strip("\"'")
    return values


def set_env(path: Path, updates: dict, dry_run: bool = False) -> list[str]:
    """Set variables in a dotenv file, keeping every other line. Returns the names written."""
    for name, value in updates.items():
        if not _NAME.match(name):
            raise CoworkerError(f"'{name}' is not a valid variable name")
        if "\n" in str(value):
            raise CoworkerError(f"{name}: value contains a line break")
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    remaining = dict(updates)
    out = []
    for line in lines:
        name = line.split("=", 1)[0].strip().lstrip("#").strip()
        if "=" in line and name in remaining and not line.lstrip().startswith("#"):
            out.append(f"{name}={remaining.pop(name)}")
        else:
            out.append(line)
    for name, value in remaining.items():
        out.append(f"{name}={value}")
    if dry_run:
        return list(updates)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp-download")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write("\n".join(out) + "\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    return list(updates)
