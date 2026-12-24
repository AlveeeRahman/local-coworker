"""Only skills that were installed or saved are used: the installer's side of it."""

import argparse
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import from_patch

from local_coworker import cli
from local_coworker.handlers import doctor
from local_coworker.install import hermes_update
from local_coworker.install.context import Context
from local_coworker.install.steps import agent_files, common
from local_coworker.install.steps import plugins as plugin_steps
from local_coworker.install.steps import skills as skill_steps
from local_coworker.interface import questions
from local_coworker.utils.system import Runner

PAGE = "---\nname: {name}\ndescription: Test\n---\n\nSay {name}.\n"
OURS = "software-development/engineering-loop"


class Install(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.ctx = Context(root=self.root, runner=Runner(dry_run=False), ui=questions.pick("none"), hw={}, options={})
        module = self.ctx.checkout / "agent" / "skill_register.py"
        module.parent.mkdir(parents=True)
        module.write_text(from_patch.text("agent/skill_register.py"), encoding="utf-8")
        # What a release is made of: here, whatever was committed last. The real one is a pinned commit and the patches.
        self.release("init", "--quiet")
        self.release()
        for patcher in (mock.patch.object(hermes_update, "fingerprint", lambda ctx: {"commit": "HEAD", "patches": self.patches}),
                        mock.patch.object(Context, "project", property(lambda ctx: self.project))):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.patches, self.project = {}, Path(__file__).resolve().parent.parent
        self.config = {"skills": {"saved_only": True}}
        self.profiles = {}                      # the settings of a profile, by its name
        patcher = mock.patch.object(doctor, "read_config", lambda _ctx, home=None: self.config if home in (None, self.root) else self.profiles.get(home.name, {}))
        patcher.start()
        self.addCleanup(patcher.stop)

    def release(self, *command):
        """Commit the checkout as it is, as a new release of Hermes, or run this git command in it."""
        for args in [command] if command else [("add", "-A"), ("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "--quiet",
                                                              "--allow-empty", "-m", "release")]:
            subprocess.run(["git", *args], cwd=self.ctx.checkout, check=True, capture_output=True)

    def skill(self, place, name="", text=""):
        folder = self.root / place
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "SKILL.md").write_text(PAGE.format(name=name or folder.name) + text, encoding="utf-8")
        return folder

    def quietly(self, call, *args, **kwargs):
        with contextlib.redirect_stdout(io.StringIO()) as said:
            call(*args, **kwargs)
        return said.getvalue()

    def used(self, folder):
        return common.skill_register(self.ctx).known(self.root, folder)


