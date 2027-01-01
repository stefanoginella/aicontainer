"""Check the isolated verifier without a Docker daemon."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "lib/worktree-transfer.py"


class Verify(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git("init", "-q", "--initial-branch=task/test")
        self.git("commit", "--allow-empty", "-qm", "base")
        self.base = self.git("rev-parse", "HEAD").decode().strip()

    def git(self, *args):
        return subprocess.check_output(["git", "-c", "user.name=Test", "-c", "user.email=t@example.org",
                                        "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false",
                                        *args], cwd=self.root, env=dict(PATH=os.environ["PATH"], HOME=str(self.root)))

    def verify(self, bundle, success=False):
        with tempfile.TemporaryDirectory() as isolated:
            result = subprocess.run(["python3", "-I", str(SCRIPT), "review", self.base],
                                    input=bundle, capture_output=True, cwd=isolated)
        self.assertEqual(result.returncode == 0, success, result.stderr)
        return result.stdout

    def bundle(self):
        return self.git("bundle", "create", "--version=2", "-", "refs/heads/task/test")

    def test_intermediate_changes_and_corruption(self):
        file = self.root / "build"
        file.write_bytes(b"binary\0")
        self.git("add", "build")
        self.git("commit", "-qm", "hidden\x1b[2J")
        self.git("rm", "-q", "build")
        self.git("commit", "-qm", "remove")
        bundle = self.bundle()
        report = self.verify(bundle, True)
        self.assertIn(b"INTERMEDIATE ONLY", report)
        self.assertIn(b"BINARY", report)
        self.assertNotIn(b"\x1b", report)
        self.assertIn(b"End of review", report)
        self.verify(bundle[:-10])
        self.verify(bundle + b"trailing")
        self.verify(bundle.replace(b"refs/heads/task/test", b"refs/heads/other"))
        self.verify(bundle.replace(b"\n\nPACK", b"\n" + self.base.encode() + b" refs/heads/task/b\n\nPACK"))
        self.verify(self.git("bundle", "create", "-", self.base + "..refs/heads/task/test"))

    def test_reject_unrelated_merge_parent(self):
        self.git("switch", "-q", "--orphan", "foreign")
        self.git("commit", "--allow-empty", "-qm", "second root")
        self.git("switch", "-q", "task/test")
        self.git("merge", "-q", "--allow-unrelated-histories", "foreign", "-m", "merge")
        self.verify(self.bundle())


if __name__ == "__main__":
    unittest.main()
