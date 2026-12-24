"""The Hermes adapter with stand-ins for Hermes: it is loaded twice, and both copies must work as one."""

import importlib.util
import sys
import tempfile
import types
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent


def stand_ins(home: Path) -> dict:
    def module(name, **values):
        made = types.ModuleType(name)
        vars(made).update(values)
        return made
    return {
        "agent": module("agent"), "tools": module("tools"),
        "agent.memory_provider": module("agent.memory_provider", MemoryProvider=type("MemoryProvider", (), {}),
                                        is_trivial_prompt=lambda text: len(text) < 4),
        "agent.redact": module("agent.redact", redact_sensitive_text=lambda text, force=False: text),
        "agent.runtime_cwd": module("agent.runtime_cwd", resolve_agent_cwd=lambda: home / "work"),
        "session_rules": module("session_rules"),
        "session_rules.turns": module("session_rules.turns", describe_skill_invocation=lambda text, separator=" — ": (
            "/playwright" + separator + text.rpartition("REQUEST: ")[2] if text.startswith("[SKILL]") else None)),
        "hermes_constants": module("hermes_constants", get_hermes_home=lambda: home),
        "tools.terminal_tool": module("tools.terminal_tool", get_session_cwd=lambda task: None)}


class Context:
    """What a plugin gets. ``Collector`` is what the same file gets as the memory provider."""

    def __init__(self):
        self.hooks, self.commands, self.provider, self.sent = {}, {}, None, []

    def register_hook(self, name, call):
        self.hooks[name] = call

    def register_memory_provider(self, provider):
        self.provider = provider

    def register_command(self, name, call, about="", args_hint="", over_skill=False):
        self.commands[name] = call


class Plugin(Context):
    def get_config(self, key, default=None):
        return default

    def inject_message(self, text, session_key=None):
        self.sent.append(text)
        return True


class Adapter(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()
        (self.home / "work").mkdir()
        before = dict(sys.modules)
        self.addCleanup(lambda: (sys.modules.clear(), sys.modules.update(before)))
        sys.modules.pop("_project_brain_shared", None)
        sys.modules.update(stand_ins(self.home))
        self.plugin, self.collector = Plugin(), Context()
        self.load("brain_as_plugin").register(self.plugin)
        self.load("brain_as_provider").register(self.collector)

    def load(self, name):
        spec = importlib.util.spec_from_file_location(name, HERE / "__init__.py", submodule_search_locations=[str(HERE)])
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        return module

    def turn(self, text, answer="done", chat="c1", first=False):
        given = self.plugin.hooks["pre_llm_call"](user_message=text, session_id=chat, platform="tui", is_first_turn=first)
        self.plugin.hooks["post_llm_call"](session_id=chat, assistant_response=answer, platform="tui")
        return (given or {}).get("context", "")

    def notes(self):
        return sorted(self.home.glob("ObsidianVault/Projects/*/Sessions/*.md"))

    def test_only_the_plugin_copy_answers_commands(self):
        self.assertEqual(sorted(self.plugin.commands), ["brain", "obsidian", "vault"])
        self.assertEqual(self.collector.commands, {})
        self.assertIn("not saved yet", self.plugin.commands["brain"]("", session_id="c1"))

    def test_two_short_requests_or_one_long_one_save(self):
        self.turn("rename the parser", first=True)
        self.assertEqual(self.notes(), [])
        self.turn("add a test")
        self.assertEqual(len(self.notes()), 1)
        self.turn("x" * 500, chat="c2")
        self.assertEqual(len(self.notes()), 2)

    def test_a_skill_command_is_recorded_as_it_was_typed(self):
        """The whole skill text is long, so it also counted as a long request, and named the note."""
        self.turn("[SKILL] " + "steps " * 200 + "REQUEST: find the release date", first=True)
        self.assertEqual(self.notes(), [])
        self.turn("add a test")
        self.assertIn("playwright find the release date", self.notes()[0].name)
        self.assertNotIn("steps steps", self.notes()[0].read_text())

    def test_compaction_saves_what_the_other_copy_recorded_and_brings_it_back(self):
        self.turn("rename the parser to reader", first=True)
        self.collector.provider.initialize("c1", platform="tui", hermes_home=str(self.home))
        self.collector.provider.on_pre_compress([])
        self.assertEqual(len(self.notes()), 1)
        self.collector.provider.on_session_switch("c1b", parent_session_id="c1", reason="compression")
        self.assertIn("rename the parser to reader", self.turn("go on please", chat="c1b"))
        self.assertEqual(len(self.notes()), 1)

    def test_compaction_by_hand_keeps_the_same_chat(self):
        self.turn("rename the parser to reader", first=True)
        self.collector.provider.initialize("c1", platform="tui", hermes_home=str(self.home))
        self.collector.provider.on_pre_compress([])
        self.assertIn("rename the parser to reader", self.turn("go on please"))
        self.assertNotIn("just compacted", self.turn("and again please"))

    def test_free_text_goes_to_the_agent(self):
        self.assertEqual(self.plugin.commands["vault"]("write up today", session_id="c1"), "")
        self.assertIn("write up today", self.plugin.sent[0])


if __name__ == "__main__":
    unittest.main()
