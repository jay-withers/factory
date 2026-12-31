"""Tests for scripts/standard-check.py."""

import importlib.util
import json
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
          - uses: actions/checkout@{SHA} # v6.0.1
          - run: true
    """
)
DIGEST = "sha256:" + "a" * 64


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


class ActionPinTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = clean_repo(Path(self.tmp.name))
        self.ci = self.repo / ".github" / "workflows" / "ci-pre-commit.yml"

    def tearDown(self):
        self.tmp.cleanup()

    def findings(self):
        return check.check_repo(self.repo, COMMITLINT, TF_SCRIPT)

    def test_action_by_tag_is_reported_with_file_and_line(self):
        write(self.ci, CI.replace(f"actions/checkout@{SHA} # v6.0.1", "actions/checkout@v6"))
        self.assertEqual(self.findings(), [(
            "action-pin", ".github/workflows/ci-pre-commit.yml:16: actions/checkout@v6 is not a SHA with its tag as a comment")])

    def test_action_sha_without_tag_comment(self):
        write(self.ci, CI.replace(" # v6.0.1", ""))
        self.assertEqual(rules(self.findings()), {"action-pin"})

    def test_external_reusable_workflow_by_branch(self):
        write(self.ci, CI.replace(f"actions/checkout@{SHA} # v6.0.1", "octo/shared/.github/workflows/x.yml@main"))
        self.assertEqual(rules(self.findings()), {"action-pin"})

    def test_local_digest_and_expression_uses_are_fine(self):
        steps = (
            "          - uses: ./.github/actions/setup\n"
            "          - uses: docker://alpine:3.24@" + DIGEST + "\n"
            "          - uses: ${{ inputs.action }}\n"
            "      local:\n"
            "        uses: ./.github/workflows/ci-other.yml\n"
            "      same-commit:\n"
            "        uses: $/.github/workflows/stages.yml\n"
        )
        write(self.ci, CI + steps)
        self.assertEqual(self.findings(), [])

    def test_docker_action_by_tag(self):
        write(self.ci, CI.replace(f"actions/checkout@{SHA} # v6.0.1", "docker://alpine:3.24"))
        self.assertEqual(rules(self.findings()), {"action-pin"})

    def test_quoted_uses_by_tag(self):
        write(self.ci, CI.replace(f"actions/checkout@{SHA} # v6.0.1", "'actions/checkout@v6'"))
        self.assertEqual(rules(self.findings()), {"action-pin"})

    def test_composite_action_is_checked(self):
        write(self.repo / ".github/actions/setup/action.yaml",
              "runs:\n  using: composite\n  steps:\n    - uses: jdx/mise-action@v5\n")
        self.assertEqual(self.findings(), [(
            "action-pin", ".github/actions/setup/action.yaml:4: jdx/mise-action@v5 is not a SHA with its tag as a comment")])

    def test_shared_workflows_by_tag_reported_once_as_workflow_pin(self):
        write(self.ci, CI.replace(f"@{SHA} # v1.39.0", "@v1.39.0"))
        self.assertEqual([r for r, _ in self.findings()], ["workflow-pin"])


class DockerPinTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = clean_repo(Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def findings(self):
        return check.check_repo(self.repo, COMMITLINT, TF_SCRIPT)

    def test_from_by_tag_is_reported_with_file_and_line(self):
        write(self.repo / "Dockerfile", "# syntax\nFROM python:3.15-slim\n")
        self.assertEqual(self.findings(), [(
            "docker-pin", "Dockerfile:2: FROM python:3.15-slim is not pinned by digest (@sha256:)")])

    def test_digest_scratch_stage_and_platform_are_fine(self):
        write(self.repo / "Dockerfile", textwrap.dedent(f"""\
            FROM --platform=$BUILDPLATFORM golang:1.27@{DIGEST} AS Build
            FROM scratch AS empty
            from build as again
            FROM --platform=linux/amd64 again
            """))
        self.assertEqual(self.findings(), [])

    def test_platform_flag_does_not_hide_a_tag(self):
        write(self.repo / "Dockerfile", "FROM --platform=linux/amd64 alpine:3.24 AS base\n")
        self.assertEqual(rules(self.findings()), {"docker-pin"})

    def test_arg_with_pinned_default_is_fine(self):
        write(self.repo / "Dockerfile", textwrap.dedent(f"""\
            ARG BASE_IMAGE="ghcr.io/x/python-app:latest@{DIGEST}"
            ARG OTHER=alpine@{DIGEST}
            FROM ${{BASE_IMAGE}}
            FROM $OTHER
            """))
        self.assertEqual(self.findings(), [])

    def test_arg_unpinned_or_without_default(self):
        write(self.repo / "Dockerfile", textwrap.dedent("""\
            ARG BASE_IMAGE="ghcr.io/x/python-app:latest"
            ARG FREE
            FROM ${BASE_IMAGE}
            FROM $FREE
            FROM ghcr.io/x/app:${FREE}
            """))
        found = self.findings()
        self.assertEqual(rules(found), {"docker-pin"})
        self.assertEqual(len(found), 3)

    def test_every_dockerfile_name_but_not_dependencies(self):
        for name in ("images/a/Dockerfile", "Dockerfile.dev", "app.Dockerfile"):
            write(self.repo / name, "FROM alpine:3.24\n")
        for name in ("node_modules/x/Dockerfile", "terraform/.terraform/modules/m/Dockerfile", "Dockerfile.md"):
            write(self.repo / name, "FROM alpine:3.24\n")
        found = [d.split(":")[0] for _, d in self.findings()]
        self.assertEqual(sorted(found), ["Dockerfile.dev", "app.Dockerfile", "images/a/Dockerfile"])


class TerraformModulePinTest(unittest.TestCase):
    GIT = "git::https://github.com/Azure/terraform-azurerm-avm-res-x.git?ref=" + SHA

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = clean_repo(Path(self.tmp.name))
        self.main = self.repo / "terraform" / "main.tf"

    def tearDown(self):
        self.tmp.cleanup()

    def findings(self):
        return check.check_repo(self.repo, COMMITLINT, TF_SCRIPT)

    def module(self, source_line):
        return f'resource "x" "y" {{\n  source = "not-a-module"\n}}\n\nmodule "m" {{\n  {source_line}\n  name = "x"\n}}\n'

    def test_registry_source_is_reported_with_file_and_line(self):
        write(self.main, self.module('source  = "Azure/naming/azurerm"\n  version = "~> 0.4"'))
        self.assertEqual(self.findings(), [(
            "tf-module-pin", "terraform/main.tf:6: module source Azure/naming/azurerm is not git::https://github.com/<owner>/<repo>")])

    def test_git_source_pinned_with_tag_and_local_sources_are_fine(self):
        write(self.main, self.module(f'source = "{self.GIT}" # v0.4.1'))
        write(self.repo / "terraform/sub.tf", self.module(
            f'source = "{self.GIT.replace(".git?", ".git//modules/sub?")}" #v1.0.0'))
        write(self.repo / "terraform/local.tf", 'module "a" {\n  source = "./modules/a"\n}\nmodule "b" { source = "../b" }\n')
        self.assertEqual(self.findings(), [])

    def test_git_source_by_tag_or_without_comment(self):
        write(self.main, self.module(f'source = "{self.GIT[:-40]}v0.4.1"'))
        write(self.repo / "terraform/sub.tf", self.module(f'source = "{self.GIT}"'))
        found = self.findings()
        self.assertEqual(rules(found), {"tf-module-pin"})
        self.assertEqual(len(found), 2)

    def test_only_the_form_renovate_moves(self):
        cases = {
            "another host": (f'source = "{self.GIT.replace("github.com", "gitlab.com")}" # v1.0.0', "is not git::https://github.com/<owner>/<repo>"),
            "extra query": (f'source = "{self.GIT.replace("?ref=", "?depth=1&ref=")}" # v1.0.0', "is not pinned by ?ref=<40-hex SHA> alone"),
            "upper-case SHA": (f'source = "{self.GIT.upper().replace("GIT::HTTPS://GITHUB.COM", "git::https://github.com")}" # v1.0.0', "is not pinned by ?ref=<40-hex SHA> alone"),
            "comment not a version": (f'source = "{self.GIT}" # pinned', "has no `# <version>` comment on its line"),
        }
        for name, (line, reason) in cases.items():
            write(self.main, self.module(line))
            found = self.findings()
            self.assertEqual(len(found), 1, name)
            self.assertTrue(found[0][1].endswith(reason), (name, found))

    def test_git_source_with_a_version_argument(self):
        write(self.main, self.module(f'source  = "{self.GIT}" # v0.4.1\n  version = "0.4.1"'))
        self.assertEqual(self.findings(), [(
            "tf-module-pin", "terraform/main.tf:7: a git module source takes no version argument")])

    def test_checkov_skip_of_ckv_tf_1(self):
        body = f'source = "{self.GIT}" # v0.4.1'
        write(self.main, self.module("# checkov:skip=CKV_TF_1: pinned by semver\n  " + body))
        write(self.repo / "terraform/sub.tf", self.module("#checkov:skip=CKV_TF_1:why\n  " + body))
        found = self.findings()
        self.assertEqual(found, [
            ("tf-module-pin", "terraform/main.tf:6: checkov:skip=CKV_TF_1 turns off the module pin check"),
            ("tf-module-pin", "terraform/sub.tf:6: checkov:skip=CKV_TF_1 turns off the module pin check"),
        ])

    def test_other_checkov_skips_and_dot_terraform_are_ignored(self):
        write(self.main, self.module('# checkov:skip=CKV_TF_2: no\n  source = "./m"'))
        write(self.repo / "terraform/.terraform/modules/n/main.tf", self.module('source = "Azure/naming/azurerm"'))
        self.assertEqual(self.findings(), [])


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

    def test_json_lists_every_clone_and_says_which_were_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            clean_repo(root, "alpha")
            (clean_repo(root, "beta") / "LICENSE").unlink()
            (clean_repo(root, "git-demo") / "LICENSE").unlink()
            out = self.run_script("--repos", tmp, "--json")
            self.assertEqual(out.returncode, 1)
            self.assertEqual(json.loads(out.stdout), {
                "alpha": {"skipped": None, "findings": []},
                "beta": {"skipped": None, "findings": [{"rule": "files:LICENSE", "detail": "LICENSE missing"}]},
                "git-demo": {"skipped": check.SKIP["git-demo"], "findings": []},
            })

    def test_the_aws_roots_keep_their_own_terraform_versions(self):
        versions = (
            'terraform {\n  required_version = ">= 1.11"\n  required_providers {\n'
            '    aws = {\n      source = "hashicorp/aws"\n      version = "6.74.0"\n    }\n  }\n}\n'
        )
        rules = {"tf-required-version", "tf-provider-version"}
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("alpha", "aws-landingzone", "repo-agent"):
                root = clean_repo(Path(tmp), name) / "terraform"
                root.mkdir(exist_ok=True)
                (root / "versions.tf").write_text(versions)
            found = json.loads(self.run_script("--repos", tmp, "--json").stdout)
        seen = {name: rules & {f["rule"] for f in r["findings"]} for name, r in found.items()}
        self.assertEqual(seen, {"alpha": rules, "aws-landingzone": set(), "repo-agent": set()})

    def test_no_clones(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self.run_script("--repos", tmp).returncode, 2)


if __name__ == "__main__":
    unittest.main()
