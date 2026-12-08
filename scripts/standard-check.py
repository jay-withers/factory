#!/usr/bin/env python3
"""Check every clone against docs/repo-standard.md.

    scripts/standard-check.py [--repos DIR] [--summary] [REPO ...]

Reads each repo under DIR (default: repos/ of the main checkout) and prints
one line per way it falls short of the standard, as `repo: rule: detail`.
Only file-level facts are checked: no network, no git history. With REPO
names, only those repos; with --summary, one line saying how many findings
in how many repos (what the session sync hook prints).

What a check can't tell from the files (prose, design, whether an exception
is still deliberate) stays the reader's job. The deliberate exceptions the
standard names are in EXCEPTIONS below, each with the doc section that says
so: change the doc and this together.

Exit status: 0 when nothing is found, 1 when something is, 2 when there are
no clones to read.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Repos left out whole. Their drift is listed under "Known drift" in the doc.
SKIP = {
    "git-demo": "the deliberate exception to all of it (Every repo)",
    "terraform-root-aks": "parked (Known drift)",
    "market-agent": "paused (Known drift)",
}

# repo -> rules it is excused from, and why (the doc section that says so).
EXCEPTIONS: dict[str, dict[str, str]] = {
    "toolchain": {
        "files:mise.toml": "it installs mise (Every repo)",
        "files:mise.lock": "it installs mise (Every repo)",
    },
    "renovate": {
        "renovate-extends": "it is the preset, so it extends itself as local> (Every repo)",
    },
    "azure-landingzone": {
        "tf-standards-script": "one directory per component (Roots that differ on purpose)",
    },
}

REQUIRED_FILES = [
    "README.md", "CLAUDE.md", "LICENSE", "Makefile", ".pre-commit-config.yaml",
    "commitlint.config.js", "renovate.json", "mise.toml", "mise.lock",
    ".vscode/extensions.json", ".editorconfig", ".gitattributes",
]
BASE_HOOKS = [
    "trailing-whitespace", "end-of-file-fixer", "mixed-line-ending", "check-yaml",
    "check-merge-conflict", "check-case-conflict", "check-symlinks",
    "check-added-large-files", "forbid-new-submodules",
    "check-shebang-scripts-are-executable", "gitleaks", "actionlint",
    "shellcheck", "commitlint", "no-commit-to-branch",
]
MAKE_TARGETS = ["help", "install", "lint"]
APP_TARGETS = [
    "run", "test", "typecheck", "build", "deploy", "deployed-tag", "smoke",
    "secrets", "logs", "url",
]
DECISIONS_HEADING = "## Decisions not to re-litigate"
WORKFLOW_PREFIXES = ("ci-", "cd-", "schedule-", "manual-")
REQUIRED_TF_VERSION = ">= 1.9"
# Shared workflows that take a Terraform state lock.
LOCKING_WORKFLOWS = {"terraform-deploy.yml"}

SHA_PIN = re.compile(r"^[0-9a-f]{40}$")
REV = re.compile(r"^\s*rev:\s*['\"]?([^\s'\"#]+)['\"]?\s*(#\s*\S+)?")
HOOK_ID = re.compile(r"^\s*-\s*id:\s*([\w.-]+)")
MAKE_TARGET = re.compile(r"^([A-Za-z0-9_.-]+)\s*:(?!=)")
USES_WORKFLOWS = re.compile(
    r"uses:\s*jay-withers/workflows/\S+@(\S+)(?:\s*#\s*(\S+))?"
)
TOP_KEY = re.compile(r"^([A-Za-z_][\w-]*):")
KEY = re.compile(r"^( +)([A-Za-z_][\w-]*):")
USES = re.compile(r"^\s*(?:-\s*)?uses:\s*['\"]?([^\s'\"#]+)['\"]?\s*(#\s*\S+)?")
DIGEST = re.compile(r"@sha256:[0-9a-f]{64}$")
DOCKERFILE = re.compile(r"^(Dockerfile(\.(?!md$)[^/]+)?|[^/]+\.Dockerfile)$")
FROM = re.compile(r"^\s*FROM\s+((?:--\S+\s+)*)(\S+)(?:\s+AS\s+(\S+))?", re.I)
ARG = re.compile(r"^\s*ARG\s+(\w+)=['\"]?([^'\"\s]*)", re.I)
ARG_REF = re.compile(r"\$\{?(\w+)\}?")
MODULE = re.compile(r'^\s*module\s+"[^"]*"\s*\{', re.M)
MODULE_SOURCE = re.compile(r'^[ \t]*source[ \t]*=[ \t]*"([^"]*)"(.*)$', re.M)
MODULE_VERSION = re.compile(r"^[ \t]*version[ \t]*=", re.M)
# Exactly the form jay-withers/renovate's custom manager reads: a SHA pin in
# any other form is never moved, since the terraform manager's copy is off.
GITHUB_SOURCE = "git::https://github.com/"
GIT_SHA_SOURCE = re.compile(r"^git::https://github\.com/[^/\"?]+/[^/\"?]+?(\.git)?(//[^?\"]*)?\?ref=[0-9a-f]{40}$")
VERSION_COMMENT = re.compile(r"^[ \t]*#[ \t]*v?[0-9]")
CKV_TF_1_SKIP = re.compile(r"#\s*checkov:skip=CKV_TF_1\b")
# Dependencies and tool caches, never the repo's own files.
NOT_OURS = {".git", "node_modules", ".terraform", ".venv"}
REQUIRED_VERSION = re.compile(r'required_version\s*=\s*"([^"]*)"')
PROVIDER_VERSION = re.compile(r'\bversion\s*=\s*"([^"]*)"')


def read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


# --- Every repo ------------------------------------------------------------


def check_files(repo: Path) -> list[tuple[str, str]]:
    return [(f"files:{name}", f"{name} missing") for name in REQUIRED_FILES
            if not (repo / name).exists()]


def make_targets(text: str) -> set[str]:
    return {m.group(1) for line in text.splitlines() if (m := MAKE_TARGET.match(line))}


def check_makefile(repo: Path) -> list[tuple[str, str]]:
    text = read(repo / "Makefile")
    if not text:
        return []
    found = []
    missing = [t for t in MAKE_TARGETS if t not in make_targets(text)]
    if missing:
        found.append(("makefile-targets", "no " + ", ".join(missing) + " target"))
    if not re.search(r"^\.DEFAULT_GOAL\s*:?=\s*help\s*$", text, re.M):
        found.append(("makefile-default", "`make` alone doesn't print help (.DEFAULT_GOAL := help)"))
    return found


def check_pre_commit(repo: Path) -> list[tuple[str, str]]:
    text = read(repo / ".pre-commit-config.yaml")
    if not text:
        return []
    found = []
    for n, line in enumerate(text.splitlines(), 1):
        if m := REV.match(line):
            if not SHA_PIN.match(m.group(1)) or not m.group(2):
                found.append(("pre-commit-pin", f"line {n}: rev {m.group(1)} is not a SHA with its tag as a comment"))
    hooks = {m.group(1) for line in text.splitlines() if (m := HOOK_ID.match(line))}
    missing = [h for h in BASE_HOOKS if h not in hooks]
    if missing:
        found.append(("pre-commit-hooks", "missing " + ", ".join(missing)))
    return found


def check_renovate(repo: Path) -> list[tuple[str, str]]:
    text = read(repo / "renovate.json")
    if not text:
        return []
    try:
        config = json.loads(text)
    except json.JSONDecodeError as e:
        return [("renovate-json", f"renovate.json doesn't parse: {e}")]
    found = []
    if "github>jay-withers/renovate" not in config.get("extends", []):
        found.append(("renovate-extends", "doesn't extend github>jay-withers/renovate"))
    if "regexManagers" in config:
        found.append(("renovate-managers", "uses the deprecated regexManagers; rename to customManagers"))
    return found


def commitlint_body(text: str) -> str:
    """The config with comments, whitespace, quote style and module form dropped."""
    text = re.sub(r"(?m)^\s*//[^\n]*", "", text)
    text = re.sub(r"\s+", "", text).replace("'", '"').rstrip(";")
    text = text.replace(",}", "}").replace(",]", "]")
    for prefix in ("module.exports=", "exportdefault"):
        if text.startswith(prefix):
            return text[len(prefix):]
    return text


def check_commitlint(repo: Path, canonical: str | None) -> list[tuple[str, str]]:
    text = read(repo / "commitlint.config.js")
    if not text or canonical is None:
        return []
    if commitlint_body(text) != commitlint_body(canonical):
        return [("commitlint", "commitlint.config.js isn't template-repo-base's (an ES module form is fine)")]
    return []


def check_claude_md(repo: Path) -> list[tuple[str, str]]:
    text = read(repo / "CLAUDE.md")
    if text and DECISIONS_HEADING not in [line.rstrip() for line in text.splitlines()]:
        return [("claude-decisions", f"CLAUDE.md has no `{DECISIONS_HEADING}` heading")]
    return []


# --- Workflows -------------------------------------------------------------


def workflow_jobs(text: str) -> dict[str, set[str]]:
    """Each job's own keys, from the block-style YAML every repo uses."""
    jobs: dict[str, set[str]] = {}
    in_jobs, current = False, None
    job_indent = key_indent = None  # whatever width the file uses
    for line in text.splitlines():
        if m := TOP_KEY.match(line):
            in_jobs, current = m.group(1) == "jobs", None
            continue
        if not in_jobs or not (m := KEY.match(line)):
            continue
        indent, key = len(m.group(1)), m.group(2)
        if job_indent is None:
            job_indent = indent
        if indent == job_indent:
            current = key
            jobs[current] = set()
        elif current and indent > job_indent:
            if key_indent is None:
                key_indent = indent
            if indent == key_indent:
                jobs[current].add(key)
    return jobs


