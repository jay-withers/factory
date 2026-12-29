---
name: change
description: Make one change in one jay-withers repository and ship it as a PR - worktree, a developer subagent builds it with tests, a tester subagent tests a user-facing change blind, a ux subagent looks at changed pages, the code-review skill (plus ops or security subagents where they apply) checks the diff, verify, Conventional Commit, push, open PR, watch checks. Use for any request that targets a single repo.
argument-hint: <repo> <what to change>
---

# /change

Request: $ARGUMENTS

You are the **lead**. The jobs that need an independent view go to persona
subagents in `.claude/agents/`, each starting with a fresh context: the
`developer` builds the change, the `tester` tests a user-facing change knowing
only the request, `ux` looks at the pages a change alters, and `ops` or
`security` review a diff in their area beside the `code-review` skill. You keep the worktree, the docs, the estate checks in
step 8, verify, shipping and the report.
Spawn each persona with the Agent tool (`subagent_type: developer`, and so on),
and keep the developer's agent ID so you can send it fixes with SendMessage.

**Mechanical changes skip the build-and-test personas.** For a dependency or
pin bump, a docs-only change or a regenerated file, make the edit yourself and
run only the `code-review` skill (and `ops` if a workflow or Terraform file
changed), plus your own estate checks from step 8. Every spawn starts cold, so don't pay for personas the change can't
use. A 9-run trial (2026-12) found that only `ops` and the `tester` (on
user-facing changes) reliably caught what code-review missed, which is why
there is no general reviewer persona.

1. **Identify the repo.** The first word should be a repo name from CATALOG.md.
   If it isn't, or the request fits more than one repo, say which repo(s) you
   think it belongs in and why. For more than one, use /sweep instead.
2. **Start the task.** Run `make task REPO=<repo> BRANCH=<type>/<short-slug>`,
   where `<type>` is the Conventional Commit type (`feat`, `fix`, `chore`,
   `docs`, ...). Work only in the worktree path it prints.
3. **Learn the repo.** Read the worktree's CLAUDE.md and README before
   editing. Its conventions beat the factory's wherever they differ. For
   anything touching repo settings, status checks or a new repo, read
   `repos/github-repos/terraform/terraform.tfvars` as well.

   **Then spec it, when the request needs one**: it has more than one ask,
   or something it leaves open would change what gets built (what a page
   shows or opens on, a default, how an edge behaves). Skip the spec for a
   one-line or mechanical change and for a clear fix, whose spec is its bug
   report. A spec is:
   - **Acceptance criteria** as Given/When/Then, one behaviour each, each
     one checkable by a test (or, for pure looks, by `ux`).
   - **Out of scope**: what the request might be read to include but
     doesn't.
   - **Open questions.** Ask the user (AskUserQuestion) only those whose
     answer changes what gets built. Settle the rest with a sensible default
     and list it under **Decisions for you** (step 10).

   The criteria go to the developer (step 4) and the tester (step 5), and
   into the PR body under **Spec**. Work that will take more than one PR
   (a port, a migration, a programme of features) gets a plan file instead:
   `docs/plans/<slug>.md` in the repo it centres on (factory for
   estate-wide work), from factory's
   [docs/plan-template.md](../../../docs/plan-template.md), merged first.
   Each PR's spec then names the plan step it delivers.
4. **Build: hand the change to the `developer`.** Give it the request
   word for word, the spec's criteria (if there is a spec), the repo and the
   worktree path. It reads the repo's CLAUDE.md, makes the change test-first,
   one behaviour at a time (each criterion, a `fix:`'s bug and each new
   behaviour of a `feat:` without a spec becomes a test seen failing before
   the code that makes it pass; a repo without a suite gets none invented) and runs a quick quality pass over the
   code it touched: small, low-risk fixes as their own commits, bigger ones
   as follow-ups, deliberate leave-alones recorded in a code comment or the
   repo's CLAUDE.md `## Decisions not to re-litigate`. It commits locally
   (never pushes): the main change first, then each quality-pass fix as
   its own commit. Read its report: each test comes with the failure seen
   before the code, and one that failed only on a missing import or name goes
   back to it. List
   its quality-pass fixes in the PR body under **Also fixed**, and carry its
   follow-ups and user-facing choices into step 11.
