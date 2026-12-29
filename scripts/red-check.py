#!/usr/bin/env python3
"""Check that a change's tests fail without it.

Runs the new and changed tests against the base branch's code, in a scratch copy: at least
one must fail there, and pass with the change. Only `feat/` and `fix/` branches that change
code are checked. RED_CHECK_SKIP="<why>" skips it, and the reason goes in the PR body.
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path, PurePosixPath

# Not .css: how a page looks is for the ux review.
CODE = {".py", ".go", ".ts", ".tsx", ".js", ".mjs", ".cs", ".cshtml", ".razor", ".sh"}
CODE |= {".html", ".jinja", ".j2", ".sql"}
TEST_DIRS = {"tests", "test", "testdata", "fixtures", "__tests__"}
TEST_NAME = re.compile(
    r"^(test_.*\.py|.*_test\.(py|go)|conftest\.py|.*\.(test|spec)\.\w+|.*Tests?(\.\w+)*\.cs|test-.*\.sh)$"
)
# Kept from the change in the old copy, or its tests couldn't import a new dependency.
MANIFEST = re.compile(
    r"^(pyproject\.toml|uv\.lock|package(-lock)?\.json|go\.(mod|sum)|.*\.(csproj|slnx|props)"
    r"|global\.json|mise\.toml|Makefile|vitest\.config\.\w+|tsconfig\.json)$"
)
# The code isn't there yet, which says nothing about whether the test checks what it does.
MISSING = re.compile(
    r"^\S*(NameError|ImportError|ModuleNotFoundError|AttributeError: (?!'NoneType')"
    r"|TypeError: .*unexpected keyword argument)"
)
TIMEOUT = 600


def is_test(path: str) -> bool:
    p = PurePosixPath(path)
    return bool(TEST_DIRS & set(p.parts[:-1]) or TEST_NAME.match(p.name))


def is_code(path: str) -> bool:
    p = PurePosixPath(path)
    return p.suffix in CODE and not is_test(path) and not MANIFEST.match(p.name)


def runner(path: str) -> str | None:
    """Which runner takes this test file; None for helpers, and browser tests, which only CI runs."""
    p = PurePosixPath(path)
    if any(part.startswith("e2e") for part in p.parts):
        return None
    if re.match(r"(test_.*|.*_test)\.py$", p.name):
        return "python"
    if p.name.endswith("_test.go"):
        return "go"
    if re.search(r"\.(test|spec)\.[tj]sx?$", p.name):
        return "vitest"
    if re.search(r"Tests?(\.\w+)*\.cs$", p.name):
        return "dotnet"
    if re.search(r"(\.test\.sh|^test.*\.sh)$", p.name):
        return "shell"
    return None


def changed_tests(path: str, old: str, new: str) -> list[str]:
    """pytest ids of the tests that differ, or the whole file when it's new or anything else in it does."""

    def split(source: str) -> tuple[dict[str, str], str]:
        found, rest = {}, []
        for node in ast.parse(source).body:
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                continue
            if isinstance(node, ast.ClassDef):
                # Others aren't collected, and pytest runs nothing if given one's name.
                if not (node.name.startswith("Test") or "Test" in "".join(map(ast.dump, node.bases))):
                    rest.append(ast.dump(node))
                    continue
                prefix, members = f"{path}::{node.name}", node.body
            else:
                prefix, members = path, [node]
            others = []
            for member in members:
                function = isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef))
                if function and member.name.startswith("test"):
                    found[f"{prefix}::{member.name}"] = ast.dump(member)
                else:
                    others.append(member)
            if isinstance(node, ast.ClassDef):
                node.body = others
                rest.append(ast.dump(node))
            else:
                rest += map(ast.dump, others)
        return found, "\n".join(rest)

    if not old:
        return [path]
    try:
        (before, old_rest), (after, new_rest) = split(old), split(new)
    except SyntaxError:
        return [path]
    if old_rest != new_rest:
        return [path]
    return [name for name, body in after.items() if before.get(name) != body] or [path]


# --- Running. Each returns "red" (a test failed), "load" (only for want of a module or name),
# "green", or "none" (nothing ran).