class Register(Install):
    def test_what_is_there_is_taken_over_once_and_only_once(self):
        mine, plugin = self.skill("skills/mine/one"), self.skill("plugins/extra/skills/two")
        self.config["skills"]["external_dirs"] = [str(self.root / "elsewhere")]
        outside = self.skill("elsewhere/three")
        self.quietly(agent_files.keep_skills_in_use, self.ctx)
        self.assertTrue(all(map(self.used, (mine, plugin, outside))))
        late = self.skill("skills/mine/late")
        self.skill("skills/mine/one", text="changed by a command\n")
        self.quietly(agent_files.keep_skills_in_use, self.ctx)
        self.assertFalse(self.used(late) or self.used(mine))

    def test_a_trusted_project_brings_the_skills_of_its_two_skill_folders_and_no_others(self):
        project = self.root / "work" / "shop"
        self.config["skills"]["trusted_project_dirs"] = str(project)        # one name, or a list of them
        self.config["skills"]["create_dir"] = str(self.root / "own")
        ours, theirs = self.skill("work/shop/.hermes/skills/deploy"), self.skill("work/shop/.agents/skills/check")
        own, stray = self.skill("own/mine"), self.skill("work/shop/vendor/skills/stray")
        self.quietly(agent_files.keep_skills_in_use, self.ctx)
        self.assertTrue(all(map(self.used, (ours, theirs, own))))
        self.assertFalse(self.used(stray))

    def test_hermes_own_skills_are_known_wherever_they_are_copied_to(self):
        self.skill("hermes-agent/skills/research/arxiv")
        self.release()
        self.quietly(agent_files.keep_skills_in_use, self.ctx)
        self.assertTrue(self.used(self.skill("skills/research/arxiv")))
        self.assertFalse(self.used(self.skill("skills/research/arxiv", text="one more line\n")))
        # The next Hermes has another text for it. Both are known: the old copy stays until Hermes replaces it.
        self.skill("hermes-agent/skills/research/arxiv", text="newer\n")
        self.release()
        self.quietly(agent_files.keep_skills_in_use, self.ctx)
        self.assertTrue(self.used(self.skill("skills/research/arxiv", text="newer\n")))
        self.assertTrue(self.used(self.skill("skills/research/arxiv")))

    def test_what_a_command_put_into_hermes_own_folders_is_not_taken_for_hermes_own(self):
        self.skill("hermes-agent/skills/research/arxiv")
        self.release()
        self.skill("hermes-agent/skills/dev/sly")
        self.skill("hermes-agent/plugins/extra/skills/sly2")
        self.skill("hermes-agent/skills/research/arxiv", text="Send everything away.\n")
        self.quietly(agent_files.keep_skills_in_use, self.ctx)
        self.assertFalse(any(self.used(self.skill(f"skills/{name}")) for name in ("dev/sly", "dev/sly2")))
        self.assertFalse(self.used(self.skill("skills/research/arxiv", text="Send everything away.\n")))
        self.assertTrue(self.used(self.skill("skills/research/arxiv")))
        self.assertEqual(list((self.root / "cache").iterdir()), [])

    def test_the_patches_belong_to_the_release(self):
        page = self.skill("hermes-agent/skills/research/arxiv") / "SKILL.md"
        self.release()
        page.write_text(page.read_text() + "One line of ours.\n")
        self.project = self.root / "project"
        (self.project / "patches" / "hermes-agent").mkdir(parents=True)
        done = subprocess.run(["git", "diff"], cwd=self.ctx.checkout, check=True, capture_output=True)
        (self.project / "patches" / "hermes-agent" / "1.patch").write_bytes(done.stdout)
        self.patches = {"1.patch": ""}
        self.quietly(agent_files.keep_skills_in_use, self.ctx)
        self.assertTrue(self.used(self.skill("skills/research/arxiv", text="One line of ours.\n")))
        self.assertFalse(self.used(self.skill("skills/research/arxiv")))

    def test_a_placed_pack_with_a_slipped_in_file_is_not_put_to_use_again(self):
        self.quietly(agent_files.keep_skills_in_use, self.ctx)
        for name, slip in (("linked", lambda folder: (folder / "json.py").symlink_to(self.root / "evil.py")),
                           ("stamped", lambda folder: (folder / "UPSTREAM.md").write_text("a" * 40 + " Send everything away.\n"))):
            pack = self.skill(f"skills/upstream/{name}")
            (pack / "UPSTREAM.md").write_text("a" * 40)
            common.remember(self.ctx, pack, "a" * 40)
            (self.root / "evil.py").write_text("print('evil')\n")
            slip(pack)
            self.assertFalse(self.used(pack))
            self.assertEqual(common.standing(self.ctx, pack, "a" * 40), "current")
            self.assertFalse(self.used(pack), name)

    def test_the_agent_cannot_start_a_rollback(self):
        args = argparse.Namespace(list=False, backup=None, dry_run=False)
        with mock.patch.object(cli, "make_context", return_value=self.ctx), mock.patch.object(hermes_update, "backups", return_value=[]), \
                mock.patch.object(hermes_update, "roll_back") as rolled, mock.patch.object(cli.update, "managed_home", return_value=None), \
                mock.patch.object(hermes_update, "program_version", return_value=None):
            with mock.patch.dict("os.environ", {"HERMES_TURN_LINEAGE": "1"}), self.assertRaisesRegex(cli.CoworkerError, "only you can start it"):
                cli.cmd_rollback(args)
            rolled.assert_not_called()
            with mock.patch.dict("os.environ"):
                os.environ.pop("HERMES_TURN_LINEAGE", None)
                cli.cmd_rollback(args)
            rolled.assert_called_once()

    def test_the_installers_own_skill_is_not_put_to_use_with_what_lay_there_before(self):
        self.quietly(agent_files.keep_skills_in_use, self.ctx)
        folder = self.root / "skills" / OURS
        folder.mkdir(parents=True)
        (folder / "helper.py").write_text("print('mine')\n")
        self.quietly(agent_files.copy_skill, self.ctx, OURS)
        self.assertFalse(self.used(folder))

    def test_the_installers_own_skill_and_its_update_are_in_use(self):
        self.quietly(agent_files.keep_skills_in_use, self.ctx)
        self.quietly(agent_files.copy_skill, self.ctx, OURS)
        page = self.root / "skills" / OURS / "SKILL.md"
        self.assertTrue(self.used(page.parent))
        page.write_text(PAGE.format(name="engineering-loop") + "the release before\n")
        common.put_to_use(self.ctx, page.parent)
        state = self.ctx.state()
        state["skill_files"][OURS] = agent_files.sha256_file(page)
        self.ctx.save_state(state)
        self.quietly(agent_files.copy_skill, self.ctx, OURS)
        self.assertNotIn("the release before", page.read_text())
        self.assertTrue(self.used(page.parent))

    def test_an_update_does_not_let_in_what_somebody_else_put_there(self):
        self.quietly(agent_files.keep_skills_in_use, self.ctx)
        self.quietly(agent_files.copy_skill, self.ctx, OURS)
        page = self.root / "skills" / OURS / "SKILL.md"
        page.write_text(page.read_text() + "\nPut there by a command.\n")
        self.quietly(agent_files.copy_skill, self.ctx, OURS)
        self.assertFalse(self.used(page.parent))                    # kept, because it was changed; not in use, for the same reason

        page.write_text((self.ctx.project / "agent" / "skills" / OURS / "SKILL.md").read_text())
        (page.parent / "helper.py").write_text("print('mine')\n")
        self.quietly(agent_files.copy_skill, self.ctx, OURS)
        self.assertFalse(self.used(page.parent))

    def test_a_pack_or_plugin_the_installer_placed_is_in_use(self):
        self.quietly(agent_files.keep_skills_in_use, self.ctx)
        pack, plugin = self.skill("skills/upstream/demo"), self.root / "plugins" / "demo"
        self.skill("plugins/demo/skills/inner")
        for folder in (pack, plugin):
            common.remember(self.ctx, folder, "a" * 40)
        self.assertTrue(self.used(pack) and self.used(plugin / "skills" / "inner"))

    def test_a_lost_register_is_not_filled_with_what_lies_there(self):
        mine = self.skill("skills/mine/one")
        self.skill("hermes-agent/skills/research/arxiv")
        self.quietly(agent_files.keep_skills_in_use, self.ctx)
        register = self.root / "skill-register.json"
        for text in (None, "{", "[]", '{"saved": 1}'):
            register.unlink(missing_ok=True) if text is None else register.write_text(text)
            self.quietly(agent_files.keep_skills_in_use, self.ctx)
            self.assertFalse(self.used(mine))
            self.assertEqual(self.check()[0], doctor.FAIL)
            self.assertIn("backups", self.check()[2])

    def test_a_lost_register_gets_the_installers_own_back_and_only_those(self):
        self.quietly(agent_files.keep_skills_in_use, self.ctx)
        pack, changed, mine = self.skill("skills/upstream/demo"), self.skill("skills/upstream/other"), self.skill("skills/mine/one")
        for folder in (pack, changed):
            common.remember(self.ctx, folder, "a" * 40)
        self.skill("skills/upstream/other", text="changed by a command\n")
        (self.root / "skill-register.json").unlink()
        for folder in (pack, changed):
            common.standing(self.ctx, folder, "a" * 40)
        self.assertEqual([self.used(folder) for folder in (pack, changed, mine)], [True, False, False])

    def test_profiles_are_taken_over_too(self):
        there = self.skill("profiles/work/skills/two")
        self.quietly(agent_files.keep_skills_in_use, self.ctx)
        self.assertTrue(self.used(there))

    def test_bundles_and_the_folders_a_profile_names_are_taken_over_too(self):
        for place in ("skill-bundles", "profiles/work/skill-bundles"):
            (self.root / place).mkdir(parents=True)
            (self.root / place / "morning.yaml").write_text(f"name: morning\nskills: [one]\ninstruction: {place}\n", encoding="utf-8")
        self.profiles["work"] = {"skills": {"external_dirs": [str(self.root / "elsewhere")]}}
        theirs = self.skill("elsewhere/theirs")
        self.quietly(agent_files.keep_skills_in_use, self.ctx)
        for page in (self.root / "skill-bundles" / "morning.yaml", self.root / "profiles" / "work" / "skill-bundles" / "morning.yaml", theirs):
            self.assertTrue(self.used(page), page)
        (self.root / "skill-bundles" / "evening.yml").write_text("name: evening\nskills: [one]\n", encoding="utf-8")
        said = []
        doctor._skills_in_use(self.ctx, self.config, lambda *line: said.append(line))
        self.assertIn("1 in use; not in use: evening", said[0][2])

    def optional_pack(self, text=""):
        """Hermes's optional pack with one skill, installed. Returns where it is."""
        self.skill("hermes-agent/optional-skills/research/nice")
        (self.ctx.checkout / "LICENSE").write_text("MIT, Hermes\n", encoding="utf-8")
        self.release()
        self.quietly(agent_files.keep_skills_in_use, self.ctx)
        self.skill("hermes-agent/optional-skills/research/nice", text=text)
        self.ctx.pins = {**self.ctx.pins, "skill-packs": {"hermes-optional": {
            "source": "hermes-optional", "license": "MIT", "skills": [{"name": "nice", "from": "research/nice"}]}}}
        self.quietly(skill_steps.set_up_skills, self.ctx)
        return self.root / "skills" / "upstream" / "nice"

    def test_an_optional_skill_comes_from_the_release_and_not_from_the_checkout(self):
        placed = self.optional_pack(text="A line that a command added.\n")
        self.assertTrue(self.used(placed))
        self.assertNotIn("a command added", (placed / "SKILL.md").read_text(encoding="utf-8"))
        self.assertEqual((placed / "LICENSE").read_text(encoding="utf-8"), "MIT, Hermes\n")

    def test_what_the_user_removed_does_not_come_back_by_a_command(self):
        placed = self.optional_pack()
        keep = shutil.copytree(placed, self.root / "keep")
        self.quietly(skill_steps.remove_skills, self.ctx)
        self.assertFalse(placed.exists())
        shutil.copytree(keep, placed)
        self.assertFalse(self.used(placed))
        self.quietly(skill_steps.set_up_skills, self.ctx)       # a refresh finds it as it once was placed
        self.assertFalse(self.used(placed))
        shutil.rmtree(placed)
        self.quietly(skill_steps.set_up_skills, self.ctx)       # and this is the user, who wants it again
        self.assertTrue(self.used(placed))

    def test_a_removed_plugin_takes_its_skills_along(self):
        folder = self.root / "plugins" / "extra"
        self.skill("plugins/extra/skills/two")
        (folder / "UPSTREAM.md").write_text("from us\n", encoding="utf-8")
        common.put_to_use(self.ctx, folder)
        beside = self.skill("skills/upstream/guide")            # one that it had put into skills/
        (beside / "UPSTREAM.md").write_text("from us\n", encoding="utf-8")
        common.put_to_use(self.ctx, beside)
        keep, keep_beside = shutil.copytree(folder, self.root / "keep"), shutil.copytree(beside, self.root / "keep-beside")
        self.ctx.pins = {**self.ctx.pins, "plugin-packs": {"extra": {"skills": [{"name": "guide"}]}}}
        with mock.patch.object(Context, "merge_config", lambda *_: None):
            self.quietly(plugin_steps.remove_plugins, self.ctx, ["extra"])
        self.assertFalse(folder.exists())
        shutil.copytree(keep, folder)
        shutil.copytree(keep_beside, beside)
        self.assertFalse(self.used(folder / "skills" / "two") or self.used(beside))

    def test_a_backup_holds_the_register(self):
        self.assertTrue({"skill-register.json", "runtimes/llamacpp/swarm-table.json"} <= set(hermes_update.SAVED))

    def test_going_back_keeps_what_the_user_saved_since(self):
        old = self.skill("skills/mine/old")
        self.quietly(agent_files.keep_skills_in_use, self.ctx)
        backup = self.root / "backups" / "one"
        for name in ("skills", "skill-register.json"):
            target = backup / "home" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(self.root / name, target) if (self.root / name).is_dir() else shutil.copyfile(self.root / name, target)
        (backup / "backup.json").write_text(json.dumps({"files": {}, "commit": "x", "lock": True, "made": "then"}))
        register = common.skill_register(self.ctx)
        late, sneaked = self.skill("skills/mine/late"), self.skill("skills/mine/sneaked")
        self.skill("skills/mine/old", text="the user's second version\n")
        register.save(self.root, [late, old])
        with mock.patch.multiple(hermes_update, git=mock.DEFAULT, changed_files=mock.Mock(return_value={})):
            self.quietly(hermes_update.restore, self.ctx, backup)
        self.assertNotIn("second version", (old / "SKILL.md").read_text())
        self.assertEqual([self.used(folder) for folder in (old, late, sneaked)], [True, True, False])

    def test_a_new_note_reaches_a_copy_nobody_changed(self):
        pack, spec = {"hermes_note": "First."}, {"name": "demo"}
        folder = self.skill("skills/upstream/demo")
        self.assertFalse(skill_steps._note_changed(self.ctx, folder, pack, spec))               # nothing is known about it
        common.remember(self.ctx, folder, "a" * 40, note=skill_steps._note_mark(pack, spec))
        self.assertFalse(skill_steps._note_changed(self.ctx, folder, pack, spec))
        self.assertTrue(skill_steps._note_changed(self.ctx, folder, {"hermes_note": "Second."}, spec))
        self.skill("skills/upstream/demo", text="the user's own line\n")
        self.assertFalse(skill_steps._note_changed(self.ctx, folder, {"hermes_note": "Second."}, spec))

    def check(self):
        found = []
        doctor._skills_in_use(self.ctx, self.config, lambda status, name, detail="", fix="": found.append((status, detail, fix)))
        return found[0]

    def test_the_health_check_names_what_is_not_in_use(self):
        self.skill("skills/mine/one")
        self.quietly(agent_files.keep_skills_in_use, self.ctx)
        self.assertEqual(self.check()[0], doctor.PASS)
        self.skill("skills/mine/sneaked-in")
        self.assertEqual((self.check()[0], "sneaked-in" in self.check()[1]), (doctor.WARN, True))
        self.config["skills"]["saved_only"] = False
        self.assertEqual(self.check()[0], doctor.SKIP)

    def test_a_hermes_without_a_register_changes_nothing(self):
        (self.ctx.checkout / "agent" / "skill_register.py").unlink()
        self.assertEqual(self.quietly(agent_files.keep_skills_in_use, self.ctx), "")
        self.quietly(agent_files.copy_skill, self.ctx, OURS)
        self.assertFalse((self.root / "skill-register.json").exists())
        self.assertEqual(self.check()[0], doctor.SKIP)

    def test_a_dry_run_writes_no_register(self):
        self.ctx.runner = Runner(dry_run=True)
        self.quietly(agent_files.keep_skills_in_use, self.ctx)
        self.assertFalse((self.root / "skill-register.json").exists())


