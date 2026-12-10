"""Tests for scripts/clean-worktrees.sh, with a stub gh."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "clean-worktrees.sh"


class CleanWorktreesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "scripts").mkdir()
        shutil.copy(SCRIPT, self.root / "scripts")
        (self.root / "bin").mkdir()
        self.repo = self.root / "repos" / "alpha"
        self.git("init", "-q", "-b", "main", str(self.repo), cwd=self.root)
        self.commit(self.repo)
        self.worktree = self.root / "worktrees" / "alpha--topic"
        self.git("worktree", "add", "-q", "-b", "topic", str(self.worktree))

    def git(self, *args, cwd=None):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env |= {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
        env |= {f"GIT_{who}_{what}": "t" for who in ("AUTHOR", "COMMITTER") for what in ("NAME", "EMAIL")}
        done = subprocess.run(
            ["git", *args], cwd=cwd or self.repo, env=env, check=True, capture_output=True, text=True
        )
        return done.stdout.strip()

    def commit(self, where):
        self.git("commit", "-q", "--allow-empty", "-m", "c", cwd=where)
        return self.git("rev-parse", "HEAD", cwd=where)

    def clean(self, *pr_lines):
        gh = self.root / "bin" / "gh"
        body = f"printf '%s\\n' {' '.join(pr_lines)}" if pr_lines else "exit 1"
        gh.write_text(f"#!/bin/sh\n{body}\n")
        gh.chmod(0o755)
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env["PATH"] = f"{self.root / 'bin'}{os.pathsep}{env['PATH']}"
        subprocess.run([self.root / "scripts" / SCRIPT.name], env=env, check=True, capture_output=True)

    def test_removes_a_merged_worktree_and_its_branch(self):
        head = self.commit(self.worktree)
        self.clean("MERGED", head)
        self.assertFalse(self.worktree.exists())
        self.assertEqual(self.git("branch", "--list", "topic"), "")

    def test_removes_a_worktree_behind_its_merged_pr(self):
        head = self.commit(self.worktree)
        self.clean("MERGED", head, "f" * 40)
        self.assertFalse(self.worktree.exists())

    def test_keeps_commits_the_pr_never_had(self):
        pushed = self.commit(self.worktree)
        self.commit(self.worktree)
        self.clean("MERGED", pushed)
        self.assertTrue(self.worktree.exists())

    def test_keeps_a_dirty_worktree(self):
        head = self.commit(self.worktree)
        (self.worktree / "new").write_text("x")
        self.clean("MERGED", head)
        self.assertTrue(self.worktree.exists())

    def test_env_file_is_only_removed_if_still_the_example(self):
        for name, text in ((".gitignore", ".env\n"), (".env.example", "KEY=\n")):
            (self.worktree / name).write_text(text)
            self.git("add", name, cwd=self.worktree)
        head = self.commit(self.worktree)
        (self.worktree / ".env").write_text("KEY=filled\n")
        self.clean("MERGED", head)
        self.assertTrue(self.worktree.exists())
        (self.worktree / ".env").write_text("KEY=\n")
        self.clean("MERGED", head)
        self.assertFalse(self.worktree.exists())

    def test_one_stuck_worktree_does_not_stop_the_rest(self):
        later = self.root / "worktrees" / "alpha--zed"
        self.git("worktree", "add", "-q", "-b", "zed", str(later))
        head = self.git("rev-parse", "HEAD")
        self.git("worktree", "lock", str(self.worktree))
        self.clean("CLOSED", head)
        self.assertTrue(self.worktree.exists())
        self.assertFalse(later.exists())

    def test_keeps_an_open_or_missing_pr(self):
        head = self.commit(self.worktree)
        for pr in (("OPEN", head), ()):
            self.clean(*pr)
            self.assertTrue(self.worktree.exists())


if __name__ == "__main__":
    unittest.main()
