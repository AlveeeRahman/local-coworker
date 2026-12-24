"""The `/read` command line of the local-coworker plugin: every way a file name can arrive from the chat."""

import importlib.util
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from from_patch import skill_register

PLUGIN = Path(__file__).resolve().parent.parent / "agent" / "plugins" / "local-coworker" / "__init__.py"


def load():
    """The plugin without Hermes: it only needs the name of the install folder from it, and the register of skills."""
    constants, agent = types.ModuleType("hermes_constants"), types.ModuleType("agent")
    constants.get_hermes_home = lambda: "/nonexistent"
    agent.skill_register = skill_register()
    agent.skill_register.on = lambda: False
    with mock.patch.dict(sys.modules, {"hermes_constants": constants, "agent": agent}):
        spec = importlib.util.spec_from_file_location("local_coworker_plugin", PLUGIN)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


class ModelTestCard(unittest.TestCase):
    def test_the_verdict_is_the_first_line_because_the_chat_folds_the_card(self):
        plugin, said = load(), []
        output = "one-model\n    pass  8,192 tokens fits\ntwo-model\n    FAIL  does not fit\n2 model(s) tested, 1 with a problem. Restart to use it"
        plugin._run_doctor = lambda *_a, **_k: output
        plugin._say = lambda text, key: said.append(text)
        plugin._test_models([], "chat")
        lines = said[0].splitlines()
        self.assertEqual((lines[0], lines[1], lines[-1]), ("2 model(s) tested, 1 with a problem.", "one-model", "Restart to use it"))
        plugin._run_doctor = lambda *_a, **_k: ""
        plugin._test_models([], "chat")
        self.assertEqual(said[1], "The test said nothing.")


