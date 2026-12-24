import subprocess
import tempfile
import unittest
from pathlib import Path

from brain import brain_dir, project_root, recall, save_note


class ProjectBrainTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.home = self.base / "hermes"
        self.repo = self.base / "repo"
        self.repo.mkdir()
        self.other = self.base / "other"
        self.other.mkdir()

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True)

    def test_project_and_linked_worktree_have_the_same_identifier(self):
        self.git("init", "-q")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.test", "commit", "--allow-empty", "-qm", "seed")
        tree = self.base / "worker"
        self.git("worktree", "add", "--detach", str(tree))
        child = tree / "src"
        child.mkdir()
        self.assertEqual(project_root(child), self.repo)
        self.assertNotEqual(brain_dir(self.home, self.repo), brain_dir(self.home, self.other))

    def test_rank_isolation_updates_and_symlinks(self):
        folder = brain_dir(self.home, self.repo)
        note = folder / "sableflint-parser.md"
        save_note(note, "Sableflint parser verification code is juniper-713")
        save_note(folder / "unrelated.md", "Generic log; mentioned a parser somewhere.")
        other = brain_dir(self.home, self.other)
        save_note(other / "sableflint.md", "Sableflint code is not-for-this-project.")
        (folder / "linked.md").symlink_to(other / "sableflint.md")
        results = recall(folder, '"Sableflint" parser * OR')
        self.assertEqual(results[0][0], note.name)
        self.assertNotIn("not-for-this-project", str(results))
        save_note(note, "Sableflint new code is silver-432", replace=True)
        self.assertIn("silver-432", str(recall(folder, "sableflint")))
        note.unlink()
        self.assertEqual(recall(folder, "sableflint"), [])

    def test_non_git_subdirectory_uses_nearest_known_project(self):
        source = self.repo / "source"
        source.mkdir()
        save_note(brain_dir(self.home, self.repo) / "PROJECT.md", "Project brief")
        self.assertEqual(project_root(source, self.home), self.repo)
        self.assertEqual(project_root(self.other, self.home), self.other)

    def test_write_guard_and_idempotency(self):
        folder = brain_dir(self.home, self.repo)
        note = folder / "thistlebridge.md"
        save_note(note, "Original note")
        save_note(note, "Original note")
        with self.assertRaises(FileExistsError):
            save_note(note, "Conflicting note")
        with self.assertRaises(ValueError):
            save_note(folder / "secret.md", "password = unlikelytestvalue")
        self.assertEqual(note.read_text(), "Original note\n")


if __name__ == "__main__":
    unittest.main()