def run(cmd: list[str], cwd: Path) -> tuple[int, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("VIRTUAL_ENV", "GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE")
    }
    env |= {"MISE_TRUSTED_CONFIG_PATHS": tempfile.gettempdir(), "PYTHONDONTWRITEBYTECODE": "1"}
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            start_new_session=True,
        )
    except FileNotFoundError as err:
        return 127, str(err)
    try:
        out, _ = proc.communicate(timeout=TIMEOUT)
    except BaseException as err:
        os.killpg(proc.pid, signal.SIGKILL)
        out, _ = proc.communicate()
        if not isinstance(err, subprocess.TimeoutExpired):
            raise
        return 124, out + f"\ntimed out after {TIMEOUT}s"
    return proc.returncode, out


def up_to(root: Path, path: str, pattern: str) -> Path | None:
    """The nearest directory above `path`, within `root`, holding a file matching `pattern`."""
    here = (root / path).parent
    while True:
        if any(here.glob(pattern)):
            return here
        if here == root:
            return None
        here = here.parent


def unittest_result(code: int, out: str) -> str:
    if code == 0:
        ran = re.search(r"^Ran (\d+) test", out, re.M)
        skipped = re.search(r"^OK \(.*skipped=(\d+)", out, re.M)
        return "none" if ran and skipped and ran[1] == skipped[1] else "green"
    if code == 124:
        return "red"
    failures = [
        block for block in re.split(r"^={70}\n", out, flags=re.M) if block.startswith(("FAIL:", "ERROR:"))
    ]
    if not failures:
        return "none"
    for failure in failures:
        errors = re.findall(r"^\w[\w.]*(?:Error|Exception)\b.*$", failure, re.M)
        if "_FailedTest" not in failure and not (errors and MISSING.match(errors[-1])):
            return "red"
    return "load"


def pytest_result(code: int, report: Path) -> str:
    if code == 124:
        return "red"
    if not report.is_file():
        return "none"
    root = ET.parse(report).getroot()
    failures = root.findall(".//failure")
    if any(not MISSING.match(failure.get("message", "")) for failure in failures):
        return "red"
    if failures or root.find(".//error") is not None:
        return "load"
    ran = any(case.find("skipped") is None for case in root.iter("testcase"))
    return "green" if ran else "none"


def go_result(code: int, out: str) -> str:
    if code == 0:
        return "green"
    if code in (124, 127):
        return "red" if code == 124 else "none"
    for line in out.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("Action") == "fail" and event.get("Test"):
            return "red"
    return "load"


def dotnet_result(code: int, out: str) -> str:
    if re.search(r"\bTotal: 0\b", out):
        return "none"
    if code == 0:
        return "green"
    if code == 127:
        return "none"
    return "load" if re.search(r"\berror [A-Z]+\d+", out) else "red"


def vitest_result(code: int, report: Path) -> str:
    if code == 124:
        return "red"
    if not report.is_file():
        return "none"
    data = json.loads(report.read_text(encoding="utf-8"))
    if data.get("numFailedTests"):
        return "red"
    if data.get("numFailedTestSuites"):
        return "load"
    return "green" if data.get("numTotalTests") else "none"


def shell_result(code: int) -> str:
    return "green" if code == 0 else "none" if code == 127 else "red"


def run_python(root: Path, files: list[str]) -> tuple[str, str]:
    results, output = [], ""
    projects = defaultdict(list)
    for file in files:
        projects[up_to(root, file, "pyproject.toml")].append(file)
    for project, group in projects.items():
        if project:
            with tempfile.TemporaryDirectory() as tmp:
                report = Path(tmp) / "report.xml"
                code, out = run(
                    ["uv", "run", "--all-extras", "pytest", "-q", "--continue-on-collection-errors"]
                    + [f"--junitxml={report}", *(str(root / f) for f in group)],
                    project,
                )
                results.append(pytest_result(code, report))
            output += out
            continue
        for file in sorted({f.partition("::")[0] for f in group}):
            path = root / file
            code, out = run(
                [sys.executable, "-m", "unittest", "discover", "-s", str(path.parent)]
                + ["-p", path.name],
                root,
            )
            results.append(unittest_result(code, out))
            output += out
    return worst(results), output


