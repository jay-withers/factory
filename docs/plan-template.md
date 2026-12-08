# Plan template

Copy this to `docs/plans/<slug>.md` in the repo the work centres on (factory
for estate-wide work) when a change will take more than one PR: a port, a
migration, a programme of features. A single PR doesn't need a plan; its
**Spec** in the PR body is enough (see `/change` step 3). Merge the plan
before the first PR it plans, and keep its status current as PRs land.
Delete this paragraph and the guidance in each section.

---

# <Title>

**Status:** proposed | in progress | done | dropped (and why)
**Owner of decisions:** the user. Open questions below need their answer.

## Why

The problem, in a few sentences, and what changes for the user when it's
done.

## Outcome

Given/When/Then acceptance criteria for the finished work as a whole, one
behaviour each. Each PR's **Spec** repeats the ones it delivers.

- Given ..., when ..., then ...

## Out of scope

What this could be read to include but doesn't.

## Decisions

What's settled, and the alternative that was turned down, a line each. A
decision the user made says so.

## Open questions

Only those whose answer changes what gets built. Each one is answered here
before the step that depends on it starts.

## Steps

One row per PR, in order. A step is small enough for one `/change`.

| # | Repo | Change | Criteria it delivers | PR | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | | | | | |

## Risks and rollback

What could break, how you'd notice, and how to undo each step.
