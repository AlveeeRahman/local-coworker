"""The automatic chat record: when it saves, what it keeps, and that it survives a compaction."""

import json
import tempfile
import unittest
from pathlib import Path

from brain import SECRET, read_note, recall, save_note
from session_log import LONG_REQUEST, NOTE_BYTES, Record, newest, section


def clean(text):
    return None if "forbidden-topic" in text else SECRET.sub("[removed]", text)


def call(name, **args):
    return {"role": "assistant", "tool_calls": [{"function": {"name": name, "arguments": json.dumps(args)}}]}


class SessionLog(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name).resolve() / "project"
        self.record = self.new()

    def new(self, chat="20261222_1905"):
        return Record(self.folder, chat, clean, save_note)

    def turn(self, asked, answered="Done.", *messages, record=None):
        record = record or self.record
        record.ask(asked)
        record.answer(answered, [{"role": "user", "content": asked}, *messages])

    def test_two_short_requests_or_one_long_one_are_enough(self):
        self.turn("fix the parser")
        self.assertFalse(self.record.due())
        self.turn("now the tests")
        self.assertTrue(self.record.due())
        self.record.flush()
        self.assertFalse(self.record.due())
        self.turn("x" * LONG_REQUEST)
        self.assertTrue(self.record.due())

    def test_the_note_says_where_things_stand(self):
        self.turn("Fix the parser: it drops quotes", "Fixed in parser.py.", call("write_file", path="src/parser.py"),
                  {"role": "tool", "content": json.dumps({"todos": [
                      {"content": "add a test", "status": "pending"}, {"content": "read it", "status": "completed"}]})})
        self.turn("and the docs?", "Next.", call("patch", patch="*** Begin Patch\n*** Update File: docs/a.md\n+x"))
        path = self.record.flush()
        text = path.read_text()
        self.assertRegex(path.name, r"^\d{4}-\d\d-\d\d \d{4} Fix the parser it drops quotes\.md$")
        standing = section(text, "Where it stands")
        for part in ("and the docs?", "Next.", "- add a test", "`src/parser.py`", "`docs/a.md`"):
            self.assertIn(part, standing)
        self.assertNotIn("read it", standing)
        self.assertIn("1. Fix the parser: it drops quotes\n2. and the docs?", section(text, "Requests"))
        self.assertEqual(path.stat().st_mode & 0o077, 0)

    def test_a_resumed_chat_goes_on_in_the_same_note_and_keeps_my_notes(self):
        self.turn("first"), self.turn("second")
        path = self.record.flush()
        path.write_text(path.read_text().replace("## My notes\n", "## My notes\n\nask Sam about this\n"))
        again = self.new()
        self.turn("third", record=again)
        self.assertEqual(again.flush(), path)
        self.assertEqual(section(path.read_text(), "My notes"), "ask Sam about this")
        self.assertIn("3. third", path.read_text())
        self.assertEqual(newest(self.folder), [path])

    def test_a_request_that_was_stopped_is_kept(self):
        self.record.ask("start the long job")
        self.assertIn("(not answered yet)", self.record.flush().read_text())     # saved in the middle of it
        self.record.ask("stop, do this instead")
        self.turn("and this")
        text = self.record.flush().read_text()
        self.assertEqual(text.count("start the long job\n\n(stopped before an answer)"), 1)

    def test_secrets_and_excluded_topics_stay_out(self):
        self.turn("use api_key=abcdef1234567890 for it", "ok, password: hunter2hunter2")
        self.turn("about the forbidden-topic please")
        self.turn("carry on")
        path = self.record.flush()
        for place in (path, self.record.log):
            text = place.read_text()
            for secret in ("abcdef1234567890", "hunter2hunter2", "forbidden-topic"):
                self.assertNotIn(secret, text)
        self.assertTrue(read_note(path))              # recall refuses a note that still holds a secret

    def test_a_very_long_chat_stays_inside_the_size_limit(self):
        for number in range(400):
            self.record.ask(f"request {number} " + "é" * 1500)
            self.record.answer("answer " + "ü" * 1400, [])
        text = self.record.flush().read_text()
        self.assertLess(len(text.encode()), NOTE_BYTES + 1000)
        self.assertIn("request 399", section(text, "Where it stands"))
        self.assertLess(len(self.record.after_compaction()), 9000)

    def test_chats_are_not_recalled_by_themselves(self):
        self.turn("sableflint parser question"), self.turn("more sableflint")
        self.record.flush()
        self.assertEqual(recall(self.folder, "sableflint", chats=False), [])
        self.assertTrue(recall(self.folder, "sableflint"))


if __name__ == "__main__":
    unittest.main()
