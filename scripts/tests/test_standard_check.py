"""Tests for scripts/standard-check.py."""

import importlib.util
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "standard-check.py"
spec = importlib.util.spec_from_file_location("standard_check", SCRIPT)
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)

SHA = "f748462468ce1fc5b385413fba07e41afc28c1db"
COMMITLINT = 'module.exports = { extends: ["@commitlint/config-conventional"] };\n'
TF_SCRIPT = b"#!/usr/bin/env bash\necho standards\n"

PRE_COMMIT = "repos:\n  - repo: https://example.invalid/hooks\n    rev: " + SHA + " # v1.0.0\n    hooks:\n" + "".join(
    f"      - id: {h}\n" for h in check.BASE_HOOKS
)
MAKEFILE = ".DEFAULT_GOAL := help\n\nhelp: ## Help\n\t@true\ninstall:\n\t@true\nlint:\n\t@true\n"
CI = textwrap.dedent(
    f"""\
    name: ci-pre-commit

    on:
      pull_request:

    permissions:
      contents: read

    jobs:
      pre-commit:
        uses: jay-withers/workflows/.github/workflows/pre-commit.yml@{SHA} # v1.39.0
      extra:
        runs-on: ubuntu-24.04
        timeout-minutes: 5
        steps:
          - run: true
    """
)


