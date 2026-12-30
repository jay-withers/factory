---
name: grill
description: Interview the user in rounds about a big or vague idea until every decision that shapes it is settled, then write it up as a plan. Use when the user brings an idea that will take several PRs and leaves its main decisions open; not for an ordinary change, or when they have already chosen the direction.
argument-hint: <the idea>
---

# /grill

Idea: $ARGUMENTS

For work big enough to need a plan file. An ordinary change needs only the
spec in /change step 3. If you started this yourself, say so in a line and
drop it if the user would rather just get going.

1. **Look things up first.** Facts are your job: read the code, the docs and
   any earlier plans. Only decisions go to the user.
2. **Ask in rounds.** Each round asks only what can be decided now. A question
   that hangs on another open answer waits for a later round. Use
   AskUserQuestion, up to four questions a round, the ones that change most
   first, with your recommendation as the first option and a line on why.
   Leave out anything with an obvious default: settle it and list it at the
   end.
3. **Push back.** Say when an answer contradicts an earlier one, a written
   decision or the code, costs money every month, or when a smaller version
   would do.
4. **Stop** when no open decision would change what gets built, or when the
   user has had enough: take your recommendation for the rest and mark those
   as yours.
5. **Play it back** in a few lines: what will be built, what won't, the
   defaults you chose. Once the user agrees, write it up from
   [docs/plan-template.md](../../../docs/plan-template.md) and ship that as
   its own PR. Build nothing until the user says to start.
