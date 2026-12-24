"""What Hermes finds in this install, as one line of JSON. Run by Hermes's own Python: hermes-check.py CHECKOUT

It reads only. Chats are counted in a copy of the database, because opening the real one with a newer
Hermes would change how it is stored.
"""

import json
import os
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path


def leaves(settings, path=""):
    """The dotted name of every setting that has a value. An empty group is one too."""
    if not isinstance(settings, dict) or not settings:
        return [path] if path else []
    return [name for key, value in settings.items() for name in leaves(value, f"{path}.{key}" if path else str(key))]


def main() -> int:
    sys.path.insert(0, sys.argv[1])
    os.environ.setdefault("HERMES_QUIET", "1")
    # Without this, a plugin that loads Hermes's start-up module restarts this script in the middle, and
    # Hermes may fetch packages. A check does neither.
    os.environ["HERMES_DISABLE_LAZY_INSTALLS"] = "1"
    home, found, errors = Path(os.environ["HERMES_HOME"]), {}, []

    def look(name, work):
        try:
            found[name] = work()
        except Exception as error:  # noqa: BLE001 - every part is reported, whatever breaks in it
            errors.append(f"{name}: {type(error).__name__}: {error}")

    def version():
        import hermes_cli
        return hermes_cli.__version__

    def settings():
        from hermes_cli.config import load_config, read_raw_config
        load_config()
        return sorted(leaves(read_raw_config()))

    def commands():
        from hermes_cli import commands as registry
        try:
            from hermes_cli.command_switch import turned_off_commands
            off = sorted(turned_off_commands())
        except ImportError:            # the Hermes of an earlier Local Coworker, looked at after going back
            off = []
        listed = {name.lstrip("/") for name in registry.build_commands()}
        if wrong := sorted(set(off) & listed):
            raise RuntimeError("turned off but still listed: " + ", ".join(wrong))
        found["turned_off"] = off
        return sorted(listed)

    def loaded_plugins():
        from hermes_cli.plugins import discover_plugins, get_plugin_commands, get_plugin_manager
        discover_plugins()
        found["plugin_commands"] = sorted(get_plugin_commands() or {})
        rows = get_plugin_manager().list_plugins()
        for row in rows:
            if row.get("enabled") and row.get("error"):
                errors.append(f"plugin {row.get('name')}: {row['error']}")
        return sorted(str(row.get("name")) for row in rows if row.get("enabled"))

    def skills():
        from agent.skill_commands import get_interactive_skill_commands
        from tools.skills_tool import find_all_skills
        named = {info.get("name"): key for key, info in get_interactive_skill_commands().items()}
        every = sorted({skill["name"] for skill in find_all_skills()})
        found["skill_commands"] = named
        found["skills_without_command"] = [name for name in every if name not in named]
        return every

    def chats():
        source = home / "state.db"
        if not source.is_file():
            return 0
        with tempfile.TemporaryDirectory() as folder:
            copy = Path(folder) / "state.db"
            with closing(sqlite3.connect(f"file:{source}?mode=ro", uri=True, timeout=30)) as old, \
                    closing(sqlite3.connect(copy)) as new:
                old.backup(new)
            from hermes_state import SessionDB
            db = SessionDB(db_path=copy)
            try:
                return db.session_count()
            finally:
                db.close()

    def models():
        path = home / "runtimes" / "llamacpp" / "launch-profiles.json"
        return sorted(json.loads(path.read_text(encoding="utf-8")).get("models") or {}) if path.is_file() else []

    def without_tools():
        """The installed models that get no tools in a chat, each with what the chat says about it."""
        from hermes_cli.local_runtime.bootstrap import staged_models
        from hermes_cli.local_runtime.gguf import model_id_from_stem
        try:
            from hermes_cli.local_runtime.capabilities import tools_off_notice
        except ImportError:
            return {}
        said = {name: tools_off_notice(name) for name in {model_id_from_stem(path.stem) for path in staged_models()}}
        return {name: text for name, text in sorted(said.items()) if text}

    def update_lock():
        from hermes_cli.update_contract import evaluate_update_admission
        refusal = evaluate_update_admission(Path(sys.argv[1]))
        return refusal.message if refusal else ""

    for name, work in (("version", version), ("settings", settings), ("plugins", loaded_plugins), ("commands", commands),
                       ("skills", skills), ("chats", chats), ("models", models), ("without_tools", without_tools),
                       ("update_lock", update_lock)):
        look(name, work)
    print(json.dumps({**found, "errors": errors}, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