def write(path: Path, text: str | bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(text, bytes):
        path.write_bytes(text)
    else:
        path.write_text(text, encoding="utf-8")


def clean_repo(root: Path, name: str = "alpha") -> Path:
    """A repo that meets every rule."""
    repo = root / name
    for f in ("README.md", "LICENSE", "mise.toml", "mise.lock", ".vscode/extensions.json",
              ".editorconfig", ".gitattributes"):
        write(repo / f, "x\n")
    (repo / ".git").mkdir(parents=True)
    write(repo / "CLAUDE.md", "# CLAUDE.md\n\n## Decisions not to re-litigate\n\n- none\n")
    write(repo / "Makefile", MAKEFILE)
    write(repo / ".pre-commit-config.yaml", PRE_COMMIT)
    write(repo / "commitlint.config.js", COMMITLINT)
    write(repo / "renovate.json", '{"extends": ["github>jay-withers/renovate"]}\n')
    write(repo / ".github/workflows/ci-pre-commit.yml", CI)
    return repo


def rules(findings):
    return {rule for rule, _ in findings}


class CleanRepoTest(unittest.TestCase):
    def test_a_clean_repo_has_no_findings(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = clean_repo(Path(tmp))
            self.assertEqual(check.check_repo(repo, COMMITLINT, TF_SCRIPT), [])


class EveryRepoTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = clean_repo(Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def findings(self):
        return rules(check.check_repo(self.repo, COMMITLINT, TF_SCRIPT))

    def test_missing_file(self):
        (self.repo / ".gitattributes").unlink()
        self.assertEqual(self.findings(), {"files:.gitattributes"})

    def test_makefile_without_default_goal_or_install(self):
        write(self.repo / "Makefile", "help:\n\t@true\nlint:\n\t@true\n")
        self.assertEqual(self.findings(), {"makefile-targets", "makefile-default"})

    def test_make_assignment_is_not_a_target(self):
        self.assertNotIn("install", check.make_targets("install := yes\nPORT ?= 1\n"))

    def test_pre_commit_rev_by_tag(self):
        write(self.repo / ".pre-commit-config.yaml", PRE_COMMIT.replace(SHA + " # v1.0.0", "v1.0.0"))
        self.assertEqual(self.findings(), {"pre-commit-pin"})

    def test_pre_commit_sha_without_tag_comment(self):
        write(self.repo / ".pre-commit-config.yaml", PRE_COMMIT.replace(" # v1.0.0", ""))
        self.assertEqual(self.findings(), {"pre-commit-pin"})

    def test_pre_commit_missing_hook(self):
        write(self.repo / ".pre-commit-config.yaml", PRE_COMMIT.replace("      - id: gitleaks\n", ""))
        found = check.check_pre_commit(self.repo)
        self.assertEqual(found, [("pre-commit-hooks", "missing gitleaks")])

    def test_renovate_extends_and_managers(self):
        write(self.repo / "renovate.json", '{"extends": ["config:recommended"], "regexManagers": []}')
        self.assertEqual(self.findings(), {"renovate-extends", "renovate-managers"})

    def test_commitlint_formatting_and_esm_are_the_same_file(self):
        for text in (
            "module.exports = {\n  extends: ['@commitlint/config-conventional'],\n};\n",
            '// ESM: package.json says "type": "module"\nexport default { extends: ["@commitlint/config-conventional"] };\n',
        ):
            write(self.repo / "commitlint.config.js", text)
            self.assertEqual(self.findings(), set(), text)

    def test_commitlint_url_is_not_a_comment(self):
        base = 'module.exports = { extends: ["@commitlint/config-conventional"], helpUrl: "https://x/a" };\n'
        write(self.repo / "commitlint.config.js", base.replace("x/a", "x/b"))
        self.assertEqual(rules(check.check_repo(self.repo, base, TF_SCRIPT)), {"commitlint"})

    def test_commitlint_with_other_rules(self):
        write(self.repo / "commitlint.config.js",
              'module.exports = { extends: ["@commitlint/config-conventional"], rules: {} };\n')
        self.assertEqual(self.findings(), {"commitlint"})

    def test_decisions_heading_must_be_exact(self):
        write(self.repo / "CLAUDE.md", "## Money: decisions not to re-litigate\n")
        self.assertEqual(self.findings(), {"claude-decisions"})

    def test_exception_excuses_only_its_rule(self):
        tool = clean_repo(Path(self.tmp.name), "toolchain")
        (tool / "mise.toml").unlink()
        (tool / "mise.lock").unlink()
        (tool / "LICENSE").unlink()
        self.assertEqual(rules(check.check_repo(tool, COMMITLINT, TF_SCRIPT)), {"files:LICENSE"})


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = clean_repo(Path(self.tmp.name))
        self.dir = self.repo / ".github" / "workflows"

    def tearDown(self):
        self.tmp.cleanup()

    def findings(self):
        return check.check_workflows(self.repo)

    def test_name_prefix(self):
        write(self.dir / "lint.yml", CI)
        self.assertEqual(rules(self.findings()), {"workflow-name"})

    def test_cron_only_cd_workflow_is_schedule(self):
        write(self.dir / "cd-prune.yml", CI.replace("  pull_request:\n", "  schedule:\n    - cron: '0 3 * * 1'\n"))
        self.assertEqual(rules(self.findings()), {"workflow-name"})

    def test_cd_workflow_on_push_and_cron_is_fine(self):
        write(self.dir / "cd-tag.yml", CI.replace(
            "  pull_request:\n", "  push:\n    branches: [main]\n  schedule:\n    - cron: '0 3 * * 1'\n"))
        self.assertEqual(self.findings(), [])

    def test_shared_workflow_needs_no_prefix_or_permissions(self):
        text = "name: python\n\non:\n  workflow_call:\n\njobs:\n  test:\n    runs-on: x\n    timeout-minutes: 5\n    steps:\n      - run: true\n"
        write(self.dir / "python.yml", text)
        self.assertEqual(self.findings(), [])
        self.assertEqual(check.workflow_triggers("on: [push, pull_request]\n"), {"push", "pull_request"})

    def test_shared_terraform_deploy_needs_concurrency(self):
        text = "on:\n  workflow_call:\n\njobs:\n  deploy:\n    runs-on: x\n    timeout-minutes: 5\n    steps:\n      - run: true\n"
        write(self.dir / "terraform-deploy.yml", text)
        self.assertEqual(rules(self.findings()), {"workflow-concurrency"})
        write(self.dir / "terraform-deploy.yml", text.replace("    runs-on: x\n", "    runs-on: x\n    concurrency:\n      group: g\n"))
        self.assertEqual(self.findings(), [])

    def test_no_top_level_permissions(self):
        write(self.dir / "ci-pre-commit.yml", CI.replace("permissions:\n  contents: read\n", ""))
        self.assertEqual(rules(self.findings()), {"workflow-permissions"})

    def test_job_level_permissions_are_not_top_level(self):
        text = CI.replace("permissions:\n  contents: read\n\n", "").replace(
            "  pre-commit:\n", "  pre-commit:\n    permissions:\n      contents: read\n")
        write(self.dir / "ci-pre-commit.yml", text)
        self.assertEqual(rules(self.findings()), {"workflow-permissions"})

    def test_steps_job_needs_timeout_but_a_caller_job_cant_have_one(self):
        write(self.dir / "ci-pre-commit.yml", CI.replace("    timeout-minutes: 5\n", ""))
        found = self.findings()
        self.assertEqual(found, [("workflow-timeout", "ci-pre-commit.yml: job extra runs steps with no timeout-minutes")])

    def test_four_space_workflow(self):
        text = "on:\n    pull_request:\npermissions: {}\njobs:\n    extra:\n        runs-on: x\n        steps:\n            - run: true\n"
        write(self.dir / "ci-pre-commit.yml", text)
        self.assertEqual(rules(self.findings()), {"workflow-timeout"})

    def test_pin_by_tag(self):
        write(self.dir / "ci-pre-commit.yml", CI.replace(f"@{SHA} # v1.39.0", "@v1.39.0"))
        self.assertEqual(rules(self.findings()), {"workflow-pin"})

    def test_one_tag_per_repo(self):
        write(self.dir / "ci-other.yml", CI.replace("v1.39.0", "v1.32.2"))
        found = self.findings()
        self.assertEqual(rules(found), {"workflow-version"})
        self.assertIn("v1.32.2 (1), v1.39.0 (1)", found[0][1])


class TerraformTest(unittest.TestCase):
    VERSIONS = textwrap.dedent(
        """\
        terraform {
          required_version = ">= 1.9"
          required_providers {
            azurerm = {
              source  = "hashicorp/azurerm"
              version = "~> 4.0"
            }
          }
        }
        """
    )

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = clean_repo(Path(self.tmp.name))
        write(self.repo / "terraform/versions.tf", self.VERSIONS)
        write(self.repo / "terraform/.terraform.lock.hcl", "x\n")
        write(self.repo / "terraform/examples/basic/versions.tf", "terraform {}\n")
        write(self.repo / "scripts/check-tf-standards.sh", TF_SCRIPT)

    def tearDown(self):
        self.tmp.cleanup()

    def findings(self):
        return rules(check.check_terraform(self.repo, TF_SCRIPT))

    def test_clean_root_and_examples_are_skipped(self):
        self.assertEqual(self.findings(), set())

    def test_edited_standards_script(self):
        write(self.repo / "scripts/check-tf-standards.sh", TF_SCRIPT + b"# local edit\n")
        self.assertEqual(self.findings(), {"tf-standards-script"})

    def test_ignored_and_missing_lock(self):
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        (self.repo / "terraform/.terraform.lock.hcl").unlink()
        write(self.repo / ".gitignore", ".terraform/\n.terraform.lock.hcl\n")
        self.assertEqual(len(check.check_terraform(self.repo, TF_SCRIPT)), 2)

    def test_lock_ignored_by_any_pattern(self):
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        write(self.repo / ".gitignore", "*.lock.hcl\n")
        self.assertEqual(self.findings(), {"tf-lock"})

    def test_equivalent_required_version(self):
        write(self.repo / "terraform/versions.tf", self.VERSIONS.replace(">= 1.9", ">=1.9.0"))
        self.assertEqual(self.findings(), set())

    def test_provider_version_in_any_layout(self):
        write(self.repo / "terraform/versions.tf", textwrap.dedent(
            """\
            terraform {
                required_version = ">= 1.9"
                required_providers {
                    azurerm = { source = "hashicorp/azurerm", version = "~> 4.0" }
                    random  = { source = "hashicorp/random", version = ">= 3.0" }
                }
            }
            """))
        found = check.check_terraform(self.repo, TF_SCRIPT)
        self.assertEqual(found, [("tf-provider-version", 'terraform/versions.tf: provider version ">= 3.0", not ~>')])

    def test_versions(self):
        write(self.repo / "terraform/versions.tf",
              self.VERSIONS.replace(">= 1.9", ">= 1.6").replace("~> 4.0", ">= 3.3.2"))
        self.assertEqual(self.findings(), {"tf-required-version", "tf-provider-version"})


class AppTest(unittest.TestCase):
    def test_app_needs_targets_and_env_example(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = clean_repo(Path(tmp))
            write(repo / ".github/workflows/cd-publish.yml", CI)
            write(repo / "terraform/versions.tf", "terraform {}\n")
            found = dict(check.check_app(repo))
            self.assertEqual(set(found), {"app-targets", "app-env-example"})
            self.assertIn("run", found["app-targets"])

    def test_not_an_app_without_terraform(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = clean_repo(Path(tmp))
            write(repo / ".github/workflows/cd-publish.yml", CI)
            self.assertEqual(check.check_app(repo), [])


class MainTest(unittest.TestCase):
    def run_script(self, *args):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, env=env)

    def test_exit_codes_summary_and_skips(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            clean_repo(root, "alpha")
            demo = clean_repo(root, "git-demo")
            (demo / "LICENSE").unlink()
            self.assertEqual(self.run_script("--repos", tmp).returncode, 0)

            (root / "alpha" / "LICENSE").unlink()
            out = self.run_script("--repos", tmp)
            self.assertEqual((out.returncode, out.stdout), (1, "alpha: files:LICENSE: LICENSE missing\n"))
            summary = self.run_script("--repos", tmp, "--summary")
            self.assertEqual(summary.stdout, "1 findings in 1 repos (make standard-check lists them)\n")
            skipped = self.run_script("--repos", tmp, "git-demo")
            self.assertEqual(skipped.returncode, 0)
            self.assertIn("git-demo: skipped", skipped.stderr)
            self.assertEqual(self.run_script("--repos", tmp, "helth").returncode, 2)

    def test_no_clones(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self.run_script("--repos", tmp).returncode, 2)


if __name__ == "__main__":
    unittest.main()
