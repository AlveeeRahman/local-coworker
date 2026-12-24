"""Updating Hermes: a backup first, a check after, and everything back when the check fails.

A small git repository stands in for Hermes, and ``examine`` for Hermes's own report about itself.
"""

import json
import os
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from local_coworker.handlers.errors import CoworkerError
from local_coworker.install import hermes_update, migrate
from local_coworker.install.context import Context
from local_coworker.utils.system import Runner

GIT = {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null", "GIT_AUTHOR_NAME": "t", "GIT_COMMITTER_NAME": "t",
       "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_EMAIL": "t@example.invalid"}


class Project(Context):
    """A context whose patches come from a folder of the test."""
    folder: Path = Path()

    @property
    def project(self) -> Path:
        return self.folder


class UpdateHermes(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        base = Path(folder.name).resolve()
        for patcher in (mock.patch.dict(os.environ, GIT), mock.patch.object(hermes_update, "say", lambda *_: None),
                        mock.patch.object(hermes_update, "warn", lambda *_: None),
                        mock.patch.object(hermes_update, "step", lambda *_: None),
                        mock.patch("local_coworker.install.steps.common.say", lambda *_: None)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.root, self.patches = base / "root", base / "project" / "patches" / "hermes-agent"
        self.checkout = self.root / "hermes-agent"
        self.checkout.mkdir(parents=True)
        self.patches.mkdir(parents=True)
        self.git("init", "-q")
        (self.checkout / "app.py").write_text("one\ntwo\nthree\n")
        (self.checkout / ".gitignore").write_text(".install_method\n")
        self.old = self.commit("old")
        (self.checkout / "app.py").write_text("one\ntwo\nthree\nfour\n")
        self.new = self.commit("new")
        self.git("checkout", "-q", "--detach", self.old)
        self.patch("a.patch", "one\nTWO\nthree\n", {"extra.py": "ours 1\n"})
        self.patch("b.patch", "one\nTWO!\nthree\nfour\n", {"extra.py": "ours 2\n", "more.py": "x\n"}, base=self.new)
        self.git("checkout", "-q", "--force", "--detach", self.old)
        (self.root / "config.yaml").write_text("mine: 1\n")
        (self.root / "SOUL.md").write_text("my words\n")
        (self.root / "skills" / "mine").mkdir(parents=True)
        (self.root / "skills" / "mine" / "SKILL.md").write_text("my skill\n")
        (self.root / "bin").mkdir()
        (self.root / "bin" / "tool").symlink_to("../skills/mine/SKILL.md")
        (self.root / "bin" / "dangling").symlink_to("/nowhere/at/all")
        self.chats(self.root / "state.db", 35, 3)
        self.ctx = Project(self.root, Runner(), None, {}, {}, {"hermes-agent": self.pin(self.old, "a.patch")})
        self.ctx.folder = base / "project"
        self.report = {"skills": ["mine"], "plugins": ["p"], "models": ["m"], "settings": ["mine"], "chats": 3, "errors": []}
        self.reports: list = []
        patcher = mock.patch.object(hermes_update, "examine", lambda _ctx: self.reports.pop(0) if self.reports else self.report)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.finished: list = []
        patcher = mock.patch.object(hermes_update, "finish", lambda _ctx, pin: self.finished.append(pin["commit"]))
        patcher.start()
        self.addCleanup(patcher.stop)
        hermes_update.put_in_place(self.ctx)

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.checkout), *args], check=True, capture_output=True, text=True).stdout

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)
        return self.git("rev-parse", "HEAD").strip()

    def patch(self, name, app, new, base=None):
        self.git("checkout", "-q", "--force", "--detach", base or self.old)
        (self.checkout / "app.py").write_text(app)
        for file, text in new.items():
            (self.checkout / file).write_text(text)
        self.git("add", "-A")
        (self.patches / name).write_text(self.git("diff", "--cached"))
        self.git("reset", "-q", "--hard")

    @staticmethod
    def pin(commit, *patches):
        return {"commit": commit, "version": "1", "patches": list(patches), "installer_url": "", "installer_sha256": ""}

    @staticmethod
    def chats(path, schema, count):
        path.unlink(missing_ok=True)
        with closing(sqlite3.connect(path)) as db:
            db.execute("CREATE TABLE schema_version (version)")
            db.execute("INSERT INTO schema_version VALUES (?)", (schema,))
            db.execute("CREATE TABLE sessions (id)")
            db.executemany("INSERT INTO sessions VALUES (?)", [(n,) for n in range(count)])
            db.commit()

    def count(self):
        with closing(sqlite3.connect(self.root / "state.db")) as db:
            return db.execute("SELECT count(*) FROM sessions").fetchone()[0]

    def tree(self):
        return {str(path.relative_to(self.root)): os.readlink(path) if path.is_symlink() else path.read_bytes()
                for path in sorted(self.root.rglob("*")) if (path.is_file() or path.is_symlink())
                and ".git/" not in str(path) and "backups" not in path.parts}

    def update(self, extra=lambda: None):
        self.ctx.pins = {"hermes-agent": self.pin(self.new, "b.patch")}

        def change():
            hermes_update.put_in_place(self.ctx)
            extra()
        return hermes_update.updated(self.ctx, change)

    def test_the_new_version_and_its_changed_patch_replace_the_old_ones(self):
        self.assertTrue(hermes_update.patched(self.ctx))
        folder = self.update()
        self.assertEqual((self.checkout / "app.py").read_text(), "one\nTWO!\nthree\nfour\n")
        self.assertEqual((self.checkout / "extra.py").read_text(), "ours 2\n")
        self.assertTrue(hermes_update.patched(self.ctx))
        self.assertEqual(self.finished, [self.new])
        self.assertEqual((self.checkout / ".install_method").read_text(), "local-coworker\n")
        self.assertEqual(self.ctx.state()["components"]["hermes"]["created"], ["extra.py", "more.py"])
        self.assertEqual(json.loads((folder / "backup.json").read_text())["commit"], self.old)
        self.assertEqual(self.git("stash", "list"), "")

    def test_a_changed_patch_on_the_same_version_is_replaced_too(self):
        self.patch("c.patch", "one\nTWO again\nthree\n", {"extra.py": "ours 3\n"})
        self.git("checkout", "-q", "--force", "--detach", self.old)
        hermes_update.move(self.ctx)
        self.ctx.pins = {"hermes-agent": self.pin(self.old, "c.patch")}
        self.assertFalse(hermes_update.patched(self.ctx))
        hermes_update.updated(self.ctx, lambda: hermes_update.put_in_place(self.ctx))
        self.assertEqual((self.checkout / "extra.py").read_text(), "ours 3\n")
        self.assertEqual(self.finished, [])     # the packages belong to the version, which did not change

    def test_a_failed_check_puts_every_file_back(self):
        before = self.tree()
        self.reports = [self.report, {**self.report, "skills": [], "errors": ["chats: broken"]}]

        def spoil():
            (self.root / "config.yaml").write_text("theirs: 1\n")
            (self.root / "SOUL.md").write_text("their words\n")
            (self.root / "skills" / "mine" / "SKILL.md").write_text("their skill\n")
            (self.root / "skills" / "new" / "deep").mkdir(parents=True)
            (self.root / "skills" / "new" / "deep" / "SKILL.md").write_text("added\n")
            (self.root / "bin" / "tool").unlink()
            (self.root / "bin" / "tool").symlink_to("elsewhere")
        with self.assertRaises(CoworkerError) as caught:
            self.update(spoil)
        self.assertIn("skills missing afterwards: mine", str(caught.exception))
        self.assertIn("chats: broken", str(caught.exception))
        self.assertIn("Nothing was changed", str(caught.exception))
        self.assertEqual(self.tree(), before)
        self.assertEqual(self.git("rev-parse", "HEAD").strip(), self.old)
        self.assertFalse((self.root / "skills" / "new").exists())

    def test_going_back_later_keeps_what_the_user_added_since(self):
        def add():
            (self.root / "skills" / "shipped").mkdir()
            (self.root / "skills" / "shipped" / "SKILL.md").write_text("came with the update\n")
        self.update(add)
        (self.root / "skills" / "written-since").mkdir()
        (self.root / "skills" / "written-since" / "SKILL.md").write_text("mine\n")
        hermes_update.roll_back(self.ctx)
        self.assertFalse((self.root / "skills" / "shipped").exists())
        self.assertTrue((self.root / "skills" / "written-since" / "SKILL.md").is_file())

    def test_a_patch_that_does_not_apply_puts_everything_back(self):
        before = self.tree()
        (self.patches / "b.patch").write_text((self.patches / "b.patch").read_text().replace("-two", "-something else"))
        with self.assertRaises(CoworkerError):
            self.update()
        self.assertEqual(self.tree(), before)

    def test_an_interrupted_update_is_undone_as_well(self):
        before = self.tree()

        def interrupt():
            raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self.update(interrupt)
        self.assertEqual(self.tree(), before)

    def test_chats_written_since_are_kept_unless_the_older_hermes_cannot_read_them(self):
        self.update()
        self.chats(self.root / "state.db", 35, 5)
        hermes_update.roll_back(self.ctx)
        self.assertEqual(self.count(), 5)
        self.assertEqual(self.git("rev-parse", "HEAD").strip(), self.old)
        self.update()
        self.chats(self.root / "state.db", 36, 9)
        hermes_update.roll_back(self.ctx, hermes_update.backups(self.ctx)[0])
        self.assertEqual(self.count(), 5)
        self.assertTrue((self.root / "state.db.newer-hermes").is_file())

    def test_the_newest_chats_are_in_the_file_that_is_kept(self):
        """The chat is open during the rollback, so what was said last is still in the file ending in -wal."""
        folder = self.update()
        self.chats(self.root / "state.db", 36, 3)
        with closing(sqlite3.connect(self.root / "state.db")) as chat:
            chat.execute("PRAGMA journal_mode=WAL")
            chat.execute("PRAGMA wal_autocheckpoint=0")
            chat.execute("INSERT INTO sessions VALUES (99)")
            chat.commit()
            self.assertTrue((self.root / "state.db-wal").stat().st_size)
            hermes_update.roll_back(self.ctx, folder)
            self.assertEqual(self.count(), 3)
            with closing(sqlite3.connect(self.root / "state.db.newer-hermes")) as newer:
                self.assertIn((99,), newer.execute("SELECT id FROM sessions").fetchall())
        # A second time does not write over the first.
        self.chats(self.root / "state.db", 36, 5)
        hermes_update.restore(self.ctx, folder)
        self.assertEqual(len([path for path in self.root.glob("state.db.newer-hermes*") if not path.name.endswith(("-wal", "-shm"))]), 2)

    def test_what_was_broken_before_does_not_stop_an_update(self):
        broken = dict(self.report, errors=["plugin mine: ImportError at 0x1", "commands: old"])
        self.reports = [broken, dict(self.report, errors=["plugin mine: ImportError at 0x2", "commands: old"])]
        self.update()
        self.assertIn("four", (self.checkout / "app.py").read_text())
        lost = hermes_update.lost
        self.assertEqual(lost(broken, dict(self.report, errors=["plugin other: gone"])), ["plugin other: gone"])
        dead = {"errors": ["Hermes did not start: x"]}
        self.assertTrue(lost(dead, dead), "an update that leaves a dead Hermes is never kept")

    def test_a_skill_that_was_replaced_on_purpose_is_not_missed(self):
        """1.0.x installed `desktop-control`; 1.5 takes it out. That once undid every update from 1.0.x."""
        before = dict(self.report, skills=["desktop-control", "mine"])
        self.assertEqual(hermes_update.lost(before, dict(self.report, skills=["deskdive", "mine", "playwright"])), [])
        self.assertIn("mine", hermes_update.lost(before, dict(self.report, skills=["deskdive"]))[0])

    def test_every_setting_is_checked_except_the_ones_removed_on_purpose(self):
        before = dict(self.report, settings=["mcp_servers.mine.command", "delegation.model", "delegation.backends.x.y", "voice"])
        after = dict(self.report, settings=["mcp_servers", "voice.on"])
        problems = hermes_update.lost(before, after, {"delegation.model", "delegation.backends"})
        self.assertEqual(problems, ["settings missing afterwards: mcp_servers.mine.command"])

    def test_everything_an_update_may_touch_is_in_the_backup(self):
        """A linked skills folder, a linked SOUL.md, and a plugin and a check that the failed update added."""
        dotfiles = self.root.parent / "dotfiles"
        (dotfiles / "skills" / "linked").mkdir(parents=True)
        (dotfiles / "skills" / "linked" / "SKILL.md").write_text("linked skill\n")
        (dotfiles / "SOUL.md").write_text("linked words\n")
        import shutil
        shutil.rmtree(self.root / "skills")
        (self.root / "SOUL.md").unlink()
        (self.root / "skills").symlink_to("../dotfiles/skills")
        (self.root / "SOUL.md").symlink_to("../dotfiles/SOUL.md")
        (self.root / "plugins" / "theirs").mkdir(parents=True)
        (self.root / "plugins" / "theirs" / "plugin.yaml").write_text("name: theirs\n")
        before = self.tree()

        def extra():
            (self.root / "skills" / "linked" / "SKILL.md").write_text("changed\n")
            (self.root / "SOUL.md").unlink()
            (self.root / "SOUL.md").write_text("no longer a link\n")
            (dotfiles / "SOUL.md").write_text("changed\n")
            (self.root / "plugins" / "theirs" / "plugin.yaml").write_text("changed\n")
            for name in ("plugins/new/plugin.yaml", "checks/new.py", "skills/new/SKILL.md"):
                (self.root / name).parent.mkdir(parents=True, exist_ok=True)
                (self.root / name).write_text("new\n")
            raise CoworkerError("no")
        with self.assertRaises(CoworkerError):
            self.update(extra)
        self.assertEqual(self.tree(), before)
        self.assertEqual((dotfiles / "SOUL.md").read_text(), "linked words\n")
        self.assertEqual((dotfiles / "skills" / "linked" / "SKILL.md").read_text(), "linked skill\n")
        self.assertFalse((dotfiles / "skills" / "new").exists())

    def test_a_closed_window_and_a_request_to_stop_undo_it_too(self):
        for number in (signal.SIGHUP, signal.SIGTERM):
            before, usual = self.tree(), signal.getsignal(number)

            def stop(number=number):
                (self.root / "config.yaml").write_text("theirs: 1\n")
                (self.root / "skills" / "new").mkdir()
                (self.root / "skills" / "new" / "SKILL.md").write_text("added\n")
                os.kill(os.getpid(), number)
                time.sleep(5)
            with mock.patch("os.dup2"), self.assertRaises(KeyboardInterrupt):      # the test's own output stays open
                self.update(stop)
            self.assertEqual(self.tree(), before)
            self.assertFalse((self.root / "skills" / "new").exists())
            self.assertIs(signal.getsignal(number), usual)

    def test_going_back_is_not_stopped_by_what_was_broken_before(self):
        self.reports, self.report = [], dict(self.report, errors=["plugin mine: ImportError"])
        self.update()
        hermes_update.roll_back(self.ctx)
        self.report = dict(self.report, errors=["Hermes did not start: x"])
        with self.assertRaises(CoworkerError):
            hermes_update.roll_back(self.ctx)

    def test_an_undone_update_leaves_the_names_the_earlier_version_looks_for(self):
        (self.root / "kit-state.json").write_text('{"components": {"overlay": {}}}')
        (self.root / "install-state.json").unlink(missing_ok=True)

        def change():
            migrate.run(self.ctx)
            self.assertFalse((self.root / "kit-state.json").exists())
            raise CoworkerError("no network")
        with self.assertRaisesRegex(CoworkerError, "no network"):
            hermes_update.updated(self.ctx, change)
        self.assertTrue((self.root / "kit-state.json").exists())
        self.assertFalse((self.root / "install-state.json").exists())

    def test_ctrl_c_does_not_stop_the_way_back(self):
        real, pressed = hermes_update.restore, []

        def restore(*args):
            os.kill(os.getpid(), signal.SIGINT)
            pressed.append(True)
            return real(*args)
        before = self.tree()
        with mock.patch.object(hermes_update, "restore", restore), self.assertRaises(CoworkerError) as stopped:
            self.update(lambda: (_ for _ in ()).throw(CoworkerError("no")))
        self.assertTrue(pressed)
        self.assertIn("Nothing was changed", str(stopped.exception))
        self.assertEqual(self.tree(), before)
        with self.assertRaises(KeyboardInterrupt):         # and afterwards it works as always
            os.kill(os.getpid(), signal.SIGINT)
            signal.sigtimedwait([], 1)

    def test_what_the_user_put_into_the_checkout_survives(self):
        (self.checkout / "notes.txt").write_text("mine\n")
        self.update()
        self.assertEqual((self.checkout / "notes.txt").read_text(), "mine\n")

    def test_old_backups_go_and_other_folders_stay(self):
        (self.root / "backups" / "before-1.5").mkdir(parents=True)
        for number in range(5):
            made = self.root / "backups" / f"update-20260101-00000{number}"
            made.mkdir()
            (made / "backup.json").write_text("{}")
        hermes_update.prune(self.ctx)
        self.assertEqual(sorted(path.name for path in (self.root / "backups").iterdir()),
                         ["before-1.5", *(f"update-20260101-00000{number}" for number in (2, 3, 4))])

    def test_a_dry_run_changes_nothing(self):
        before = self.tree()
        self.ctx.runner = Runner(dry_run=True)
        with mock.patch("local_coworker.utils.system.say", lambda *_: None):
            self.update()
        self.assertEqual(self.tree(), before)
        self.assertFalse((self.root / "backups").exists())


if __name__ == "__main__":
    unittest.main()