def workflow_triggers(text: str) -> set[str]:
    """The event names under `on:` (block form, or the inline list/scalar)."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if m := re.match(r"^(?:on|\"on\"|'on'):\s*(.*)$", line):
            inline = m.group(1).split("#")[0].strip()
            if inline:
                return set(re.findall(r"[\w-]+", inline))
            events = set()
            for sub in lines[i + 1:]:
                if TOP_KEY.match(sub):
                    break
                if ev := re.match(r"^  ([\w-]+):", sub):
                    events.add(ev.group(1))
            return events
    return set()


def is_reusable_only(text: str) -> bool:
    """A shared workflow other repos call: named for what it does, not when."""
    return workflow_triggers(text) == {"workflow_call"}


def check_workflows(repo: Path) -> list[tuple[str, str]]:
    found = []
    tags: dict[str, list[str]] = {}
    for path in sorted((repo / ".github" / "workflows").glob("*.y*ml")):
        name, text = path.name, read(path)
        if not name.startswith(WORKFLOW_PREFIXES) and not name.startswith("_") \
                and not is_reusable_only(text):
            found.append(("workflow-name", f"{name}: not ci-/cd-/schedule-/manual-"))
        if name.startswith("cd-") and re.search(r"^\s+schedule:", text, re.M) \
                and not re.search(r"^\s+(push|workflow_call|workflow_run):", text, re.M):
            found.append(("workflow-name", f"{name}: runs only on a cron, so schedule-"))
        top = {m.group(1) for line in text.splitlines() if (m := TOP_KEY.match(line))}
        jobs = workflow_jobs(text)
        # A shared workflow's jobs get no more than the caller grants, so only
        # a workflow that is triggered sets the default.
        if "permissions" not in top and not is_reusable_only(text):
            found.append(("workflow-permissions", f"{name}: no top-level permissions:"))
        # Applies, plans and drift checks of one state queue, never overlap.
        if name in LOCKING_WORKFLOWS and is_reusable_only(text) \
                and "concurrency" not in top and not any("concurrency" in k for k in jobs.values()):
            found.append(("workflow-concurrency", f"{name}: no concurrency: around the state lock"))
        for line in text.splitlines():
            if m := USES_WORKFLOWS.search(line):
                ref, tag = m.group(1), m.group(2)
                if not SHA_PIN.match(ref) or not tag:
                    found.append(("workflow-pin", f"{name}: jay-withers/workflows@{ref} is not a SHA with its tag"))
                else:
                    tags.setdefault(tag, []).append(name)
        for job, keys in jobs.items():
            if "steps" in keys and "timeout-minutes" not in keys:
                found.append(("workflow-timeout", f"{name}: job {job} runs steps with no timeout-minutes"))
    if len(tags) > 1:
        spread = ", ".join(f"{t} ({len(files)})" for t, files in sorted(tags.items()))
        found.append(("workflow-version", f"jay-withers/workflows called at {len(tags)} tags: {spread}"))
    return found


# --- Pinned to content ----------------------------------------------------


def repo_files(repo: Path, top: str = ""):
    """Every file under repo/top, dependencies and tool caches aside."""
    for dirpath, dirs, files in os.walk(repo / top):
        dirs[:] = sorted(d for d in dirs if d not in NOT_OURS)
        for f in sorted(files):
            yield Path(dirpath, f)


def line_of(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def check_action_pins(repo: Path) -> list[tuple[str, str]]:
    """Every external action or reusable workflow by SHA, its tag as a comment."""
    gh = repo / ".github"
    files = sorted((gh / "workflows").glob("*.y*ml")) + [
        p for p in repo_files(repo, ".github/actions") if p.name in ("action.yml", "action.yaml")]
    found = []
    for path in files:
        for n, line in enumerate(read(path).splitlines(), 1):
            if not (m := USES.match(line)) or USES_WORKFLOWS.search(line):
                continue  # jay-withers/workflows is workflow-pin's
            ref, tag = m.group(1), m.group(2)
            if ref.startswith(("./", "$/", "${{")):
                continue  # this repo, at this commit, or chosen at run time
            if ref.startswith("docker://"):
                pinned = bool(DIGEST.search(ref))
            else:
                pinned = bool(SHA_PIN.match(ref.rpartition("@")[2])) and bool(tag)
            if not pinned:
                found.append(("action-pin", f"{path.relative_to(repo)}:{n}: {ref} is not a SHA with its tag as a comment"))
    return found


def check_docker_pins(repo: Path) -> list[tuple[str, str]]:
    """Every FROM by digest, directly or through an ARG's default."""
    found = []
    for path in repo_files(repo):
        if not DOCKERFILE.match(path.name):
            continue
        lines = read(path).splitlines()
        args = {m.group(1): m.group(2) for line in lines if (m := ARG.match(line))}
        stages: set[str] = set()
        for n, line in enumerate(lines, 1):
            if not (m := FROM.match(line)):
                continue
            image = m.group(2)
            resolved = ARG_REF.sub(lambda a: args.get(a.group(1), a.group(0)), image)
            if resolved.lower() != "scratch" and resolved.lower() not in stages \
                    and not DIGEST.search(resolved):
                found.append(("docker-pin", f"{path.relative_to(repo)}:{n}: FROM {image} is not pinned by digest (@sha256:)"))
            if m.group(3):
                stages.add(m.group(3).lower())
    return found