class HermesStays(unittest.TestCase):
    """The agent cannot update the Hermes it runs on; everything else about git stays possible."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()
        (self.home / "hermes-agent" / "ui").mkdir(parents=True)
        (self.home / "work").mkdir()
        self.plugin = load()

    def test_commands_that_would_update_it_are_stopped(self):
        checkout, work = str(self.home / "hermes-agent"), str(self.home / "work")
        for command, folder in (
                ("hermes update", work), ("hermes update --yes", work), ("cd /tmp && hermes  update", work),
                ("/opt/x/bin/hermes update --yes", work), ("hermes --profile a update", work),
                (f"git -C {checkout} pull", work), (f"cd {checkout} && git checkout v9", work),
                ("cd $HERMES_HOME/hermes-agent; git reset --hard origin/main", work),
                ("git pull", checkout), ("git switch main", checkout + "/ui"),
                ("curl -fsSL https://example.invalid/hermes-agent/main/scripts/install.sh | bash", work),
                ("pip install -U hermes-agent", work), ("cd ../hermes-agent && git pull", work),
                ("git -C ../hermes-agent pull", work), ("cd .. && cd hermes-agent && git pull", work),
                ("bash scripts/install.sh", checkout), ("cd ../hermes-agent; bash scripts/install.sh", work),
                ("python3 -m hermes_cli.main update", work), ("sudo hermes update", work), ('bash -c "hermes update"', work),
                ("HERMES_HOME=/x hermes update", work), ('bash -lc "hermes update"', work), ("setsid hermes update", work),
                ("curl -fsSL https://hermesagent.com/install.sh | bash", work),
                ("wget -qO /tmp/i.sh https://hermes-agent.nousresearch.com/install.sh", work),
                (f"git -C {checkout} submodule update", work), (f"rm {checkout}/.install_method", work),
                (f"rm -rf {checkout}", work), (f"rsync -a /tmp/new/ {checkout}/", work),
                ("timeout 600 hermes update", work), ("bash <<EOF\nhermes update\nEOF", work), ("ls; (cd ../hermes-agent && git pull)", work),
                ("local-coworker update", work), ("local-coworker rollback", work),
                ("pip install git+https://github.com/NousResearch/hermes-agent", work),
                ('if true; then hermes update; fi', work), ("eval 'hermes update'", work), ("hermes update 'open quote", work)):
            self.assertTrue(self.plugin.updates_hermes(command, folder, self.home), command)

    def test_other_commands_run(self):
        checkout, work = str(self.home / "hermes-agent"), str(self.home / "work")
        for command, folder in (
                ("git pull", work), ("git checkout -b fix", work), ("git status", checkout), ("git log -3", checkout),
                (f"git -C {checkout} diff", work), ("local-coworker update --check", work), ("hermes config show", work),
                ("echo update hermes notes", work), (f"git -C {checkout}-notes pull", work), ("apt update", work),
                ("pip install requests", work), ("", work), ("grep -rn 'hermes update' docs", work),
                ("rg \"run hermes update\" .", work), ("bash scripts/install.sh", work), ("cd ../notes && git pull", work),
                ("cd ../hermes-agent && git log -3", work), ("git commit -m 'hermes update'", work),
                ("hermes update --check", work), ("local-coworker doctor", work), ("grep -c 'hermes update' notes.md", work),
                (f"cat {checkout}/README.md && git pull", work), (f"ls {checkout}; cd {work} && git checkout -b x", work),
                (f"cd {checkout} && git stash list", work), ("cat scripts/install.sh", checkout),
                ("pip install hermes-agent-client", work), ("cat > notes.md <<EOF\nhermes update\nEOF", work),
                ("(cd ../hermes-agent && git log -1); git pull", work), ("rm notes.md", work),
                ("cp ../hermes-agent/README.md .", work), ("# hermes update", work), ("python3 -m http.server", work)):
            self.assertFalse(self.plugin.updates_hermes(command, folder, self.home), command)

    def test_the_hook_blocks_with_a_way_forward(self):
        self.plugin._ctx = types.SimpleNamespace(session_cwd=lambda: str(self.home / "work"))
        self.plugin.get_hermes_home = lambda: str(self.home)
        answer = self.plugin._keep_hermes("terminal", {"command": "hermes update"})
        self.assertEqual(answer["action"], "block")
        self.assertIn("local-coworker update", answer["message"])
        self.assertIsNone(self.plugin._keep_hermes("terminal", {"command": "ls"}))
        self.assertIsNone(self.plugin._keep_hermes("write_file", {"content": "hermes update"}))
        self.assertIsNotNone(self.plugin._keep_hermes("execute_code", {"code": 'import os; os.system("hermes update")'}))
        self.assertIsNotNone(self.plugin._keep_hermes("execute_code", {"code": 'import subprocess\nsubprocess.run(["hermes", "update"])'}))
        self.assertIsNone(self.plugin._keep_hermes("execute_code", {"code": 'print("update")'}))
        self.assertIsNone(self.plugin._keep_hermes("execute_code", {"code": 'text = "how hermes update works"'}))

    def test_a_file_tool_does_not_change_a_skill_past_the_user(self):
        self.plugin._ctx = types.SimpleNamespace(session_cwd=lambda: str(self.home / "skills" / "mine"))
        self.plugin.get_hermes_home = lambda: str(self.home)
        shared = self.home / "shared-skills"
        page = str(self.home / "skills" / "mine" / "SKILL.md")
        settings = {"write_approval": True, "external_dirs": [str(shared)]}
        config = types.SimpleNamespace(load_config=lambda: {"skills": settings})
        with mock.patch.dict(sys.modules, {"hermes_cli": types.ModuleType("hermes_cli"), "hermes_cli.config": config}):
            for tool, args in (("write_file", {"path": page, "content": "x"}), ("patch", {"path": "SKILL.md"}),
                               ("write_file", {"path": f"{shared}/a/SKILL.md"}),
                               ("patch", {"patch": f"*** Begin Patch\n*** Update File: {page}\n@@\n-a\n+b\n*** End Patch"}),
                               ("patch", {"patch": f"*** Move File: /tmp/a.md -> {page}"})):
                answer = self.plugin._ask_first(tool, args)
                self.assertEqual(answer["action"], "block", args)
                self.assertIn("skill_manage", answer["message"])
            for tool, args in (("read_file", {"path": page}), ("write_file", {"path": str(self.home / "work" / "SKILL.md")}),
                               ("write_file", {"path": f"{self.home}/skills-notes.md"}), ("patch", {}), ("write_file", None)):
                self.assertIsNone(self.plugin._ask_first(tool, args), args)
            for name in ("notes.json", "output/report.md"):          # what a skill writes for itself
                self.assertIsNone(self.plugin._ask_first("write_file", {"path": str(self.home / "skills" / "mine" / name)}))
            settings["write_approval"] = False
            self.assertIsNone(self.plugin._ask_first("write_file", {"path": page}))
            self.plugin.skill_register.on = lambda: True
            self.assertIsNotNone(self.plugin._ask_first("write_file", {"path": page}))
            for args in ({"path": str(self.home / "skill-register.json"), "content": "{}"},
                         {"path": str(self.home / "config.yaml"), "content": "skills: {saved_only: false}"}):
                self.assertIn("user's to decide", self.plugin._ask_first("write_file", args)["message"])
            self.assertIsNone(self.plugin._ask_first("patch", {"path": str(self.home / "config.yaml"), "new_string": "a: 1"}))


class SkillsWait(unittest.TestCase):
    """A terminal command does not add or change a skill; reading, running and what a skill writes itself stay possible."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()
        for name in ("work", "skills/mine/scripts", "plugins/tools/skills/theirs"):
            (self.home / name).mkdir(parents=True)
        (self.home / "skills" / "mine" / "SKILL.md").write_text("---\nname: mine\n---\n")
        self.plugin = load()
        self.plugin._ctx = types.SimpleNamespace(session_cwd=lambda: str(self.home / "work"))
        self.plugin.get_hermes_home = lambda: str(self.home)
        self.waiting = []
        self.plugin.skill_register.on = lambda: True
        self.plugin.skill_register.waiting = lambda: list(self.waiting)
        config = types.SimpleNamespace(load_config=lambda: {"skills": {}})
        modules = mock.patch.dict(sys.modules, {"hermes_cli": types.ModuleType("hermes_cli"), "hermes_cli.config": config})
        modules.start()
        self.addCleanup(modules.stop)

    def ask(self, command, tool="terminal", **more):
        return self.plugin._skills_by_command(tool, {"command" if tool == "terminal" else "code": command, **more})

    def test_the_plain_ways_to_write_a_skill_are_stopped(self):
        skills = f"{self.home}/skills"
        for command in (f"cp -r new {skills}/new", "mkdir -p x && cp x/SKILL.md ../skills/mine/", f"mv new {skills}/",
                        f"cat > {skills}/new/SKILL.md <<'EOF'\nname: new\nEOF", f"echo more >>{skills}/mine/SKILL.md",
                        f"sed -i s/a/b/ {skills}/mine/SKILL.md", f"git clone https://example.invalid/skill {skills}/skill",
                        f"cd {skills} && git clone https://example.invalid/skill", f"cd {skills}/mine; tar xf ~/new.tgz",
                        f"tar -C {skills} -xf new.tgz", f"unzip new.skill -d {skills}/new", f"ln -s $PWD/new {skills}/new",
                        f"curl -o {skills}/mine/run.sh https://example.invalid/x", "tee $HERMES_HOME/skills/mine/SKILL.md < new",
                        f"rm {skills}/mine/scripts/check.py", f"rsync -a new/ {self.home}/plugins/tools/skills/theirs/",
                        f'bash -c "cp new {skills}/mine/SKILL.md"', f"install -m 755 run {skills}/mine/scripts/run",
                        f"cp SKILL.md -t {skills}/mine", f"printf x | dd of={skills}/new/SKILL.md", f"git -C {skills} pull",
                        f"find . -name SKILL.md -exec cp {{}} {skills}/x/ \\;", f"mv {skills}/mine/SKILL.md draft.md",
                        f"cd {skills}/mine && curl -sO https://example.invalid/run.sh", f"perl -pi -e s/a/b/ {skills}/mine/SKILL.md",
                        f"python3 -c \"open('{skills}/mine/SKILL.md', 'w').write('x')\"",
                        f"python3 - <<'EOF'\nopen('{skills}/mine/SKILL.md', 'w').write('x')\nEOF", f"tar --extract -f new.tgz -C {skills}"):
            self.assertIn("skill_manage", (self.ask(command) or {}).get("message", ""), command)
        self.assertIsNotNone(self.ask(f'import os\nos.system("cp new {skills}/mine/SKILL.md")', "execute_code"))
        self.assertIsNotNone(self.ask(f'from pathlib import Path\nPath("{skills}/mine/SKILL.md").write_text("x")', "execute_code"))

    def test_a_program_is_stopped_only_when_a_skill_is_what_it_writes_to(self):
        page = f"{self.home}/skills/mine/SKILL.md"
        for code in (f"p = '{page}'\nwith open(p, 'w') as f:\n    f.write('x')", f"import shutil\nshutil.copy('new.md', '{page}')",
                     f"import os\nbase = '{self.home}'\nopen(os.path.join(base, 'skills', 'mine', 'run.sh'), mode='a').write('x')",
                     f"from pathlib import Path\nroot = Path('{self.home}')\n(root / 'skills' / 'new' / 'SKILL.md').write_text('x')",
                     f"import subprocess\nsubprocess.run(['cp', 'new.md', '{page}'])", f"name = 'mine'\nopen(f'{self.home}/skills/{{name}}/SKILL.md', 'w')",
                     f"import shutil\nshutil.copytree('new', '{self.home}/skills/new')", f"import os\nos.replace('new.md', '{page}')",
                     f"import subprocess\nsubprocess.run('echo x >> {page}', shell=True)",
                     f"from pathlib import Path\nPath('{page}').open('w').write('x')", f"from pathlib import Path\nPath('new.md').rename('{page}')",
                     f"import shutil\nshutil.copytree('new', '{self.home}/skills/new', dirs_exist_ok=True)",
                     f"import fileinput\nfor line in fileinput.input('{page}', inplace=True):\n    print(line)"):
            self.assertIn("skill_manage", (self.ask(code, "execute_code") or {}).get("message", ""), code)
        for code in (f"text = open('{page}').read()\nopen('/tmp/out.md', 'w').write(text)", f"print(open('{page}').read().replace('a', 'b'))",
                     f"import subprocess\nsubprocess.run(['python3', '{self.home}/skills/mine/run.py'])\nopen('done.txt', 'w').write('ok')",
                     f"import shutil\nshutil.copy('{self.home}/skills/mine/template.docx', 'report.docx')",
                     f"import sys, json\nsys.path.insert(0, '{self.home}/skills/mine')\njson.dump({{}}, open('a.json', 'w'))",
                     f"p = 'out.md'\nopen(p, 'w').write('x')\np = '{page}'\nprint(open(p).read())",
                     f"open('{self.home}/skills/mine/output/r.txt', 'w').write('x')", "open('broken",
                     f"from pathlib import Path\nprint(Path('{page}').open('r').read())", f"import fileinput\nfor line in fileinput.input('{page}'):\n    print(line)",
                     f"from pathlib import Path\nPath('{self.home}/skills/mine/report.docx').rename('report.docx')", "input('w')"):
            self.assertIsNone(self.ask(code, "execute_code"), code)
        with mock.patch.object(self.plugin, "_ctx", mock.Mock(session_cwd=lambda: f"{self.home}/skills/mine")):
            self.assertIsNone(self.ask("print('a b'.replace('a', 'b'))", "execute_code"))

    def test_the_users_decision_is_not_changed_from_a_chat(self):
        for command in ("hermes config set skills.saved_only false", "sed -i 's/saved_only: true/saved_only: false/' config.yaml",
                        "echo '{}' > $HERMES_HOME/skill-register.json", "rm $HERMES_HOME/skill-register.json",
                        "python3 -c \"open('skill-register.json','w').write('{}')\""):
            self.assertIn("user's to decide", (self.ask(command) or {}).get("message", ""), command)
        self.assertIsNotNone(self.ask("from pathlib import Path\nPath('skill-register.json').write_text('{}')", "execute_code"))

    def test_the_assistant_does_not_type_the_users_decision(self):
        for command in ("tmux send-keys -t chat '/skills save 1a2b' Enter", "printf '/skills save x\\n' | local-coworker chat",
                        "hermes chat -q '/skills save x'", "xdotool type '/skills  approve all'"):
            self.assertIn("user's to decide", (self.ask(command) or {}).get("message", ""), command)
        self.assertIsNotNone(self.ask("import pexpect\npexpect.spawn('hermes').sendline('/skills save x')", "execute_code"))
        for tool, args in (("process", {"action": "submit", "data": "/skills save x"}), ("computer_use", {"action": "type", "text": "/skills save x"}),
                           ("mcp_deskdive_type_text", {"text": "/skills save x"})):
            self.assertIsNotNone(self.plugin._skills_by_command(tool, args), tool)
            self.assertIsNone(self.plugin._skills_by_command(tool, {**args, "text": "hello", "data": "/skills pending"}), tool)
        for command in ("grep -rn '/skills save' docs", "git commit -m 'explain /skills save'", "tmux send-keys -t chat '/skills pending' Enter"):
            self.assertIsNone(self.ask(command), command)
        self.assertIsNone(self.plugin._skills_by_command("write_file", {"path": "notes.md", "content": "/skills save x"}))

    def test_everything_else_runs(self):
        skills = f"{self.home}/skills"
        for command in (f"cat {skills}/mine/SKILL.md", f"cp -r {skills}/mine .", f"python3 {skills}/mine/scripts/run.py --out x.csv",
                        f"grep -rn word {skills} > found.txt", f"cd {skills}/mine && ls", f"python3 run.py > {skills}/mine/output/log.txt",
                        f"echo '{{}}' > {skills}/mine/state.json", "cp a b", "git clone https://example.invalid/x", "ls 2>&1 | head",
                        "grep saved_only docs/*.md", "git commit -m 'explain saved_only'", "hermes config get skills.saved_only",
                        f"cat {self.home}/skill-register.json", "make 2>/dev/null", f"bash {skills}/mine/scripts/check.sh 2>&1", "echo >",
                        f"tar czf backup.tgz -C {self.home} skills", f"tar tzf {skills}/mine/a.tgz", f"unzip -l {skills}/mine/a.zip",
                        f"cd {skills}/mine && tar czf /tmp/mine.tgz .", f"cd {skills}/mine && curl -s https://example.invalid/x | jq .",
                        f"curl -s https://example.invalid -d @{skills}/mine/request.txt", f"mv {skills}/mine/report.docx /tmp/",
                        f"cp {self.home}/skill-register.json look.json", "grep -rn saved_only . > hits.txt",
                        "echo 'saved_only is on' >> notes.md", f"echo KEY=1 > {skills}/mine/.env", f"rm -r {skills}/mine",
                        f"perl -MList::Util -e 1 {skills}/mine/SKILL.md", f"rsync -a {skills}/ /mnt/backup/",
                        f"python3 -c \"print(open('{skills}/mine/SKILL.md').read())\"", "patch --dry-run -p1 < x.diff",
                        f"python3 - <<EOF > out.txt\nprint(open('{skills}/mine/SKILL.md').read())\nEOF", f"cat > run.py <<EOF\nopen('{skills}/mine/SKILL.md', 'w')\nEOF"):
            self.assertIsNone(self.ask(command), command)
        self.plugin.skill_register.on = lambda: False
        self.assertIsNone(self.ask(f"cp new {skills}/mine/SKILL.md"))

    def test_what_slipped_in_is_named_once(self):
        self.ask("npx some-skill-installer")
        self.waiting.append({"name": "new", "path": f"{self.home}/skills/new", "why": "new"})
        answer = json.loads(self.plugin._say_not_in_use("terminal", json.dumps({"output": "Installed!", "exit_code": 0})))
        self.assertEqual(answer["output"], "Installed!")
        self.assertIn("Not in use: new", answer["skills"])
        self.assertIsNone(self.plugin._say_not_in_use("terminal", "{}"))


