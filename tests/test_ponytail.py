"""Ponytail works only in the chats whose user asked for it, and never by itself."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from local_coworker.install.context import Context
from local_coworker.install.steps import common
from local_coworker.interface import questions
from local_coworker.utils.system import PROJECT_ROOT, Runner

PATCH = PROJECT_ROOT / "patches" / "ponytail" / "0001-only-when-asked.patch"


def side(name: str, sign: str) -> str:
    """A file before ("-") or after ("+") the patch, which holds the whole of it."""
    part = PATCH.read_text(encoding="utf-8").split(f"\n+++ b/{name}\n", 1)[1].split("\ndiff --git ", 1)[0]
    return "\n".join(line[1:] for line in part.split("\n")[1:] if line[:1] in (" ", sign)) + "\n"


class OnlyWhenAsked(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        for skill in ("ponytail", "ponytail-review"):
            (self.folder / "skills" / skill).mkdir(parents=True)
            (self.folder / "skills" / skill / "SKILL.md").write_text(f"---\nname: {skill}\n---\nTHE RULES\n")
        (self.folder / "__init__.py").write_text(side("__init__.py", "+"), encoding="utf-8")
        self.start()

    def start(self):
        """The plugin as a freshly started gateway has it. It is one and the same for every chat."""
        spec = importlib.util.spec_from_file_location("ponytail_plugin", self.folder / "__init__.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.hooks, self.commands, self.skills = {}, {}, {}
        ctx = mock.Mock()
        ctx.register_hook = lambda name, call: self.hooks.setdefault(name, call)
        ctx.register_command = lambda name, call, **_: self.commands.setdefault(name, call)
        ctx.register_skill = lambda name, path, about="": self.skills.setdefault(name, about)
        module.register(ctx)

    def turn(self, chat: str, words: str, history: list) -> str:
        """One message of the user. What a plugin adds is kept with it, as Hermes does."""
        added = (self.hooks["pre_llm_call"](session_id=chat, user_message=words, conversation_history=list(history),
                                            platform="cli") or {}).get("context", "")
        history.append({"role": "user", "content": words, "api_content": f"{words}\n\n{added}"} if added
                       else {"role": "user", "content": words})
        return added

    def loads(self, chat: str, name: str = "ponytail:ponytail") -> bool:
        return self.hooks["pre_tool_call"](tool_name="skill_view", args={"name": name}, session_id=chat) is None

    def test_no_chat_gets_it_by_itself(self):
        with mock.patch.dict("os.environ", {"PONYTAIL_DEFAULT_MODE": "full"}):      # set for another program
            for words in ("Fix the bug in app.py", "The simplest solution, please. YAGNI!", "Refactor this repository"):
                self.assertEqual(self.turn(words, words, []), "")
                self.assertFalse(self.loads(words))
                self.assertFalse(self.loads(words, "ponytail:ponytail-review"))
        self.assertIsNone(self.hooks["pre_tool_call"](tool_name="skill_view", args={"name": "docx"}, session_id="a"))
        self.assertIsNone(self.hooks["pre_tool_call"](tool_name="read_file", args={"path": "ponytail.md"}, session_id="a"))

    def test_the_command_switches_on_one_chat_and_no_other(self):
        asked, other = [], []
        self.turn("other", "Hello", other)
        self.assertIn("set to full", self.commands["ponytail"]("", session_id="asked"))
        self.assertIn("mode: full", self.commands["ponytail"]("", session_id="asked"))
        self.assertIn("THE RULES", self.turn("asked", "Fix the bug", asked))
        self.assertEqual(self.turn("asked", "And the next one", asked), "", "once is enough: it stays in the chat")
        self.assertEqual(self.turn("other", "Fix the bug", other), "")
        self.commands["ponytail"]("lite", session_id="other")
        self.assertIn("level: lite", self.turn("other", "Go on", other))
        self.assertEqual(self.turn("asked", "Go on", asked), "", "another chat's level changes nothing here")
        self.commands["ponytail"]("off", session_id="asked")
        self.assertEqual(self.turn("asked", "Go on", asked), "PONYTAIL MODE OFF")
        self.assertEqual(self.turn("asked", "Go on", asked), "")

    def test_it_lasts_as_long_as_the_chat(self):
        chat = []
        self.commands["ponytail"]("ultra", session_id="a")
        self.assertIn("level: ultra", self.turn("a", "Fix it", chat))
        self.start()                                                    # Hermes was started again
        self.assertEqual(self.turn("a", "Go on", chat), "")
        self.commands["ponytail"]("ultra", session_id="a")
        shortened = [{"role": "user", "content": "Summary of the work so far"}]
        self.assertIn("level: ultra", self.turn("a", "Go on", shortened))
        self.assertEqual(self.turn("a", "Stop Ponytail.", shortened), "PONYTAIL MODE OFF")
        self.assertEqual(self.turn("a", "Go on", [{"role": "user", "content": "Summary"}]), "", "it does not come back")

    def test_a_chat_from_before_loses_what_it_never_asked_for(self):
        chat = [{"role": "user", "content": "Hi", "api_content": "Hi\n\nPONYTAIL MODE ACTIVE — level: full\n\nTHE RULES"}]
        self.assertEqual(self.turn("a", "Go on", chat), "PONYTAIL MODE OFF")
        self.assertEqual(self.turn("a", "Go on", chat), "")

    def test_asking_in_words_lets_the_model_load_it(self):
        chat = []
        self.turn("a", "Use ponytail for this: fix the bug", chat)
        self.assertTrue(self.loads("a"))
        self.assertFalse(self.loads("b"))
        self.start()
        self.turn("a", "Go on", chat)
        self.assertTrue(self.loads("a"))
        self.assertTrue(all(about.startswith("Only when asked for by name.") for about in self.skills.values()))

    def test_without_a_chat_it_says_what_to_do(self):
        self.assertIn("Send a message first", self.commands["ponytail"](""))


class PatchedInPlace(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.ctx = Context(root=Path(folder.name), runner=Runner(dry_run=False), ui=questions.pick("none"),
                           hw={}, options={})
        self.plugin = self.ctx.root / "plugins" / "ponytail"
        self.plugin.mkdir(parents=True)
        for name in ("__init__.py", "plugin.yaml"):
            (self.plugin / name).write_text(side(name, "-"), encoding="utf-8")
        self.pin = self.ctx.pins["ponytail"]["commit"]

    def files(self):
        return [(self.plugin / name).read_text(encoding="utf-8") for name in ("__init__.py", "plugin.yaml")]

    def test_a_copy_that_is_there_gets_it_once_and_still_counts_as_ours(self):
        common.remember(self.ctx, self.plugin, self.pin)
        for _ in range(2):
            common.patch_copy(self.ctx, self.plugin, "ponytail")
            self.assertEqual(self.files(), [side("__init__.py", "+"), side("plugin.yaml", "+")])
            self.assertEqual(common.standing(self.ctx, self.plugin, "a newer commit"), "older", "a newer one may replace it")

    def test_inside_a_repository_of_the_user_too(self):
        subprocess.run(["git", "init", "-q", str(self.ctx.root)], check=True)
        common.patch_copy(self.ctx, self.plugin, "ponytail")
        self.assertEqual(self.files()[0], side("__init__.py", "+"))

    def test_what_the_user_changed_stays_and_nothing_stops(self):
        common.remember(self.ctx, self.plugin, self.pin)
        mine = side("__init__.py", "-").replace("def _pre_llm_call(", "def mine(")
        (self.plugin / "__init__.py").write_text(mine, encoding="utf-8")
        with mock.patch.object(common, "warn") as warned:
            common.patch_copy(self.ctx, self.plugin, "ponytail")
        self.assertEqual(self.files(), [mine, side("plugin.yaml", "-")])
        self.assertIn("changed here", warned.call_args.args[0])
        self.assertEqual(common.standing(self.ctx, self.plugin, "a newer commit"), "theirs")