def module_source_problem(source: str, rest_of_line: str) -> str | None:
    """Why a module source isn't one Renovate can move, or None."""
    if not source.startswith(GITHUB_SOURCE):
        return "is not git::https://github.com/<owner>/<repo>"
    if not GIT_SHA_SOURCE.match(source):
        return "is not pinned by ?ref=<40-hex SHA> alone"
    if not VERSION_COMMENT.match(rest_of_line):
        return "has no `# <version>` comment on its line"
    return None


def check_module_pins(repo: Path) -> list[tuple[str, str]]:
    """Every non-local module from git at a SHA, its tag as a comment, and no CKV_TF_1 skip."""
    found = []
    for path in repo_files(repo, "terraform"):
        if path.suffix != ".tf":
            continue
        text, rel = read(path), path.relative_to(repo)
        here: list[tuple[int, str]] = []
        for m in MODULE.finditer(text):
            start, body = m.end(), braced_from(text, m.end())
            if not (s := MODULE_SOURCE.search(body)):
                continue
            source = s.group(1)
            if source.startswith(("./", "../")):
                continue
            if problem := module_source_problem(source, s.group(2)):
                here.append((line_of(text, start + s.start(1)), f"module source {source} {problem}"))
            if source.startswith("git::") and (v := MODULE_VERSION.search(body)):
                here.append((line_of(text, start + v.end()), "a git module source takes no version argument"))
        here += [(line_of(text, m.start()), "checkov:skip=CKV_TF_1 turns off the module pin check")
                 for m in CKV_TF_1_SKIP.finditer(text)]
        found += [("tf-module-pin", f"{rel}:{n}: {why}") for n, why in sorted(here)]
    return found