def run_go(root: Path, files: list[str]) -> tuple[str, str]:
    results, output = [], ""
    for directory in sorted({str(PurePosixPath(f).parent) for f in files}):
        module = up_to(root, f"{directory}/x", "go.mod") or root
        package = "./" + str((root / directory).relative_to(module))
        code, out = run(["go", "test", "-json", package], module)
        results.append(go_result(code, out))
        output += out
    return worst(results), output


def run_vitest(root: Path, files: list[str]) -> tuple[str, str]:
    results, output = [], ""
    projects = defaultdict(list)
    for file in files:
        projects[up_to(root, file, "package.json") or root].append(file)
    for project, group in projects.items():
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "report.json"
            code, out = run(
                ["npx", "--no-install", "vitest", "run", "--reporter=json"]
                + [f"--outputFile={report}"]
                + [str((root / f).relative_to(project)) for f in group],
                project,
            )
            results.append(vitest_result(code, report))
            output += out
    return worst(results), output


def run_dotnet(root: Path, files: list[str]) -> tuple[str, str]:
    results, output = [], ""
    projects = defaultdict(list)
    for file in files:
        projects[up_to(root, file, "*.csproj")].append(PurePosixPath(file).name.split(".")[0])
    for project, classes in projects.items():
        if not project:
            results.append("none")
            continue
        cwd = up_to(root, str((project / "x").relative_to(root)), "global.json") or project
        filters = [arg for name in sorted(set(classes)) for arg in ("-class", f"*.{name}")]
        # Not `dotnet test`: it talks to the tests over a Unix socket, which the sandbox blocks.
        code, out = run(["dotnet", "run", "--project", str(project), "--", *filters], cwd)
        results.append(dotnet_result(code, out))
        output += out
    return worst(results), output


def run_shell(root: Path, files: list[str]) -> tuple[str, str]:
    # A suite with a run.sh keeps its tests in functions, which do nothing run directly.
    scripts = set()
    for file in files:
        suite = (root / file).parent / "run.sh"
        scripts.add(suite if suite.is_file() else root / file)
    results, output = [], ""
    for script in sorted(scripts):
        code, out = run(["bash", str(script)], root)
        results.append(shell_result(code))
        output += out
    return worst(results), output


RUNNERS = {
    "python": run_python,
    "go": run_go,
    "vitest": run_vitest,
    "dotnet": run_dotnet,
    "shell": run_shell,
}


def worst(results: list[str]) -> str:
    return next((r for r in ("red", "load", "green") if r in results), "none")


# --- The two copies.


def git(top: Path, *args: str, env: dict[str, str] | None = None) -> str:
    return subprocess.run(
        ["git", "-C", str(top), *args], env=env, capture_output=True, text=True, check=True
    ).stdout


def worktree_tree(top: Path) -> str:
    """The worktree as a tree, untracked files included, leaving the real index alone."""
    with tempfile.TemporaryDirectory() as tmp:
        index = Path(tmp) / "index"
        real = top / git(top, "rev-parse", "--git-path", "index").strip()
        if real.is_file():
            shutil.copy(real, index)
        env = {**os.environ, "GIT_INDEX_FILE": str(index)}
        git(top, "add", "-A", env=env)
        return git(top, "write-tree", env=env).strip()


def put(top: Path, treeish: str, paths: list[str], copy: Path) -> None:
    """Make `paths` in the copy what they are in `treeish`, gone if they aren't in it."""
    for path in paths:
        target = copy / path
        if target.is_dir() and not target.is_symlink():
            shutil.rmtree(target)
        elif os.path.lexists(target):
            target.unlink()
        # An empty directory left behind could stand where the other tree has a file.
        for parent in target.relative_to(copy).parents:
            if parent.name and (copy / parent).is_dir() and not any((copy / parent).iterdir()):
                (copy / parent).rmdir()
    listed = git(top, "ls-tree", "-r", "-z", "--name-only", treeish).split("\0")
    present = sorted(set(paths) & set(listed))
    if present:
        extract(top, treeish, copy, present)


def extract(top: Path, treeish: str, copy: Path, paths: list[str]) -> None:
    archive = subprocess.run(
        ["git", "--literal-pathspecs", "-C", str(top), "archive", "--format=tar", treeish, *paths],
        capture_output=True,
        check=True,
    ).stdout
    subprocess.run(["tar", "-x", "-C", str(copy)], input=archive, check=True)


