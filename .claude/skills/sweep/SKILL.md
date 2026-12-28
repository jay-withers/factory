---
name: sweep
description: Apply the same change across several jay-withers repositories, one PR per repo, and finish with a summary table. Use for estate-wide changes like bumping a shared workflow, adding a Makefile target everywhere, or aligning a convention.
argument-hint: <what to change> [repo ... | topic:<topic> | all]
---

# /sweep

Request: $ARGUMENTS

1. **Pick the targets.** Use the repos named, every repo carrying
   `topic:<topic>` in CATALOG.md, or `all`. If no target was given, work it
   out from the request (for example, by grepping `repos/*` for what needs
   changing). List the targets, and for each repo you're leaving out, say why
   in one line (it doesn't need the change, it's a template, it's archived).
   For more than 5 repos, confirm the list with the user before starting.
2. **Pilot on one repo first.** Run the full /change workflow on the simplest
   target, with every persona it calls for (developer, the tester where the change is user-facing, ux where it changes a page, ops or security). If the request needs a spec (/change step 3), write
   it once, here: the pilot's criteria are the whole sweep's, and every
   rollout PR carries the same **Spec**. Wait until its checks go green. If the change turns out to be wrong
   or needs a different shape, adjust before multiplying it.
3. **Roll out** to the rest, one worktree each (`make task`), using the same
   branch name and the same PR title everywhere. Adapt to each repo's own
   conventions rather than pasting identical diffs. Skip local `make run` unless
   the change touches app code. Every repo still runs `../../scripts/verify.sh`
   before its push (the hook enforces it). Personas scale with the diff
   (see /change's skip rule):
   - **The pilot's change applied mechanically**: make the edit yourself and
     skip the personas. The pilot's review covers it, and the report says so.
   - **A diff that touches the repo's own code**: the `developer` builds it
     (with its quality pass), and the `code-review` skill reviews it, plus
     `security` or `ops` where their triggers match, with the lead's
     estate checks from /change step 8.
   - **A change in an app's behaviour**: add the `tester`, blind, as in
     /change step 5, and `ux` if it changes what a page looks like.
   The docs step (/change step 6) applies in every repo, not just the
   pilot: each repo's README and CLAUDE.md describe the change their own
   way. Factory's docs get one companion PR for the whole sweep.
4. **Watch every PR's checks.** A failure in one repo doesn't block the
   others. Fix it in that repo's worktree, or report it. Merge each PR
   (`gh pr merge --squash`) once all its required checks pass, unless the user
   asked to leave them open; never `--admin`. Merging applies Terraform, so read
   each Terraform PR's plan comment first.
5. **Finish with a table**: repo | PR | checks | docs | notes, plus the
   companion factory docs PR. Below it, list the
   skipped repos, any follow-ups (quality-pass ones included) and every **Decisions for you** the PRs
   recorded (see /change step 10).
