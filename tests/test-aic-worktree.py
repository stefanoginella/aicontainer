"""Exercise the task helper on disposable, independent Git repositories."""
import contextlib
import io
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from types import SimpleNamespace


class Tasks(unittest.TestCase):
    def setUp(self):
        data = runpy.run_path(str(Path(__file__).resolve().parents[1] / "template/aic-worktree"))
        self.run_task = data["run"]
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.source = root / "source"
        self.tasks = root / "tasks"
        self.repo = root / "repo.git"
        self.run_task.__globals__.update(ROOT=root, SOURCE=self.source, TASKS=self.tasks, REPO=self.repo)
        self.source.mkdir()
        self.git(self.source, "init", "-q")
        (self.source / ".gitignore").write_text("*.log\n")
        self.git(self.source, "add", ".gitignore")
        self.git(self.source, "commit", "-qm", "base")

    def git(self, cwd, *args):
        return subprocess.check_output(["git", "-c", "user.name=Test", "-c", "user.email=t@example.org",
                                        "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false",
                                        *args], cwd=cwd, env=dict(PATH=os.environ["PATH"], HOME=str(cwd.parent)),
                                       text=True).strip()

    def task(self, cmd, name="one", detach=False, discard=False, tip=None, start=None):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            self.run_task(SimpleNamespace(cmd=cmd, name=name, detach=detach, discard_ignored=discard,
                                          tip=tip, start=start))
        return out.getvalue().strip()

    def test_saves_and_resumes(self):
        before = self.git(self.source, "worktree", "list", "--porcelain")
        task = Path(self.task("add"))
        self.assertEqual(task, self.tasks / "one")
        with self.assertRaises(ValueError):
            self.task("add")
        self.git(task, "commit", "--allow-empty", "-qm", "saved")
        tip = self.git(task, "rev-parse", "HEAD")
        self.task("remove")
        self.assertIn(tip, self.task("list"))
        self.assertEqual(self.git(self.source, "worktree", "list", "--porcelain"), before)
        self.git(self.source, "commit", "--allow-empty", "-qm", "newer")
        before = self.git(self.source, "worktree", "list", "--porcelain")
        self.task("fetch")
        self.assertEqual(str(task), self.task("resume"))
        self.assertEqual(tip, self.git(task, "rev-parse", "HEAD"))
        self.task("remove")
        with self.assertRaises(ValueError):
            self.task("drop")
        self.task("drop", tip=tip)
        self.assertEqual(self.git(self.source, "worktree", "list", "--porcelain"), before)

    def test_remove_safely(self):
        folder = Path(self.task("add", detach=True))
        for filename in ["untracked", "ignored.log"]:
            path = folder / filename
            path.touch()
            with self.assertRaises(ValueError):
                self.task("remove")
            path.unlink()
        self.git(folder, "commit", "-qm", "detached", "--allow-empty")
        with self.assertRaises(ValueError):
            self.task("remove", discard=True)
        self.git(folder, "branch", "keep")
        (folder / "test.log").touch()
        self.task("remove", discard=True)
        self.task("add")

    def test_malformed_records(self):
        for name in ("--force", "../escape", "a/b", ""):
            with self.assertRaises(ValueError):
                self.task("add", name)
        folder = Path(self.task("add"))
        (folder / ".git").unlink()
        (folder / ".git").symlink_to(self.source / ".git")
        with self.assertRaises(ValueError):
            self.task("remove")
        self.assertTrue(folder.is_dir())


if __name__ == "__main__":
    unittest.main()