# --- Terraform repos -------------------------------------------------------


def terraform_roots(repo: Path) -> list[Path]:
    """Directories holding a versions.tf, examples aside."""
    tf = repo / "terraform"
    if not tf.is_dir():
        return []
    return sorted(p.parent for p in tf.rglob("versions.tf")
                  if ".terraform" not in p.parts and "examples" not in p.relative_to(tf).parts)


def check_terraform(repo: Path, canonical_script: bytes | None) -> list[tuple[str, str]]:
    roots = terraform_roots(repo)
    if not roots:
        return []
    found = []
    script = repo / "scripts" / "check-tf-standards.sh"
    if not script.is_file():
        found.append(("tf-standards-script", "no scripts/check-tf-standards.sh"))
    elif canonical_script is not None and script.read_bytes() != canonical_script:
        found.append(("tf-standards-script", "scripts/check-tf-standards.sh isn't template-repo-terraform-root's; re-copy it"))
    for root in roots:
        rel = root.relative_to(repo)
        lock = rel / ".terraform.lock.hcl"
        if lock_ignored(repo, lock):
            found.append(("tf-lock", f"{lock} is gitignored; a root commits its lock"))
        if not (repo / lock).is_file():
            found.append(("tf-lock", f"{rel}: no .terraform.lock.hcl"))
        versions = read(root / "versions.tf")
        for v in REQUIRED_VERSION.findall(versions):
            if normalise_constraint(v) != normalise_constraint(REQUIRED_TF_VERSION):
                found.append(("tf-required-version", f"{rel}/versions.tf: required_version \"{v}\", not \"{REQUIRED_TF_VERSION}\""))
        for v in PROVIDER_VERSION.findall(braced(versions, "required_providers")):
            if not v.lstrip().startswith("~>"):
                found.append(("tf-provider-version", f"{rel}/versions.tf: provider version \"{v}\", not ~>"))
    return found