5. **Test: hand it to the `tester`, blind**, when the change alters
   behaviour a user sees: an app's pages, API or CLI, or what a reusable
   workflow in `workflows` does for its callers. Skip it for refactors,
   internal plumbing, a repo's own CI config and docs changes; it found
   nothing there in the trial. **Spawn it at the same time as the step 8
   reviews**, right after the developer reports, so testing and review cost
   one wait, not two. While they run, do the step 6 docs edits and the step
   8 estate checks, but run nothing in the worktree: the tester owns `make
   test` and `make run` until it reports. Send the developer the tester's
   defects and the review findings that hold up as **one batch per round**,
   so it never fixes under a re-test. Give it the request word for
   word, the spec's criteria (or any you can state from the request) and the
   worktree path. The criteria are its floor, not its ceiling: most of its
   catches in the trial were what the request left unsaid.
   **Don't pass on the developer's report, its tests or your own view of the
   code**: the
   tester is there to test what was asked for, not what was built. It writes
   tests from the request, then from the diff, runs `make test` and, for an
   app, `make run` with a smoke and exploratory pass, and reports defects.
   Send each defect that holds up to the developer (SendMessage, same agent),
   then run the tester again. Stop after **two rounds**. The tester's tests
   stay in the PR, but a test still failing after the last round can't (verify
   would block the push). If its defect means the request isn't met, stop
   and put it to the user. If it's a real but separate edge case, mark the
   test expected-to-fail (or skip) in the repo's idiom with a one-line
   reason, and list it in the report and under **Decisions for you**. If the
   tester got the expected behaviour wrong, drop the test. An ambiguity it
   raises that the request doesn't settle goes under **Decisions for you**.
6. **Bring the docs up to date in the same change.** It isn't done while any
   doc still describes the old behaviour. Collect the names the change
   touched (files, make targets, env vars, settings, workflow inputs,
   endpoints, resources, behaviours), then:
   - **This repo:** grep its Markdown for each name, and reread the README,
     CLAUDE.md and `docs/` sections about the area you changed. Update
     whatever is now false or missing, along with `.env.example`, Makefile
     `##` help text and comments next to the change. Regenerate generated
     docs (terraform-docs runs in pre-commit).
   - **Factory:** grep this repo's `docs/`, `README.md`, `CLAUDE.md` and
     `.claude/skills/` for the repo name and the same names. Each doc owns a
     kind of fact. [delivery.md](../../../docs/delivery.md) owns CI/CD,
     identities, required checks, pending/failed issues and Renovate.
     [repo-standard.md](../../../docs/repo-standard.md) owns the shape every
     repo has (targets, files, tooling, exceptions).
     [greenfield.md](../../../docs/greenfield.md) owns apply order and
     tenant-bound literals. [autonomy.md](../../../docs/autonomy.md) owns when
     to ask. [architecture.md](../../../docs/architecture.md) owns how the
     pieces connect: a new or removed repo, shared resource, dependency,
     trust path or delivery stage changes the slide that draws it, diagram
     and speaker notes both. A change in one of those areas almost always needs its doc
     updated.
   - **Other repos:** grep `repos/*/` Markdown for the names too, since a
     changed workflow input or appkit API is documented by its callers.
   Fix the target repo's docs in this PR. Put factory's in a companion PR:
   `make task REPO=factory BRANCH=docs/<slug>`, the same verify-and-ship
   steps, merged once the main PR has merged. Another repo's docs get their
   own /change, or a follow-up line in the report if they're out of scope.
   `verify.sh` fails on any link, path or `make` target in the Markdown that
   the change broke. It can't tell whether prose is still true. That part
   is this step.
7. **Check it works**, from the worktree:
   - Run `make test` (and `make lint`) yourself after the docs edits.
   - Wait for the tester first, if it ran: it uses the same worktree. For
     an app it has run it. Run `make run` yourself (a free `PORT=`, stop it
     afterwards) only if you skipped the tester or the code changed since
     its last round.
   - Fix what fails. If something fails for a reason unrelated to the change
     (for example, a tool missing from the machine), say so rather than
     working around it.
