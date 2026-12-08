"""Tests for scripts/sandbox-denies.py."""

import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "sandbox-denies.py"
spec = importlib.util.spec_from_file_location("sandbox_denies", SCRIPT)
denies = importlib.util.module_from_spec(spec)
spec.loader.exec_module(denies)


class SandboxDeniesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.settings = Path(self.root) / ".claude" / "settings.local.json"
        self.settings.parent.mkdir()
        (Path(self.root) / "repos").mkdir()

    def clone(self, name):
        (Path(self.root) / "repos" / name / ".git").mkdir(parents=True)

    def entries(self, *names):
        return [f"{self.root}/repos/{n}/.git/{leaf}" for n in names for leaf in ("hooks", "config")]

    def write(self, settings):
        self.settings.write_text(json.dumps(settings, indent=2) + "\n")

    def run_main(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = denies.main([self.root])
        return code, out.getvalue(), err.getvalue()

    def read(self):
        return json.loads(self.settings.read_text())

    def test_no_settings_file_is_left_absent(self):
        self.settings.unlink(missing_ok=True)
        self.clone("alpha")
        self.assertEqual(self.run_main(), (0, "", ""))
        self.assertFalse(self.settings.exists())

    def test_no_sandbox_key_is_left_untouched(self):
        self.clone("alpha")
        self.write({"permissions": {"allow": []}})
        before = self.settings.read_text()
        self.assertEqual(self.run_main(), (0, "", ""))
        self.assertEqual(self.settings.read_text(), before)

    def test_generates_entries_for_clones_only(self):
        self.clone("beta")
        self.clone("alpha")
        (Path(self.root) / "repos" / "no-git").mkdir()
        gitfile = Path(self.root) / "repos" / "gitfile"
        gitfile.mkdir()
        (gitfile / ".git").write_text("gitdir: elsewhere\n")
        self.write({"sandbox": {"enabled": True}})
        code, out, _ = self.run_main()
        self.assertEqual(code, 0)
        self.assertEqual(out, "sandbox: denyWrite now covers 2 clones\n")
        self.assertEqual(self.read()["sandbox"]["filesystem"]["denyWrite"], self.entries("alpha", "beta"))

    def test_keeps_hand_added_entries_and_drops_stale_generated_ones(self):
        self.clone("alpha")
        hand = ["/etc/thing", f"{self.root}/repos/alpha/README.md", f"{self.root}/.claude/settings.json"]
        stale = self.entries("gone")
        self.write({"sandbox": {"filesystem": {"denyWrite": [hand[0], *stale, hand[1], hand[2]]}}})
        self.run_main()
        self.assertEqual(self.read()["sandbox"]["filesystem"]["denyWrite"], hand + self.entries("alpha"))

    def test_preserves_other_keys_and_order(self):
        self.clone("alpha")
        self.write(
            {
                "z": 1,
                "sandbox": {"enabled": True, "filesystem": {"allowWrite": ["/x"]}, "network": {}},
                "a": [2],
            }
        )
        self.run_main()
        data = self.read()
        self.assertEqual(list(data), ["z", "sandbox", "a"])
        self.assertEqual(list(data["sandbox"]), ["enabled", "filesystem", "network"])
        self.assertEqual(list(data["sandbox"]["filesystem"]), ["allowWrite", "denyWrite"])
        self.assertEqual(data["sandbox"]["filesystem"]["allowWrite"], ["/x"])
        self.assertTrue(self.settings.read_text().endswith("}\n"))

    def test_no_write_when_unchanged(self):
        self.clone("alpha")
        self.write({"sandbox": {"filesystem": {"denyWrite": self.entries("alpha")}}})
        os.utime(self.settings, ns=(1_000_000_000, 1_000_000_000))
        self.assertEqual(self.run_main(), (0, "", ""))
        self.assertEqual(self.settings.stat().st_mtime_ns, 1_000_000_000)
        self.assertEqual(sorted(p.name for p in self.settings.parent.iterdir()), ["settings.local.json"])

    def test_invalid_json_warns_and_leaves_file(self):
        self.clone("alpha")
        self.settings.write_text('{"sandbox": {')
        code, out, err = self.run_main()
        self.assertEqual((code, out), (0, ""))
        self.assertIn("not valid JSON", err)
        self.assertEqual(self.settings.read_text(), '{"sandbox": {')

    def test_malformed_deny_write_warns_and_leaves_file(self):
        self.clone("alpha")
        self.write({"sandbox": {"filesystem": {"denyWrite": "oops"}}})
        before = self.settings.read_text()
        code, _, err = self.run_main()
        self.assertEqual(code, 0)
        self.assertIn("malformed", err)
        self.assertEqual(self.settings.read_text(), before)

    def test_runs_as_a_script(self):
        self.clone("alpha")
        self.write({"sandbox": {}})
        result = subprocess.run([sys.executable, str(SCRIPT), self.root], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "sandbox: denyWrite now covers 1 clones\n")
        self.assertTrue(os.access(SCRIPT, os.X_OK))


if __name__ == "__main__":
    unittest.main()