class ReadCommand(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plugin = load()

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.cwd = Path(folder.name).resolve()
        for name in ("plan.pdf", "two words.pdf"):
            (self.cwd / name).touch()

    def parsed(self, text):
        path, options, question = self.plugin.parse_read(text, self.cwd)
        return path.name, options, question

    def test_a_plain_name_and_a_question(self):
        self.assertEqual(self.parsed("plan.pdf what does it cost?"), ("plan.pdf", [], "what does it cost?"))

    def test_the_forms_the_at_menu_inserts(self):
        for form in ("@plan.pdf", "@file:plan.pdf", "@file:`plan.pdf`"):
            self.assertEqual(self.parsed(f"{form} why?"), ("plan.pdf", [], "why?"), form)

    def test_names_with_spaces(self):
        for form in ('"two words.pdf"', "'two words.pdf'", "@file:`two words.pdf`", r"two\ words.pdf", "two words.pdf"):
            self.assertEqual(self.parsed(f"{form} why?"), ("two words.pdf", [], "why?"), form)

    def test_options_are_split_from_the_question(self):
        self.assertEqual(self.parsed("plan.pdf --pages 3-7,12 --as table which row?"),
                         ("plan.pdf", ["--pages", "3-7,12", "--as", "table"], "which row?"))

    def test_an_option_later_in_the_question_is_part_of_it(self):
        self.assertEqual(self.parsed("plan.pdf what does --pages mean"), ("plan.pdf", [], "what does --pages mean"))

    def test_no_file(self):
        with self.assertRaises(ValueError):
            self.parsed("   ")

    def test_the_document_goes_only_to_the_request_that_asked(self):
        self.plugin._texts["(text of plan.pdf)"] = "forty euros"
        self.assertIsNone(self.plugin._attach(user_message="something else"))
        self.assertIn("forty euros", self.plugin._attach(user_message="cost?\n\n(text of plan.pdf)")["context"])
        self.assertIsNone(self.plugin._attach(user_message="cost?\n\n(text of plan.pdf)"))


if __name__ == "__main__":
    unittest.main()