8. **Review the diff from fresh eyes**, all in parallel (and beside the
   tester, step 5), each given just the worktree path and one line on what
   the change is for:
   - The `code-review` skill at `medium`, run by you on the worktree. It
     forks its own fresh context, so it is as independent as a persona, and
     covers general correctness bugs.
   - `security`, when the diff touches auth or the passcode gate, secrets,
     security headers, dependencies, a Dockerfile or images, or fetches a
     user-supplied URL, builds a file path from input or deserialises
     untrusted data. Not for ordinary form or query input: code-review
     covers that.
   - `ops`, when it touches `.github/workflows`, Terraform, identities or
     RBAC, required checks or Renovate.
   - `ux`, when the diff changes what a page looks like (templates, CSS,
     front-end code). Give it the request word for word and the worktree
     path, not the developer's report. It runs the app from its own
     copy of the files, so it can run beside the tester. Its defects join the same batch
     of fixes; its suggestions never block, and go under **Decisions for
     you** if they're worth the user's time. Run it again at most once, and
     only if the fixes changed the layout.
   While they run, check the estate rules yourself, since no persona does:
   the diff follows the repo's CLAUDE.md and README conventions and breaches
   nothing in its `## Decisions not to re-litigate`; a change to repo shape
   (Makefile targets, mise.toml, pre-commit, CI files, Renovate) matches
   [repo-standard.md](../../../docs/repo-standard.md); a fix has a
   regression test and a feature has tests of the new behaviour, each
   asserting it rather than just running it; and a changed workflow input,
   appkit API or image breaks no caller in `repos/*/`.
   These reviews saw the developer's diff, not your docs edits or the
   tester's tests. If either added more than a few lines, run the
   `code-review` skill at `low` on the final diff before verifying.
   The reviewers don't edit the worktree, so they don't collide with each other or the
   tester (`ops` may run `make plan`). Send each finding that holds up to the developer to
   fix, with a regression test for each real bug, then run `make test`
   again. If a fix changed how the app behaves, smoke-test it with `make
   run` yourself, or run the tester once more for a big one. Findings
   you leave, and why, go in the report; a deliberate one is recorded as in
   step 4.
9. **Verify and commit.** Run `../../scripts/verify.sh` from the worktree: it
   runs `make lint`, the docs check, `make test` and the red check, and records
   the exact tree that passed. The red check (`scripts/red-check.py`) runs a
   `feat/` or `fix/` branch's changed tests against the old code and refuses
   the change if they all pass there, or if code changed with no test. Send
   that back to the developer for a test that proves the change. Only when no
   test could (a log message, or a template change that is only about looks)
   set `RED_CHECK_SKIP="<why>"`, and put a
   **No red check** line with the reason in the PR body. If it prints NOT
   CHECKED or "weak proof", check yourself that the tests assert the
   behaviour. With Claude Code's Bash sandbox on, it runs sandboxed
   in an app repo (skipping the Terraform hooks that load providers, which
   CI still runs), but stops in a Terraform repo, whose providers can't run
   in the sandbox, and in a factory worktree, whose git directory it keeps
   read-only: run it there with the sandbox disabled for that call.
   Then commit what isn't committed yet (your docs edits, the tester's tests)
   with a Conventional Commit message. The pre-commit and
   commit-msg hooks run; fix and re-commit if they reject it, and never use
   `--no-verify`. A Claude Code hook blocks `git push` and `gh pr create`
   unless the commit's tree is the one `verify.sh` passed, so if anything
   changed after verifying (a hook's fix, a later edit), run it again and
   commit what it changed (a new commit, never an amend of a pushed one).
   The same goes for every later push, such as a fix for a failing CI check.
   Never work round the hook.
10. **Ship**: `git push -u origin <branch>`, then `gh pr create` with a short
   summary body, then `gh pr checks --watch`. The body carries the step 3
   **Spec** (if there is one), lists the step 4
   fixes under **Also fixed** (leave it out if none) and has a **Docs** line:
   the docs this PR updated, the companion factory PR, or "none needed" and
   why. If the change settles something
   that is the user's to choose and the request didn't (what a screen opens
   on, a default, what's hidden or dropped, a behaviour a test now pins), list
   each one under a **Decisions for you** heading in the body, in a line
   each: what you chose and the alternative. Leave the heading out when there
   are none. Once every
   required check has passed, merge it with `gh pr merge --squash`, unless the
   user asked to leave it open. If the branch is behind main (the rulesets
   require it up to date), `gh pr update-branch` and wait for the checks again.
   Never `--admin`, never round the ruleset. Merging applies Terraform and
   deploys the app in most repos, so for a Terraform change read the PR's plan
   comment first, and after merging watch `cd-terraform` and `cd-tag` finish.
11. **Report**: the PR URL (and the companion factory docs PR, if any), the
    check results, which personas ran and what each caught (or which were
    skipped as mechanical), the **Docs** line, what you verified locally, the
    **Also fixed** list and quality-pass follow-ups, review findings you
    left unfixed, any **Decisions for you** from the PR body,
    docs elsewhere that still need updating, and anything the user still has
    to do: a held change (show what it deletes or which major it is, and offer to
    start that `cd-terraform` or `cd-publish` run on their yes), `make apply`
    where a repo has no CD, and merging if it was left open. Never run
    `terraform apply` or `make apply` yourself.