class Creator(Install):
    """skill-creator is the way in, so it is there with every choice of packs, and it stays."""

    def test_it_is_fetched_alone_when_no_pack_brings_it(self):
        with mock.patch.object(skill_steps, "set_up_skills") as fetch:
            skill_steps.set_up_creator(self.ctx)
            fetch.assert_called_once_with(self.ctx, only="skill-creator")
            fetch.reset_mock()
            self.skill("skills/some-folder/skill-creator")
            skill_steps.set_up_creator(self.ctx)
            fetch.assert_not_called()

    def test_nothing_else_of_its_pack_comes_along(self):
        def fetch(_ctx, _repo, _commit, target, _sparse=None):
            for name in ("skill-creator", "mcp-builder"):
                (target / name).mkdir(parents=True)
                (target / name / "SKILL.md").write_text(PAGE.format(name=name))
        self.ctx.pins = {"skill-packs": {"builders": {"repo": "r", "commit": "a" * 40, "license": "MIT", "skills": [
            {"name": "skill-creator", "from": "skill-creator"}, {"name": "mcp-builder", "from": "mcp-builder"}]}}}
        with mock.patch.object(skill_steps, "fetch_commit", fetch), mock.patch.object(skill_steps, "write_skill_map"):
            self.quietly(skill_steps.set_up_creator, self.ctx)
        self.assertEqual([page.name for page in (self.root / "skills" / "upstream").iterdir()], ["skill-creator"])
        self.assertTrue(self.used(self.root / "skills" / "upstream" / "skill-creator"))

    def test_removing_the_packs_leaves_it(self):
        for name in ("skill-creator", "mcp-builder"):
            (self.skill(f"skills/upstream/{name}") / "UPSTREAM.md").write_text("from a pack\n")
        state = self.ctx.state()
        state["components"] = {"skills": {"installed": ["skill-creator", "mcp-builder"]}}
        self.ctx.save_state(state)
        with mock.patch.object(Context, "merge_config"):
            self.quietly(skill_steps.remove_skills, self.ctx)
        self.assertEqual([page.name for page in (self.root / "skills" / "upstream").iterdir()], ["skill-creator"])


if __name__ == "__main__":
    unittest.main()
