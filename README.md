# factory

One place to work on every `jay-withers` repository with Claude Code. Open
this repo, describe the change, and get a PR in the repo it belongs to, made
in an isolated worktree, linted, tested and (for apps) run locally first.

## Getting started

1. Set the machine up once with
   [toolchain](https://github.com/jay-withers/toolchain)'s `setup.sh` (mise
   and every tool), then run `make install` here.
2. Run `make login` (`gh auth login`, then a first `make sync` that clones
   every repo into `repos/` and writes `CATALOG.md`) and, if you'll work on
   anything Azure-backed, `az login`.
3. Open the folder in VS Code and install the recommended extensions when it
   asks. Allow its automatic tasks once, and `make clean-worktrees` and
   `make sync` run every time the folder opens. Claude Code syncs too: a `SessionStart` hook
   (`scripts/hooks/session-sync.sh`) runs it whenever a session starts,
   resumes or is cleared, and reports any clone it had to skip.
4. Start Claude Code and ask for what you want:

   ```text
   /change repo-agent add a --dry-run flag that prints the digest instead of emailing it
   /sweep bump jay-withers/workflows to the latest release topic:python
   /diagnose health's Garmin sync fails about one night in five
   /grill one place to see everything I spend on the cloud
   /retro
   which repos still don't have a make test target?
   ```

## How it works

```text
repos/<name>/                 clean mirror of every repo (make sync) - never edited
worktrees/<name>--<branch>/   one per task (make task) - all changes happen here
CATALOG.md                    generated repo list, imported by CLAUDE.md
```

- **Catalogue.** `make sync` reads `gh repo list jay-withers`. Descriptions
  and topics there are set by Terraform from
  [github-repos](https://github.com/jay-withers/github-repos)'
  `terraform.tfvars`, so the two lists can't drift.
- **Isolation.** Each task gets its own git worktree on a fresh branch from
  the target's default branch. Parallel tasks don't collide, and `make sync`
  can always fast-forward the mirrors. It skips, and reports, any clone that
  is dirty or off its default branch. It first deletes stale `.git/config.lock`
  leftovers (`scripts/stale-locks.sh`: empty, read-only, over an hour old).
  Where a local `.claude/settings.local.json` turns on Claude Code's Bash
  sandbox, `make sync` also lists every clone's `.git/hooks` and
  `.git/config` in its `sandbox.filesystem.denyWrite`
  (`scripts/sandbox-denies.py`), so sandboxed code can't plant a hook that a
  later unsandboxed commit runs.
- **Delivery.** Every change is a normal PR, gated by that repo's required
  checks. Claude merges once they're all green (squash, never bypassing the
  ruleset). Merging can apply Terraform and deploy, so it reads the plan
  first. It never runs `terraform apply` itself: `.claude/settings.json` denies
  it, and `CLAUDE.md` makes it a hard rule.
- **After merge.** Releases deploy to dev and Terraform applies, on their own.
  What's risky waits: a major dependency update opens a `deploy-pending` issue,
  and a plan that deletes or replaces something, or any change to github-repos
  or the Azure and Google Cloud landing zones, opens a `terraform-pending`
  one. Say yes in chat and Claude starts that run, or start it from the Actions
  tab. [docs/delivery.md](docs/delivery.md) covers the whole flow, the
  approvals, the permissions and the traps.
- **Spec first.** A request with several asks, or one that leaves open
  something that changes the build, gets a spec before any code: acceptance
  criteria as Given/When/Then, what's out of scope, and questions put to you
  only where your answer changes what gets built. The developer persona
  makes each criterion a failing test first, one at a time, the tester tests them blind
  as a floor, and the spec goes in the PR body. Work spanning several PRs
  gets a plan file instead, from [docs/plan-template.md](docs/plan-template.md).