def normalise_constraint(text: str) -> str:
    """'>=1.9.0' and '>= 1.9' are the same constraint."""
    return re.sub(r"(\d+\.\d+)\.0\b", r"\1", re.sub(r"\s+", "", text))


def braced(text: str, name: str) -> str:
    """The body of the first `name { ... }` block, whatever its layout."""
    m = re.search(rf"\b{name}\s*\{{", text)
    return braced_from(text, m.end()) if m else ""


def braced_from(text: str, start: int) -> str:
    """The body of the block whose `{` ends just before start."""
    depth = 1
    for i in range(start, len(text)):
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        if depth == 0:
            return text[start:i]
    return text[start:]


def lock_ignored(repo: Path, lock: Path) -> bool:
    """Whether a pattern in the repo's ignore files matches the lock file."""
    try:
        return subprocess.run(
            ["git", "-C", str(repo), "check-ignore", "-q", "--no-index", str(lock)],
            capture_output=True,
        ).returncode == 0
    except FileNotFoundError:
        return False


# --- App repos -------------------------------------------------------------


def is_app(repo: Path) -> bool:
    """A Container Apps app: it publishes an image and has its own Terraform."""
    return (repo / ".github" / "workflows" / "cd-publish.yml").is_file() and bool(terraform_roots(repo))


