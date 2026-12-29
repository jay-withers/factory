"""red-check.py passes a change only when its tests fail without it."""

from __future__ import annotations

import importlib.util
import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1]
SCRIPT = SCRIPTS / "red-check.py"

OLD = "def double(x):\n    return x\n"
NEW = "def double(x):\n    return x * 2\n"
TEST = """import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import calc


class T(unittest.TestCase):
    def test_it(self):
        {}
"""
GOOD = TEST.format("self.assertEqual(calc.double(2), 4)")
VACUOUS = TEST.format("self.assertIsNotNone(calc.double(2))")


def load():
    spec = importlib.util.spec_from_file_location("red_check", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class RedCheckTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.pop("RED_CHECK_SKIP", None)
        self.git("init", "-q", "-b", "main")
        self.write("calc.py", OLD)
        self.write("tests/test_old.py", TEST.format("self.assertTrue(calc.double)"))
        self.git("add", "-A")
        self.git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "x")
        self.git("checkout", "-qb", "feat/double")

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.repo, env=self.env, check=True)

    def write(self, name, text):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def check(self, **env):
        result = subprocess.run(
            [str(SCRIPT), "--base", "main", str(self.repo)],
            env={**self.env, **env},
            capture_output=True,
            text=True,
            check=False,
        )
        return result.returncode, result.stdout + result.stderr

    def test_a_test_that_fails_on_the_old_code_passes_the_check(self):
        self.write("calc.py", NEW)
        self.write("tests/test_double.py", GOOD)
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertIn("fail without the change", out)

    def test_a_test_that_passes_on_the_old_code_is_refused(self):
        self.write("calc.py", NEW)
        self.write("tests/test_double.py", VACUOUS)
        code, out = self.check()
        self.assertEqual(code, 1, out)
        self.assertIn("pass without the change", out)

    def test_code_with_no_changed_test_is_refused(self):
        self.write("calc.py", NEW)
        code, out = self.check()
        self.assertEqual(code, 1, out)
        self.assertIn("no new or changed test", out)

    def test_a_reason_skips_the_check_and_is_shown(self):
        self.write("calc.py", NEW)
        code, out = self.check(RED_CHECK_SKIP="only a log message")
        self.assertEqual(code, 0, out)
        self.assertIn("only a log message", out)

    def test_a_blank_reason_does_not_skip(self):
        self.write("calc.py", NEW)
        self.assertEqual(self.check(RED_CHECK_SKIP=" ")[0], 1)

    def test_other_branch_types_are_not_checked(self):
        self.git("checkout", "-qb", "refactor/x")
        self.write("calc.py", NEW)
        self.assertEqual(self.check()[0], 0)

    def test_a_change_without_code_is_not_checked(self):
        self.write("README.md", "hello\n")
        self.assertEqual(self.check()[0], 0)

    def test_tests_that_fail_with_the_change_too_prove_nothing(self):
        self.write("calc.py", NEW)
        self.write("tests/test_double.py", TEST.format("self.fail('always')"))
        code, out = self.check()
        self.assertEqual(code, 1, out)
        self.assertIn("with the change too", out)

    def test_tests_of_a_new_module_pass_with_a_note(self):
        self.write("fresh.py", NEW)
        self.write("tests/test_fresh.py", GOOD.replace("calc", "fresh"))
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertIn("weak proof", out)

    def test_a_deleted_module_is_back_for_the_old_run(self):
        (self.repo / "calc.py").unlink()
        gone = "import unittest\nfrom pathlib import Path\n\n\nclass T(unittest.TestCase):\n"
        gone += "    def test_gone(self):\n        root = Path(__file__).resolve().parents[1]\n"
        gone += "        self.assertFalse((root / 'calc.py').exists())\n"
        self.write("tests/test_old.py", gone)
        code, out = self.check()
        self.assertEqual(code, 0, out)

    def test_a_shell_suite_goes_through_its_runner(self):
        self.write("say.sh", "echo new\n")
        self.write("tests/run.sh", 'cd "$(dirname "$0")/.." && . tests/say.test.sh && test_say\n')
        self.write("tests/say.test.sh", 'test_say() { [ "$(bash say.sh)" = new ]; }\n')
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertIn("fail without the change", out)

    def test_failing_only_on_a_missing_name_is_weak_proof(self):
        self.write("calc.py", OLD + "\n\ndef triple(x):\n    return x * 3\n")
        self.write("tests/test_triple.py", TEST.format("self.assertTrue(calc.triple(2))"))
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertIn("weak proof", out)

    def test_a_template_counts_as_code(self):
        self.write("templates/page.html", "<p>hi</p>\n")
        code, out = self.check()
        self.assertEqual(code, 1, out)
        self.assertIn("no new or changed test", out)

    def test_a_tooling_config_alone_does_not_count_as_code(self):
        self.write("vitest.config.ts", "export default {}\n")
        self.assertEqual(self.check()[0], 0)

    def test_a_repo_with_no_suite_is_not_checked(self):
        self.git("rm", "-qr", "tests")
        self.git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "y")
        self.git("branch", "-f", "main")
        self.write("calc.py", NEW)
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertIn("NOT CHECKED", out)

    def test_a_file_that_became_a_directory(self):
        (self.repo / "calc.py").unlink()
        self.write("calc.py/m.py", NEW)
        test = "import unittest\nfrom pathlib import Path\n\n\nclass T(unittest.TestCase):\n"
        test += "    def test_dir(self):\n        root = Path(__file__).resolve().parents[1]\n"
        test += "        self.assertTrue((root / 'calc.py').is_dir())\n"
        self.write("tests/test_old.py", test)
        code, out = self.check()
        self.assertEqual(code, 0, out)

    def test_stopping_it_stops_the_tests_and_removes_the_copy(self):
        self.write("calc.py", NEW)
        body = "import time; open(PID, 'w').write(str(__import__('os').getpid())); time.sleep(60)"
        with tempfile.TemporaryDirectory() as tmp:
            pid = Path(tmp, "pid")
            self.write("tests/test_slow.py", TEST.format(body.replace("PID", repr(str(pid)))))
            proc = subprocess.Popen(
                [str(SCRIPT), "--base", "main", str(self.repo)],
                env={**self.env, "TMPDIR": tmp},
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            deadline = time.monotonic() + 20
            while not (pid.is_file() and pid.read_text()) and time.monotonic() < deadline:
                time.sleep(0.05)
            proc.terminate()
            proc.wait(timeout=20)
            child = Path("/proc", pid.read_text(), "stat")
            time.sleep(0.2)
            alive = child.exists() and child.read_text().split()[2] != "Z"
            if alive:
                os.kill(int(pid.read_text()), 9)
            self.assertFalse(alive)
            self.assertEqual(list(Path(tmp).glob("red-check-*")), [])

    def test_the_worktree_is_left_alone(self):
        self.write("calc.py", NEW)
        self.write("tests/test_double.py", GOOD)
        self.check()
        self.assertEqual((self.repo / "calc.py").read_text(), NEW)
        self.assertFalse(subprocess.run(
            ["git", "diff", "--cached", "--name-only"],
            cwd=self.repo, env=self.env, capture_output=True, check=True,
        ).stdout)


class ClassifyTests(unittest.TestCase):
    def test_test_files_are_told_from_code(self):
        rc = load()
        tests = (
            "tests/test_a.py", "tests/conftest.py", "internal/checks/a_test.go",
            "internal/checks/testdata/x.json", "tests/a.test.ts",
            "app/tests/Obsview.Tests/ATests.cs", "scripts/test-prune.sh",
        )
        for path in tests:
            self.assertTrue(rc.is_test(path), path)
        for path in ("src/app/main.py", "internal/checks/a.go", "src/contest.py", "app/src/A.cs"):
            self.assertFalse(rc.is_test(path), path)

    def test_browser_tests_are_not_run(self):
        self.assertIsNone(load().runner("tests/e2e/test_page.py"))

    def test_only_the_changed_python_tests_are_picked(self):
        old = "def test_a():\n    assert 1\n\n\nclass TestB:\n    def test_c(self):\n        assert 1\n"
        new = old.replace("        assert 1", "        assert 2") + "\n\ndef test_d():\n    pass\n"
        rc = load()
        self.assertEqual(rc.changed_tests("t.py", old, new), ["t.py::TestB::test_c", "t.py::test_d"])
        self.assertEqual(rc.changed_tests("t.py", old, "import os\n" + old), ["t.py"])
        self.assertEqual(rc.changed_tests("t.py", "", new), ["t.py"])

    def test_a_changed_case_list_runs_the_whole_file(self):
        old = "CASES = [1]\n\n\ndef test_a():\n    assert 1\n"
        new = old.replace("[1]", "[1, 2]").replace("assert 1", "assert 2")
        self.assertEqual(load().changed_tests("t.py", old, new), ["t.py"])

    def test_a_helper_class_is_never_picked_as_a_test(self):
        old = "class Fake:\n    def test_x(self):\n        return 1\n\n\ndef test_a():\n    assert 1\n"
        new = old.replace("return 1", "return 2").replace("assert 1", "assert 2")
        self.assertEqual(load().changed_tests("t.py", old, new), ["t.py"])

    def test_split_dotnet_test_classes_are_run(self):
        self.assertEqual(load().runner("app/tests/O.Tests/RoutesTests.Pages.cs"), "dotnet")

    def test_a_hang_on_the_old_code_is_a_failure(self):
        self.assertEqual(load().unittest_result(124, "timed out"), "red")

    def test_skipped_tests_do_not_count_as_passes(self):
        rc = load()
        self.assertEqual(rc.unittest_result(0, "Ran 2 tests in 0.1s\n\nOK (skipped=2)"), "none")
        self.assertEqual(rc.unittest_result(0, "Ran 2 tests in 0.1s\n\nOK (skipped=1)"), "green")
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp, "r.xml")
            report.write_text("<s><testcase><skipped/></testcase></s>")
            self.assertEqual(rc.pytest_result(0, report), "none")
            report.write_text("<s><testcase><skipped/></testcase><testcase/></s>")
            self.assertEqual(rc.pytest_result(0, report), "green")

    def test_vitest_files_run_once_per_package(self):
        rc = load()
        with tempfile.TemporaryDirectory() as tmp:
            for name in "pq":
                Path(tmp, name).mkdir()
                Path(tmp, name, "package.json").write_text("{}")
            with mock.patch.object(rc, "run", return_value=(1, "")) as run:
                rc.run_vitest(Path(tmp), ["p/a.test.ts", "q/b.test.ts"])
        self.assertEqual([c.args[1].name for c in run.call_args_list], ["p", "q"])

    def test_go_build_failure_is_not_a_test_failure(self):
        rc = load()
        self.assertEqual(rc.go_result(1, '{"Action":"fail","Package":"p"}'), "load")
        self.assertEqual(rc.go_result(1, '{"Action":"fail","Package":"p","Test":"TestA"}'), "red")
        self.assertEqual(rc.go_result(0, '{"Action":"pass","Package":"p","Test":"TestA"}'), "green")

    def test_dotnet_compile_error_is_not_a_test_failure(self):
        rc = load()
        self.assertEqual(rc.dotnet_result(1, "A.cs(1,2): error CS0103: no such name"), "load")
        self.assertEqual(rc.dotnet_result(2, "failed: 1"), "red")
        self.assertEqual(rc.dotnet_result(0, ""), "green")
        self.assertEqual(rc.dotnet_result(0, "  Obsview.Tests  Total: 0"), "none")


if __name__ == "__main__":
    unittest.main()
