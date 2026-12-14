"""Tests for scripts/stale-locks.sh and task.sh's handling of a locked git config."""

import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
HOUR = 3600


class StaleLocksTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def lock(self, repo=".", *, content="", mode=0o444, age=2 * HOUR):
        path = self.root / repo / ".git" / "config.lock"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        path.chmod(mode)
        when = time.time() - age
        os.utime(path, (when, when))
        return path

    def clean(self):
        script = SCRIPTS / "stale-locks.sh"
        return subprocess.run([script, self.root], check=True, capture_output=True, text=True).stdout

    def test_removes_leftovers_in_the_root_and_the_clones(self):
        locks = [self.lock(), self.lock("repos/alpha")]
        out = self.clean()
        self.assertEqual([p.exists() for p in locks], [False, False])
        self.assertEqual(out.count("removed"), 2)

    def test_keeps_anything_that_could_be_a_real_lock(self):
        kept = [
            self.lock("repos/fresh", age=60),
            self.lock("repos/written", content="[core]\n"),
            self.lock("repos/writable", mode=0o644),
        ]
        self.assertEqual(self.clean(), "")
        self.assertTrue(all(p.exists() for p in kept))


class TaskWithLockedConfigTest(unittest.TestCase):
    def test_creates_the_worktree_without_writing_git_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            def git(*args):
                subprocess.run(["git", *args], check=True, capture_output=True)

            git("init", "-q", "-b", "main", f"{tmp}/origin")
            git("-C", f"{tmp}/origin", "-c", "user.name=t", "-c", "user.email=t@example.com",
                "-c", "commit.gpgsign=false", "commit", "-q", "--allow-empty", "-m", "x")
            git("clone", "-q", f"{tmp}/origin", f"{tmp}/repos/alpha")
            (root / "scripts").mkdir()
            (root / "scripts" / "task.sh").write_bytes((SCRIPTS / "task.sh").read_bytes())
            (root / "repos/alpha/.git/config.lock").touch(mode=0o444)

            done = subprocess.run(["bash", f"{tmp}/scripts/task.sh", "alpha", "fix/x"],
                                  capture_output=True, text=True)

            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertTrue((root / "worktrees/alpha--fix-x/.git").exists())


if __name__ == "__main__":
    unittest.main()