def check_app(repo: Path) -> list[tuple[str, str]]:
    if not is_app(repo):
        return []
    found = []
    missing = [t for t in APP_TARGETS if t not in make_targets(read(repo / "Makefile"))]
    if missing:
        found.append(("app-targets", "no " + ", ".join(missing) + " target"))
    if not (repo / ".env.example").is_file():
        found.append(("app-env-example", "no .env.example"))
    return found


# --- Running it ------------------------------------------------------------


def check_repo(repo: Path, canonical_commitlint: str | None, canonical_script: bytes | None) -> list[tuple[str, str]]:
    found = (
        check_files(repo) + check_makefile(repo) + check_pre_commit(repo)
        + check_renovate(repo) + check_commitlint(repo, canonical_commitlint)
        + check_claude_md(repo) + check_workflows(repo) + check_action_pins(repo)
        + check_docker_pins(repo) + check_module_pins(repo)
        + check_terraform(repo, canonical_script) + check_app(repo)
    )
    excused = EXCEPTIONS.get(repo.name, {})
    return [(rule, detail) for rule, detail in found if rule not in excused]


def default_repos_dir() -> Path:
    """repos/ of the main checkout, so a worktree reads the same clones."""
    try:
        common = subprocess.run(
            ["git", "-C", str(ROOT), "rev-parse", "--path-format=absolute", "--git-common-dir"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
        return Path(common).parent / "repos"
    except (subprocess.CalledProcessError, FileNotFoundError):
        return ROOT / "repos"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("names", nargs="*", metavar="REPO", help="only these repos")
    ap.add_argument("--repos", type=Path, default=None, help="the clones (default: the main checkout's repos/)")
    ap.add_argument("--summary", action="store_true", help="one line: how many findings in how many repos")
    args = ap.parse_args()

    repos_dir = args.repos or default_repos_dir()
    clones = sorted(p.parent for p in repos_dir.glob("*/.git"))
    if not clones:
        print(f"{repos_dir}: no clones; run `make sync` first", file=sys.stderr)
        return 2
    if args.names:
        known = {c.name for c in clones}
        if unknown := sorted(set(args.names) - known):
            print(f"no clone of {', '.join(unknown)} in {repos_dir}", file=sys.stderr)
            return 2
        for name in args.names:
            if name in SKIP:
                print(f"{name}: skipped, {SKIP[name]}", file=sys.stderr)
        clones = [c for c in clones if c.name in args.names]

    commitlint = read(repos_dir / "template-repo-base" / "commitlint.config.js") or None
    script_path = repos_dir / "template-repo-terraform-root" / "scripts" / "check-tf-standards.sh"
    script = script_path.read_bytes() if script_path.is_file() else None

    results = {c.name: check_repo(c, commitlint, script) for c in clones if c.name not in SKIP}
    total = sum(len(f) for f in results.values())
    if args.summary:
        if total:
            failing = sum(1 for f in results.values() if f)
            print(f"{total} findings in {failing} repos (make standard-check lists them)")
    else:
        for name, findings in results.items():
            for rule, detail in findings:
                print(f"{name}: {rule}: {detail}")
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
