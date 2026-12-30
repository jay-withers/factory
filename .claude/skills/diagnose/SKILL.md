---
name: diagnose
description: Find the cause of a hard bug, flaky failure or slowdown before fixing it - one fast command that goes red on the bug, a minimal repro, ranked theories tested one at a time. Use when something is broken, failing, flaky or slow and the cause isn't already plain from the error.
argument-hint: <what is going wrong>
---

# /diagnose

Skip this when the error already names the cause: write the failing test and
fix it. Otherwise work through the steps in order.

Finding the cause needs no PR, and "why is X failing?" asks only for the
cause: report it and offer the fix. A fix ships through /change. Never edit in
`repos/`: work in a worktree. The hard rules hold while debugging: no applies,
no re-running a `cd-terraform` run, and no secret in a command or in output
you quote.

## 1. Get one command that goes red

Do this before building a theory from the code. Try, roughly in this order: a
failing test; a request to the app under `make run`; the CLI on a fixture; a
headless browser script; a saved real payload replayed through the code; a
throwaway harness; the old and new versions run on the same input; `git
bisect run`.

It is good enough when you have run it and it:

- shows the **exact symptom reported**, not a nearby failure;
- gives the same answer every run. For a flaky bug, raise the failure rate
  (loop it, add load, narrow the timing) until a change in it means something;
- takes seconds, and needs nobody to click.

For a failure only the live app shows, read its logs, deploys and errors
first (the dashboards' MCP tools, `gh run view --log-failed`), then reproduce
it locally from what they say.

If you can't get one, stop. Say what you tried and what would unblock it (a
log, a captured payload, access). Don't offer a guess as the cause.

## 2. Shrink it

Cut inputs, config and steps one at a time, rerunning after each, until
everything left is needed for the failure.

## 3. Rank three to five theories

Write each as a prediction: "if X is the cause, changing Y makes it go away".
Drop any that predicts nothing. Give the list in your next update or report,
and carry on without waiting for an answer.

## 4. Test them one at a time

Each probe tests one prediction and changes one thing. Prefer a debugger or
REPL to logs. Prefix temporary logging with one unique tag (`[DEBUG-a4f2]`).
For a slowdown, measure a baseline first, then bisect.

## 5. Fix it

If you bisected, run `git bisect reset` first and check you are back on the
worktree's branch.

Turn the small repro into a regression test that follows the path the real
bug took, see it fail, fix the cause rather than the symptom, see it pass,
then rerun the step 1 command on the original case. If no test can reach the
bug, say so: that is a finding about the design.

## 6. Clean up and report

Grep for the debug tag and remove every hit, and delete throwaway scripts.
Put the cause, and the evidence for it, in the commit message and the report.
