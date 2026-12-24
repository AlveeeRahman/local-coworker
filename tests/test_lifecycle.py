"""Tests for the parts that manage Local Coworker itself: releases, updates, uninstall, reports.

Everything here works on temporary folders. Nothing reads or writes the real
home folder: HOME is pointed at a temporary one for the tests that look at it.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from local_coworker import cli
from local_coworker.handlers import report
from local_coworker.handlers.errors import CoworkerError
from local_coworker.install import dependencies, migrate, uninstall, update
from local_coworker.install.context import Context, is_install
from local_coworker.install.steps import STEPS, write_skill_map
from local_coworker.install.steps.voice import ASR_ENGINES, TTS_ENGINES
from local_coworker.utils import config_merge, system
from local_coworker.utils.system import PROJECT_ROOT, Runner


def make_archive(path: Path, version: str, entries: dict, links: dict | None = None) -> None:
    with tarfile.open(path, "w:gz") as bundle:
        for name, text in entries.items():
            data = text.encode()
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), 0o755 if "/bin/" in name else 0o644
            bundle.addfile(info, io.BytesIO(data))
        for name, target in (links or {}).items():
            info = tarfile.TarInfo(name)
            info.type, info.linkname = tarfile.SYMTYPE, target
            bundle.addfile(info)


GOOD = {"local-coworker-9.9.9/src/local_coworker/cli.py": "x = 1\n", "local-coworker-9.9.9/bin/local-coworker": "#!/bin/sh\n",
        "local-coworker-9.9.9/README.md": "hello\n"}


class Unpacking(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_release_archive_is_unpacked_without_its_top_folder(self):
        make_archive(self.work / "a.tar.gz", "9.9.9", GOOD)
        update.unpack(self.work / "a.tar.gz", "9.9.9", self.work / "out")
        self.assertEqual((self.work / "out" / "README.md").read_text(), "hello\n")
        self.assertTrue(os.access(self.work / "out" / "bin/local-coworker", os.X_OK))
        self.assertFalse(os.access(self.work / "out" / "README.md", os.X_OK))

    def test_what_is_refused(self):
        cases = {
            "a file outside the folder": ({**GOOD, "elsewhere/x": "x"}, None),
            "a path that climbs out": ({**GOOD, "local-coworker-9.9.9/../../x": "x"}, None),
            "an absolute path": ({**GOOD, "/etc/x": "x"}, None),
            "a link": (GOOD, {"local-coworker-9.9.9/link": "/etc/passwd"}),
            "another version's folder": ({"local-coworker-1.0.0/src/local_coworker/cli.py": "", "local-coworker-1.0.0/bin/local-coworker": ""}, None),
            "an archive that holds something else": ({"local-coworker-9.9.9/README.md": "x"}, None),
        }
        for label, (entries, links) in cases.items():
            with self.subTest(label):
                archive = self.work / (label.replace(" ", "-") + ".tar.gz")
                make_archive(archive, "9.9.9", entries, links)
                with self.assertRaises(CoworkerError):
                    update.unpack(archive, "9.9.9", self.work / ("out-" + label.replace(" ", "-")))
        self.assertFalse((self.work / "x").exists())
        (self.work / "junk.tar.gz").write_text("not an archive")
        with self.assertRaises(CoworkerError):
            update.unpack(self.work / "junk.tar.gz", "9.9.9", self.work / "out-junk")

    def test_versions_and_checksum_lists(self):
        self.assertTrue(update.newer("0.10.0", "0.9.9"))
        self.assertFalse(update.newer("1.2.3", "1.2.3"))
        self.assertEqual(update.parse_version("v1.2.3"), (1, 2, 3))
        for bad in ("1.2", "latest", "1.2.3; rm -rf ~", ""):
            with self.assertRaises(CoworkerError):
                update.parse_version(bad)
        listing = "a" * 64 + "  local-coworker-1.2.3.tar.gz\n" + "b" * 64 + " *get.sh\nnot a line\n"
        self.assertEqual(update.checksum_for(listing, "local-coworker-1.2.3.tar.gz"), "a" * 64)
        self.assertEqual(update.checksum_for(listing, "get.sh"), "b" * 64)
        with self.assertRaises(CoworkerError):
            update.checksum_for(listing, "missing.tar.gz")

    def test_where_releases_may_come_from(self):
        for url, ok in (("https://example.org/r", True), ("http://127.0.0.1:8000/r", True),
                        ("http://example.org/r", False), ("file:///tmp/r", False), ("ftp://x/r", False)):
            with mock.patch.dict(os.environ, {"LOCAL_COWORKER_RELEASES": url}):
                if ok:
                    self.assertEqual(update.releases_url(), url)
                else:
                    with self.assertRaises(CoworkerError):
                        update.releases_url()

    def test_a_released_copy_is_told_apart_from_a_checkout(self):
        home = self.work / "home"
        copy = home / "versions" / "1.0.0"
        copy.mkdir(parents=True)
        self.assertEqual(update.managed_home(copy), home)
        self.assertEqual(update.stable_script(copy), copy / "bin/local-coworker")   # no `current` yet
        update.switch(home, "1.0.0")
        self.assertEqual(os.readlink(home / "current"), "versions/1.0.0")
        self.assertEqual(update.stable_script(copy), home / "current" / "bin/local-coworker")
        (copy / ".git").mkdir()
        self.assertIsNone(update.managed_home(copy))
        self.assertIsNone(update.managed_home(self.work / "somewhere" / "checkout"))


class StoppedUpdate(unittest.TestCase):
    """`update` starts the new version's `refresh`. When that goes back, the program has to go back as well."""

    def test_ctrl_c_leaves_the_refresh_time_to_put_everything_back(self):
        with tempfile.TemporaryDirectory() as folder:
            done = Path(folder) / "done"
            child = ("import os,signal,sys,time\n"
                     "try:\n    os.kill(os.getppid(), signal.SIGINT); os.kill(os.getpid(), signal.SIGINT); time.sleep(5)\n"
                     f"except KeyboardInterrupt:\n    time.sleep(0.6); open({str(done)!r}, 'w').close(); sys.exit(3)\n")
            self.assertEqual(cli.to_the_end([sys.executable, "-c", child]), cli.UPDATE_UNDONE)
            self.assertTrue(done.exists())

    def test_the_older_program_comes_back_also_for_a_version_that_did_not_note_itself(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            for version in ("1.0.2", "1.0.3", "9.9.9", "notes"):
                (home / "versions" / version).mkdir(parents=True)
            for before, expected in ((None, "1.0.3"), ("1.0.2", "1.0.2")):
                with mock.patch.object(cli.update, "managed_home", return_value=home):
                    self.assertEqual(cli.undone(None, before), cli.UPDATE_UNDONE)
                self.assertEqual(os.readlink(home / "current"), f"versions/{expected}")


class Uninstalling(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name).resolve() / "home"
        self.root = self.home / "coworker"
        self.program = self.home / "program"
        self.bin = self.home / ".local" / "bin"
        self.outside = self.home / "my-models"
        for folder in (self.root / "hermes-agent", self.root / "tools" / "x", self.root / "models" / "assets",
                       self.root / "ObsidianVault", self.root / "skills" / "mine", self.root / "bin", self.program / "bin",
                       self.bin, self.outside):
            folder.mkdir(parents=True)
        (self.root / "install-state.json").write_text(
            '{"components": {}, "models": {"m": {"files": ["sub/m.gguf", "linked.gguf"], "projector": "p.gguf"}}}')
        (self.root / "config.yaml").write_text("model: {}\n")
        (self.root / ".env").write_text("OPENAI_API_KEY=placeholder\n")
        (self.root / "ObsidianVault" / "note.md").write_text("mine\n")
        (self.root / "skills" / "mine" / "SKILL.md").write_text("mine\n")
        (self.root / "tools" / "x" / "big").write_bytes(b"0" * 1000)
        (self.root / "models" / "m.gguf").write_bytes(b"0" * 500)
        (self.root / "models" / "assets" / "p.gguf").write_bytes(b"0" * 100)
        (self.root / "models" / "my-own.gguf").write_bytes(b"0" * 50)
        for folder in ("engine/build/bin", "models/speech/qwen3-tts", "models/speech/voices"):
            (self.root / folder).mkdir(parents=True)
        (self.root / "engine" / "build" / "bin" / "llama-server").write_bytes(b"0" * 10)
        (self.root / "models" / "speech" / "qwen3-tts" / "w.safetensors").write_bytes(b"0" * 20)
        (self.root / "models" / "speech" / "voices" / "default.wav").write_bytes(b"0" * 5)
        (self.outside / "linked.gguf").write_bytes(b"0" * 700)
        os.symlink(self.outside / "linked.gguf", self.root / "models" / "linked.gguf")
        os.symlink(self.outside, self.root / "tools" / "x" / "link-out")
        (self.program / "bin/local-coworker").write_text("#!/bin/sh\n")
        os.symlink(self.root / "bin" / "coworker", self.bin / "coworker")
        os.symlink(self.program / "bin/local-coworker", self.bin / "local-coworker")
        os.symlink("/usr/bin/env", self.bin / "hermes-loop")        # belongs to something else
        self.patch = mock.patch.dict(os.environ, {"HOME": str(self.home)})
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def test_the_default_removes_the_program_and_keeps_what_the_person_made(self):
        uninstall.check(self.root)
        found = uninstall.plan(self.root, self.program, self.bin, None, purge=False)
        # `local-coworker` may serve another install: it stays.
        self.assertEqual(sorted(link.name for link in found["links"]), ["coworker"])
        self.assertEqual(found["bytes"], 1000 + 500 + 100 + 10 + 20)   # the linked file's 700 bytes are not ours
        uninstall.run(found, Runner())
        for gone in ("hermes-agent", "tools", "bin", "engine", "models/m.gguf", "models/assets/p.gguf",
                     "models/linked.gguf", "models/speech/qwen3-tts"):
            self.assertFalse((self.root / gone).exists() or (self.root / gone).is_symlink(), gone)
        for kept in ("ObsidianVault/note.md", ".env", "config.yaml", "install-state.json", "skills/mine/SKILL.md",
                     "models/my-own.gguf", "models/speech/voices/default.wav"):
            self.assertTrue((self.root / kept).exists(), kept)
        self.assertEqual((self.outside / "linked.gguf").stat().st_size, 700)   # what a link pointed at is untouched
        self.assertTrue(self.outside.is_dir())
        self.assertFalse((self.bin / "coworker").is_symlink())
        self.assertTrue((self.bin / "hermes-loop").is_symlink())
        self.assertTrue((self.bin / "local-coworker").is_symlink())

    def test_the_command_goes_only_with_the_program(self):
        found = uninstall.plan(self.root, self.program, self.bin, None, purge=True, remove_program=True)
        self.assertEqual(sorted(link.name for link in found["links"]), ["coworker", "local-coworker"])
        uninstall.run(found, Runner())
        self.assertFalse((self.bin / "local-coworker").is_symlink())
        self.assertTrue((self.program / "bin/local-coworker").exists())      # removing Local Coworker's files is the caller's job

    def test_purge_removes_the_folder_and_nothing_else(self):
        found = uninstall.plan(self.root, self.program, self.bin, None, purge=True)
        uninstall.run(found, Runner())
        self.assertFalse(self.root.exists())
        self.assertEqual((self.outside / "linked.gguf").stat().st_size, 700)
        self.assertTrue((self.program / "bin/local-coworker").exists())

    def test_a_dry_run_removes_nothing(self):
        found = uninstall.plan(self.root, self.program, self.bin, None, purge=True)
        uninstall.run(found, Runner(dry_run=True))
        self.assertTrue((self.root / "tools" / "x" / "big").exists())
        self.assertTrue((self.bin / "coworker").is_symlink())

    def test_folders_that_are_never_removed(self):
        plain = self.home / "documents"
        plain.mkdir()
        (plain / "thesis.txt").write_text("x")
        link = self.home / "link-to-install"
        os.symlink(self.root, link)
        for folder in (self.home, self.home.parent, Path("/"), Path("/usr"), plain, link, self.home / "missing"):
            with self.subTest(str(folder)), self.assertRaises(CoworkerError):
                uninstall.check(folder)
        self.assertTrue((plain / "thesis.txt").exists())

    def test_a_model_path_in_the_state_file_cannot_point_outside_the_models_folder(self):
        (self.root / "install-state.json").write_text(
            '{"models": {"m": {"files": ["../../my-models/linked.gguf", "/etc/hostname"], "projector": "../../.env"}}}')
        found = uninstall.plan(self.root, self.program, self.bin, None, purge=False)
        names = sorted(str(item.relative_to(self.root)) for item in found["targets"])
        self.assertNotIn(".env", names)
        self.assertTrue(all(not name.startswith("..") for name in names), names)
        uninstall.run(found, Runner())
        self.assertTrue((self.root / ".env").exists())
        self.assertTrue((self.outside / "linked.gguf").exists())


class EarlierNames(unittest.TestCase):
    """An install made before 1.5 keeps its record, its downloads and the person's own text."""

    def test_an_older_install_is_carried_over_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            root = home / "coworker"
            for folder in ("bin", "logs", "tools/raven/venv"):
                (root / folder).mkdir(parents=True)
            (home / ".local" / "bin").mkdir(parents=True)
            (root / "kit-state.json").write_text(json.dumps(
                {"components": {"overlay": {"installed": True}, "browser": {}}, "models": {"m": {"files": []}}}))
            (root / "tools" / "raven" / "venv" / ".kit-installed").write_text("abc\n")
            (root / "logs" / "kit.log").write_text("earlier\n")
            (root / "SOUL.md").write_text(f"My own text.\n\n{migrate.MAP_MARKS[0][0]}\nold map\n{migrate.MAP_MARKS[1][0]}\n")
            os.symlink(home / "gone" / "kit.sh", home / ".local" / "bin" / "kit")
            self.assertTrue(is_install(root))
            ctx = Context(root=root, runner=Runner(), ui=None, hw={})
            self.assertEqual(sorted(ctx.state()["components"]), ["agent-files", "browser"])      # readable before the move
            with mock.patch.dict(os.environ, {"HOME": str(home)}):
                migrate.run(ctx)
                first = {path: path.read_text() for path in root.rglob("*") if path.is_file()}
                migrate.run(ctx)
                self.assertTrue((home / ".local" / "bin" / "kit").is_symlink())       # an undone update needs it again
                migrate.old_command(ctx)
            self.assertEqual({path: path.read_text() for path in root.rglob("*") if path.is_file()}, first)
            self.assertEqual(sorted(str(path.relative_to(root)) for path in first),
                             ["SOUL.md", "install-state.json", "logs/install.log", "tools/raven/venv/.installed",
                              "tools/raven/venv/.kit-installed"])      # 1.0.x looks for it after going back
            self.assertEqual(sorted(ctx.state()["components"]), ["agent-files", "browser"])
            write_skill_map(ctx)
            self.assertIn("My own text.", (root / "SOUL.md").read_text())
            self.assertNotIn("old map", (root / "SOUL.md").read_text())
            self.assertFalse((home / ".local" / "bin" / "kit").is_symlink())      # it led nowhere


class Dependencies(unittest.TestCase):
    """The list of what Local Coworker needs from the machine must cover what the code really calls."""

    # Present on every Linux system as part of the base system (coreutils, sed, grep, awk, util-linux).
    BASE = {"sed", "awk", "grep", "cut", "tr", "mktemp", "readlink", "uname", "id", "ln", "mv", "rm", "mkdir",
            "rmdir", "cat", "dirname", "sleep", "tee", "sort", "head", "tail", "printf", "echo", "env", "chmod"}
    # Local Coworker's own commands, looked up on PATH only to say whether they are there.
    OWN = {"local-coworker", "coworker"}

    def declared(self):
        names = set()
        for part in dependencies.manifest().values():
            for need in part["needs"]:
                if "command" in need:
                    names.update([need["command"], *need.get("alternatives", [])])
        return names

    def test_every_program_the_code_calls_is_declared(self):
        import re
        called = {}
        call = re.compile(r'(?:\brun|\boutput|subprocess\.run|subprocess\.call|Popen)\(\s*\[\s*"([A-Za-z0-9_.+-]+)"')
        looked_up = re.compile(r'\bwhich\("([A-Za-z0-9_.+-]+)"\)')
        for path in sorted((PROJECT_ROOT / "src").rglob("*.py")):
            text = path.read_text(encoding="utf-8")
            for name in call.findall(text) + looked_up.findall(text):
                called.setdefault(name, path.name)
        shell = re.compile(r"\b(curl|wget|tar|unzip|xz|gzip|sha256sum|shasum|git|gh|python3|jq|sudo|make|cmake|docker)\b")
        for script in ("get.sh", "install.sh", "bin/local-coworker"):
            code = "\n".join(line for line in (PROJECT_ROOT / script).read_text(encoding="utf-8").splitlines()
                             if not line.lstrip().startswith("#") and "echo" not in line and "fail " not in line)
            for name in shell.findall(code):
                called.setdefault(name, script)
        undeclared = {name: where for name, where in called.items()
                      if name not in self.declared() and name not in self.BASE and name not in self.OWN}
        self.assertEqual(undeclared, {}, "called by the code but missing from config/dependencies.json")
        self.assertNotIn("sudo", called)

    def test_the_page_for_people_matches_the_list(self):
        page = (PROJECT_ROOT / "docs" / "dependencies.md").read_text(encoding="utf-8")
        self.assertEqual(page.strip(), dependencies.markdown().strip(), "run: bin/local-coworker dependencies --markdown > docs/dependencies.md")

    def test_the_generated_reference_pages_match_the_code(self):
        """The docs' command, model and pack pages are generated; a change to their source must reach them."""
        import importlib.util
        spec = importlib.util.spec_from_file_location("docs_reference", PROJECT_ROOT / "scripts" / "docs-reference.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(module.stale(), [], "run: python3 -I scripts/docs-reference.py")

    def test_every_feature_and_skill_is_in_the_docs(self):
        """Nothing Local Coworker can install or run goes undocumented. Generated pages do not count."""
        docs = PROJECT_ROOT / "docs"
        generated = {"reference/commands.md", "reference/model-catalog.md", "reference/packs.md"}
        text = "\n".join(path.read_text(encoding="utf-8") for path in docs.rglob("*.md")
                         if str(path.relative_to(docs)) not in generated)
        pins = json.loads((PROJECT_ROOT / "config/versions.json").read_text(encoding="utf-8"))
        wanted = {}
        parser = cli.build_parser()
        commands = next(action for action in parser._actions if hasattr(action, "choices") and action.choices).choices
        wanted.update({f"local-coworker {name}": "command" for name in commands})
        wanted.update({f"`{name}`": "component" for name in list(STEPS) + ["model", "key"]})
        wanted.update({f"`{name}`": "speech engine" for name in list(TTS_ENGINES) + list(ASR_ENGINES)})
        for pack in list(pins["skill-packs"].values()) + list(pins["plugin-packs"].values()):
            wanted.update({f"`{skill['name']}`": "pack skill" for skill in pack.get("skills", [])})
        wanted.update({f"`{name}`": "pack" for name in list(pins["skill-packs"]) + list(pins["plugin-packs"])})
        wanted.update({f"`{name}`": "Hermes plugin" for name in pins["hermes-plugins"]})
        wanted.update({name: "add-on" for name in ("Ponytail", "Superpowers", "Humanizer", "Caveman")})
        wanted.update({f"`{path.name}`": "skill of this project" for path in (PROJECT_ROOT / "agent" / "skills").glob("*/*")})
        wanted.update({f"`{path.name}`": "script" for path in (PROJECT_ROOT / "agent" / "scripts").iterdir() if path.is_file()})
        wanted.update({path.name: "check" for path in (PROJECT_ROOT / "agent" / "checks").rglob("*")
                       if path.suffix in (".py", ".sh") and path.name != "fixture.py"})
        wanted.update({path.stem: "patch" for path in (PROJECT_ROOT / "patches" / "deskdive").glob("*.patch")})
        wanted.update({name: "variable" for name in ("LOCAL_COWORKER_VERSION", "LOCAL_COWORKER_HOME", "LOCAL_COWORKER_NO_RUN",
                                                     "LOCAL_COWORKER_REQUIRE_PROVENANCE", "LOCAL_COWORKER_RELEASES")})
        missing = sorted(f"{kind}: {name}" for name, kind in wanted.items() if name not in text)
        self.assertEqual(missing, [], "add these to the docs")

    def test_every_page_is_in_the_docs_navigation(self):
        nav = (PROJECT_ROOT / "mkdocs.yml").read_text(encoding="utf-8")
        pages = sorted(str(path.relative_to(PROJECT_ROOT / "docs")) for path in (PROJECT_ROOT / "docs").rglob("*.md"))
        self.assertEqual([page for page in pages if f" {page}" not in nav and f"- {page}" not in nav], [])

    def test_package_lists_are_plain_names_and_core_comes_first(self):
        core = dependencies.packages(["core"])
        self.assertIn("python3", core)
        self.assertIn("ca-certificates", core)
        both = dependencies.packages(["core", "engine"])
        self.assertEqual(both[:len(core)], core)
        for name in both + dependencies.packages(["core", "engine", "desktop", "listen"], "dnf", include_optional=True):
            self.assertRegex(name, r"^[a-z0-9][a-z0-9.+-]*$")

    @unittest.skipUnless(Path("/usr/sbin/ldconfig").exists(), "this system keeps ldconfig elsewhere")
    def test_a_tool_in_usr_sbin_is_found_without_that_folder_in_the_search_path(self):
        # An ordinary user on Debian does not have /usr/sbin in PATH; the installer then said ldconfig is missing.
        with mock.patch.dict(os.environ, {"PATH": "/usr/local/bin:/usr/bin:/bin"}):
            self.assertNotIn("ldconfig", [need.get("command") for need in dependencies.missing(["core", "engine"])])

    def test_what_is_missing_is_reported_all_at_once(self):
        with mock.patch.object(dependencies, "which", lambda name: None), mock.patch.object(dependencies, "_library", lambda name: False):
            lacking = dependencies.missing(["core", "engine"])
            names = [dependencies.label(need) for need in lacking]
            for expected in ("python3", "git", "curl", "libatomic.so.1", "nvcc", "cmake", "g++", "make"):
                self.assertIn(expected, names)
            self.assertNotIn("gh", names)                      # optional
            text = dependencies.advice(lacking)
            self.assertIn("sudo apt install", text)
            self.assertIn("build-essential", text)
        self.assertEqual(dependencies.wanted({"brain": "cloud", "tandem": True}), ["core"])
        self.assertEqual(dependencies.wanted({"brain": "local", "tandem": True, "desktop": True}), ["core", "engine", "desktop"])
        self.assertEqual(dependencies.wanted({"tandem": True, "engine_binary": "/x", "desktop": True, "deskdive_binary": "/y"}),
                         ["core"])


class Retries(unittest.TestCase):
    """A busy server is asked again; a refusal is not."""

    def answers(self, *replies):
        import urllib.error
        calls = []

        def fake_open(request, timeout=None):
            calls.append(request.full_url)
            reply = replies[min(len(calls), len(replies)) - 1]
            if isinstance(reply, int):
                raise urllib.error.HTTPError(request.full_url, reply, "busy", {"Retry-After": "1"}, None)
            if isinstance(reply, Exception):
                raise reply
            return reply
        return calls, fake_open

    def run_with(self, *replies):
        calls, fake_open = self.answers(*replies)
        waits = []
        with mock.patch.object(system._OPENER, "open", fake_open), mock.patch.object(system, "_sleep", waits.append), \
                mock.patch.object(system, "warn", lambda text: None):
            try:
                return system.open_url("https://example.org/file"), calls, waits
            except Exception as error:  # noqa: BLE001 - the test inspects it
                return error, calls, waits

    def test_a_rate_limit_is_retried_and_then_succeeds(self):
        result, calls, waits = self.run_with(429, 503, "the reply")
        self.assertEqual(result, "the reply")
        self.assertEqual(len(calls), 3)
        self.assertEqual(waits, [1.0, 1.0])          # the server's Retry-After, not our default

    def test_a_dropped_connection_is_retried(self):
        result, _, waits = self.run_with(ConnectionResetError("reset"), "the reply")
        self.assertEqual(result, "the reply")
        self.assertEqual(waits, [2])

    def test_not_found_and_forbidden_are_final(self):
        import urllib.error
        for code in (404, 403, 401):
            result, calls, waits = self.run_with(code)
            self.assertIsInstance(result, urllib.error.HTTPError)
            self.assertEqual((len(calls), waits), (1, []))

    def test_it_gives_up_after_a_few_tries(self):
        import urllib.error
        result, calls, _ = self.run_with(503)
        self.assertIsInstance(result, urllib.error.HTTPError)
        self.assertEqual(len(calls), len(system.RETRY_WAITS) + 1)


class Launcher(unittest.TestCase):
    def test_a_folder_of_the_same_name_where_you_stand_is_not_run(self):
        """The command must run its own code whatever the current folder holds."""
        with tempfile.TemporaryDirectory() as tmp:
            trap = Path(tmp) / "local_coworker"
            trap.mkdir()
            (trap / "__init__.py").write_text("raise SystemExit('ran the wrong code')\n")
            (trap / "__main__.py").write_text("raise SystemExit('ran the wrong code')\n")
            (Path(tmp) / "json.py").write_text("raise SystemExit('ran a planted json module')\n")
            env = dict(os.environ, PYTHONPATH=tmp)
            for script in ("bin/local-coworker", "install.sh"):
                done = subprocess.run([str(PROJECT_ROOT / script), "--help"], cwd=tmp, env=env,
                                      capture_output=True, text=True, check=False)
                self.assertEqual(done.returncode, 0, script + ": " + done.stdout + done.stderr)
                self.assertIn("usage: local-coworker", done.stdout)


class Reports(unittest.TestCase):
    def test_names_paths_and_keys_are_replaced(self):
        home = Path("/srv/people/somebody")
        # Made up here, piece by piece, so no file in the repository holds anything shaped like a key.
        openai, anthropic, hub = "sk-" + "abcdefghijklmnop1234", "sk-ant-" + "REDACTED" * 3, "hf_" + "abcdefghijklmnopqrstu"
        bearer = "abcdefghijklmnopqrstuvwxyz" + "012345"
        text = report.redact(
            "installed at /srv/people/somebody/coworker\n"
            f"OPENAI_API_KEY={openai}\n"
            f"calling with {anthropic} and {hub}\n"
            f"Authorization: Bearer {bearer}\n"
            "GPU      NVIDIA RTX 4000, 20.0 GiB\n", home)
        self.assertIn("installed at ~/coworker", text)
        self.assertIn("GPU      NVIDIA RTX 4000, 20.0 GiB", text)
        for secret in ("somebody", openai[3:], anthropic[7:], hub, bearer):
            self.assertNotIn(secret, text)


class ConfigDefaults(unittest.TestCase):
    def test_default_fills_in_only_what_is_missing(self):
        patch = {"default": {"telemetry": {"shared_metrics": {"enabled": False, "send": False}}}}
        fresh = {}
        self.assertEqual(config_merge.apply(fresh, patch), ["telemetry"])
        self.assertEqual(fresh["telemetry"]["shared_metrics"], {"enabled": False, "send": False})
        answered = {"telemetry": {"shared_metrics": {"enabled": True, "send": True, "offer_version": 2}}}
        self.assertEqual(config_merge.apply(answered, patch), [])
        self.assertTrue(answered["telemetry"]["shared_metrics"]["send"])
        partial = {"telemetry": {"shared_metrics": {"enabled": True}}}
        self.assertEqual(config_merge.apply(partial, patch), ["telemetry.shared_metrics.send"])
        self.assertTrue(partial["telemetry"]["shared_metrics"]["enabled"])


class ReleaseBuild(unittest.TestCase):
    """Build a release from the commit, serve it on this machine, and install from it with get.sh."""

    @unittest.skipUnless((PROJECT_ROOT / ".git").exists(), "needs the git checkout")
    def test_get_sh_installs_what_the_build_made_and_refuses_a_changed_archive(self):
        import functools
        import http.server
        import threading
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            dist = work / "dist"
            built = subprocess.run([str(PROJECT_ROOT / "scripts" / "build-release.sh"), str(dist)],
                                   capture_output=True, text=True, check=False)
            self.assertEqual(built.returncode, 0, built.stderr)
            version = (dist / "VERSION").read_text().strip()
            site = work / "site"
            (site / "download" / f"v{version}").mkdir(parents=True)
            (site / "latest" / "download").mkdir(parents=True)
            for item in dist.iterdir():
                (site / "download" / f"v{version}" / item.name).write_bytes(item.read_bytes())
                (site / "latest" / "download" / item.name).write_bytes(item.read_bytes())
            class Quiet(http.server.SimpleHTTPRequestHandler):
                def log_message(self, *args):
                    pass

            handler = functools.partial(Quiet, directory=str(site))
            server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                env = dict(os.environ, HOME=str(work / "home"), LOCAL_COWORKER_NO_RUN="1",
                           LOCAL_COWORKER_RELEASES=f"http://127.0.0.1:{server.server_address[1]}")
                env.pop("LOCAL_COWORKER_VERSION", None)
                env.pop("LOCAL_COWORKER_HOME", None)
                (work / "home").mkdir()
                # 1. The released get.sh, which carries the archive's checksum.
                done = subprocess.run(["bash", str(dist / "get.sh")], env=env, capture_output=True, text=True, check=False)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                self.assertIn("checksum verified", done.stdout)
                programs = work / "home" / ".local" / "share" / "local-coworker"
                self.assertEqual(os.readlink(programs / "current"), f"versions/{version}")
                shown = subprocess.run([str(programs / "current" / "bin/local-coworker"), "--version"],
                                       env=env, capture_output=True, text=True, check=False)
                self.assertEqual(shown.stdout.strip(), f"local-coworker {version}")
                self.assertFalse((programs / "current" / ".github").exists())     # not shipped
                self.assertTrue((programs / "current" / "tests" / "test_install.py").exists())
                # Versions up to 1.0.x take an archive only with these two, and start kit.sh.
                self.assertTrue((programs / "current" / "kit" / "cli.py").is_file())
                older = subprocess.run([str(programs / "current" / "kit.sh"), "--version"], env=env, capture_output=True, text=True, check=False)
                self.assertEqual(older.stdout.strip(), f"local-coworker {version}", older.stderr)
                # 2. The unreleased get.sh from the repository finds the latest version by itself.
                again = subprocess.run(["bash", str(PROJECT_ROOT / "get.sh")], env=env, capture_output=True, text=True, check=False)
                self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
                # 3. An older version updates itself to the release, and says so when there is nothing newer.
                import shutil
                old = programs / "versions" / "0.0.9"
                # Without the byte-code cache: the edit below keeps the file's size and may keep its second.
                shutil.copytree(programs / "versions" / version, old, ignore=shutil.ignore_patterns("__pycache__"))
                init = old / "src" / "local_coworker" / "__init__.py"
                init.write_text(init.read_text().replace(f'"{version}"', '"0.0.9"'))
                shutil.rmtree(programs / "versions" / version)
                update.switch(programs, "0.0.9")
                command = str(programs / "current" / "bin/local-coworker")
                nowhere = str(work / "home" / "no-install-here")
                check = subprocess.run([command, "update", "--check"], env=env, capture_output=True, text=True, check=False)
                self.assertIn(f"{version} is available (this is 0.0.9)", check.stdout, check.stderr)
                self.assertEqual(os.readlink(programs / "current"), "versions/0.0.9")
                updated = subprocess.run([command, "update", "--root", nowhere], env=env, capture_output=True, text=True, check=False)
                self.assertEqual(updated.returncode, 0, updated.stdout + updated.stderr)
                self.assertIn("checksum verified", updated.stdout)
                self.assertIn(f"Local Coworker is now {version}", updated.stdout)
                self.assertEqual(os.readlink(programs / "current"), f"versions/{version}")
                newest = subprocess.run([command, "update"], env=env, capture_output=True, text=True, check=False)
                self.assertIn("is the newest release", newest.stdout, newest.stderr)
                # 4. An archive that was changed after the release is refused, and the good copy stays.
                archive = site / "download" / f"v{version}" / f"local-coworker-{version}.tar.gz"
                archive.write_bytes(archive.read_bytes() + b"tampered")
                bad = subprocess.run(["bash", str(dist / "get.sh")], env=env, capture_output=True, text=True, check=False)
                self.assertNotEqual(bad.returncode, 0)
                self.assertIn("does not match its checksum", bad.stderr)
                self.assertTrue((programs / "current" / "bin/local-coworker").exists())
                update.switch(programs, "0.0.9")
                refused = subprocess.run([command, "update", "--root", nowhere], env=env, capture_output=True, text=True, check=False)
                self.assertNotEqual(refused.returncode, 0)
                self.assertIn("checksum", refused.stderr)
                self.assertEqual(os.readlink(programs / "current"), "versions/0.0.9")   # still the working one
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main(verbosity=1)