- **Quality gate.** Before a change leaves its worktree, persona subagents
  in `.claude/agents/` check it independently: for a user-facing change, a
  `tester` that knows only the request writes and runs its own tests. Every
  diff gets the `code-review` skill (with `security`, `ops` and `ux` where the
  diff touches their area); a sweep's mechanical rollouts lean on the
  pilot's review. Claude then runs `scripts/verify.sh` (pre-commit,
  `make lint`, the docs check, `make typecheck` where the repo has it,
  `make test`, and `scripts/red-check.py`, which refuses a feature or fix
  whose new tests also pass without it). A Claude Code hook refuses `git push` and `gh pr create`
  unless the commit being pushed is exactly what passed. The personas run
  under a second hook, `scripts/hooks/persona-guard.py`, that keeps them away
  from credentials and from anything that writes to GitHub or sends data
  out.
- **Docs ship with the change.** Each PR updates the docs it makes false, in
  its own repo and in other repos that describe it, and says so on a
  **Docs** line in its body. Factory's own docs go in a companion PR from a
  factory worktree (`make task REPO=factory ...`). `scripts/docs-check.py`,
  run by `verify.sh`, fails on any link, path or `make` target in the
  Markdown that the change broke. References that were already broken show
  as warnings. `make docs-check` audits every clone at once.
- **Local runs.** App repos expose
  `make run` / `make test`, so Claude can run and smoke-test a change before
  opening the PR.

## Commands

```bash
make install           # mise install, then the pre-commit hooks (run once after cloning)
make login             # log gh in to GitHub if it isn't already, then sync
make lint              # run all pre-commit hooks against every file
make sync              # clone/fast-forward every repo, regenerate CATALOG.md (and the sandbox's denyWrite list)
make task REPO=x BRANCH=feat/y   # create worktrees/x--feat-y, print its path (REPO=factory for this repo)
make verify DIR=worktrees/x--feat-y  # lint, docs check, test, red check; pushes are blocked until this passes
make docs-check        # broken links, paths and make targets in every clone's docs, the architecture deck's repo list, and the repo standard
make standard-check    # every clone against docs/repo-standard.md (REPOS="a b" for some)
make test              # this repo's own tests (the scripts')
make status            # uncommitted/unpushed work, and every open PR
make clean-worktrees   # remove finished worktrees (PR merged or closed, nothing left only there)
```

## The docs

- [docs/architecture.md](docs/architecture.md): the estate's architecture
  as a deck to talk people through, a Mermaid diagram and speaker notes per
  slide. Its estate map is checked against `CATALOG.md` at every session
  sync, so a new or archived repo shows up as a `deck check:` line.
- [docs/delivery.md](docs/delivery.md): what deploys on merge, the
  `terraform-pending`, `deploy-pending`, `deploy-failed` and `build-failed`
  issues, required checks, and the Azure permission traps.
- [docs/autonomy.md](docs/autonomy.md): when Claude asks and when it just
  proceeds.
- [docs/repo-standard.md](docs/repo-standard.md): the shape every repo should
  have, to build new ones to and to tell a deliberate exception from drift.
  `make standard-check` checks its file-level rules against every clone, and
  the session sync reports the count as a `standard check:` line.
- [docs/ui-preferences.md](docs/ui-preferences.md): what the user likes in
  their apps' pages.
- [docs/greenfield.md](docs/greenfield.md): the apply order for rebuilding the
  estate in a new tenant, with every tenant-bound literal.
- [CLAUDE.md](CLAUDE.md): the rules Claude works by, including the hard rules
  that stay human (applies, force-pushes, deleting repos).

## This repo's own CI

Built on [template-repo-base](https://github.com/jay-withers/template-repo-base).
`ci-lint` runs every pre-commit hook (`pre-commit / Pre-commit`, the required
check), including two local ones: the scripts' unit tests and a links check
over this repo's own Markdown, `ci-codeql` scans the workflows, and `cd-tag` tags a release on every
merge. Changes here go through a branch and PR like any other repo.

## Known gaps

- market-agent and security-testing have `make test` but no `make run`.
