"""verify.sh never records a pass for a tree whose tests fail or didn't run."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

VERIFY = Path(__file__).resolve().parents[1] / "verify.sh"


class VerifyTests(unittest.TestCase):
    def verify(self, makefile: str) -> subprocess.CompletedProcess[str]:
        with tempfile.TemporaryDirectory() as tmp:
            env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "MAKE"))}
            env.pop("SANDBOX_RUNTIME", None)
            identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
            Path(tmp, "Makefile").write_text(makefile, encoding="utf-8")
            for args in (["init", "-q"], ["add", "-A"], [*identity, "commit", "-qm", "x"]):
                subprocess.run(["git", *args], cwd=tmp, env=env, check=True)
            return subprocess.run(
                [str(VERIFY)], cwd=tmp, env=env, capture_output=True, text=True, check=False
            )

    def test_a_failing_test_that_mentions_make_is_a_failure(self):
        """`make -n` runs such a line, so its failure once read as a missing target."""
        result = self.verify("test:\n\t@$(if $(C),$(MAKE) x &&) false\n")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertNotIn("verified tree", result.stdout)

    def test_a_passing_test_is_run_and_recorded(self):
        result = self.verify("test:\n\t@echo ran the tests\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("ran the tests", result.stdout)
        self.assertIn("verified tree", result.stdout)

    def test_no_test_target_is_said_and_still_passes(self):
        result = self.verify("help:\n\t@true\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("no 'make test' target here", result.stdout)

    def test_a_fix_whose_code_has_no_test_is_not_recorded(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "MAKE"))}
            for name in ("SANDBOX_RUNTIME", "RED_CHECK_SKIP"):
                env.pop(name, None)
            identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]

            def git(*args: str) -> None:
                subprocess.run(["git", *args], cwd=tmp, env=env, check=True)

            Path(tmp, "Makefile").write_text("test:\n\t@true\n", encoding="utf-8")
            Path(tmp, "test_a.py").write_text("", encoding="utf-8")
            git("init", "-q", "-b", "main")
            git("add", "-A")
            git(*identity, "commit", "-qm", "x")
            git("update-ref", "refs/remotes/origin/main", "HEAD")
            git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
            git("checkout", "-qb", "fix/x")
            Path(tmp, "a.py").write_text("x = 1\n", encoding="utf-8")
            result = subprocess.run(
                [str(VERIFY)], cwd=tmp, env=env, capture_output=True, text=True, check=False
            )
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("no new or changed test", result.stderr)
        self.assertNotIn("verified tree", result.stdout)


if __name__ == "__main__":
    unittest.main()