def link_node_modules(top: Path, copy: Path) -> None:
    for manifest in copy.rglob("package.json"):
        modules = top / manifest.parent.relative_to(copy) / "node_modules"
        if modules.is_dir():
            (manifest.parent / "node_modules").symlink_to(modules)


def refuse(message: str) -> int:
    print(f"red-check: {message}", file=sys.stderr)
    print(
        'If that is right for this change, set RED_CHECK_SKIP="<why>" and put the reason in '
        "the PR body.",
        file=sys.stderr,
    )
    return 1


def check(top: Path, base: str) -> int:
    branch = git(top, "branch", "--show-current").strip()
    if not re.match(r"(feat|fix)/", branch):
        print(f"    {branch or 'detached HEAD'}: only feat/ and fix/ branches are checked")
        return 0

    tree = worktree_tree(top)
    changed = git(top, "diff", "--name-only", "--no-renames", "-z", base, tree)
    paths = [p for p in changed.split("\0") if p]
    if not any(is_code(p) for p in paths):
        print("    no code changed")
        return 0

    reason = os.environ.get("RED_CHECK_SKIP", "").strip()
    if reason:
        print(f"    SKIPPED: {reason}")
        return 0

    kept = git(top, "diff", "--name-only", "--no-renames", "--diff-filter=d", "-z", base, tree)
    tests = [p for p in kept.split("\0") if p and is_test(p)]
    in_change = git(top, "ls-tree", "-r", "-z", "--name-only", tree).split("\0")
    if not any(runner(p) for p in in_change if p):
        print("    NOT CHECKED: this repo has no tests to run")
        return 0
    if not tests:
        return refuse("the code changed but no new or changed test covers it.")
    groups = defaultdict(list)
    for path in tests:
        if kind := runner(path):
            groups[kind].append(path)
    if "python" in groups:
        in_base = set(git(top, "ls-tree", "-r", "-z", "--name-only", base).split("\0"))
        groups["python"] = [
            name
            for path in groups["python"]
            for name in changed_tests(
                path,
                git(top, "show", f"{base}:{path}") if path in in_base else "",
                git(top, "show", f"{tree}:{path}"),
            )
        ]
    if not groups:
        print(f"    NOT CHECKED: nothing here can run {', '.join(tests)}")
        return 0

    reverted = [p for p in paths if not is_test(p) and not MANIFEST.match(PurePosixPath(p).name)]
    with tempfile.TemporaryDirectory(prefix="red-check-") as tmp:
        copy = Path(tmp).resolve()
        extract(top, tree, copy, ["."])
        subprocess.run(["git", "init", "-q", str(copy)], check=True)
        link_node_modules(top, copy)

        put(top, base, reverted, copy)
        old = {kind: RUNNERS[kind](copy, files) for kind, files in groups.items()}
        result = worst([outcome for outcome, _ in old.values()])
        names = "\n  ".join(p for files in groups.values() for p in files)
        if result == "green":
            return refuse(
                "these tests all pass without the change, so they don't prove it:\n  " + names
            )
        if result == "none":
            print(f"    NOT CHECKED: no test ran in\n  {names}")
            print("\n".join(out[-2000:] for _, out in old.values()))
            return 0

        put(top, tree, reverted, copy)
        for kind, (outcome, _) in old.items():
            if outcome != result:
                continue
            new, out = RUNNERS[kind](copy, groups[kind])
            if new != "green":
                print(out[-4000:], file=sys.stderr)
                return refuse(
                    f"the {kind} tests fail in a clean copy with the change too, so failing "
                    "without it proves nothing."
                )

    if result == "load":
        print(
            "    without the change the new tests fail only on a missing module or name: weak proof."
            " Check each one asserts the behaviour."
        )
    else:
        print("    the new tests fail without the change, and pass with it")
    return 0


def main() -> int:
    # So a stopped verify still removes the scratch copy and kills the tests.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, help="commit the change starts from")
    parser.add_argument("dir", nargs="?", default=".")
    args = parser.parse_args()
    top = Path(git(Path(args.dir), "rev-parse", "--show-toplevel").strip())
    return check(top, args.base)


if __name__ == "__main__":
    sys.exit(main())
