---
name: retro
description: Look back over a session and suggest changes to the factory's setup that would have made it go better. Use now and again without being asked, at the end of a long session that hit real friction (repeated failures, corrections from the user, a blocked step); not after a smooth or short one, and at most once a session.
argument-hint: [session or PR to look at; default this session]
---

# /retro

Look at: $ARGUMENTS (this session if empty)

Improve the setup, not the code that was shipped. Work only from what
happened: each suggestion names the moment that shows it. If you started this
yourself, finish and report the user's task first, then add at most three
suggestions, or nothing if none is worth their time. Look for:

- **Mistakes a check could catch.** Prefer a hook, lint rule, test or script
  to another written rule. See first whether a check exists and is broken or
  not wired up.
- **Instructions that did nothing**, are out of date, contradict each other or
  were ignored, in CLAUDE.md, the skills, the personas and memory. Suggest
  cutting them. A rule kept being missed is a candidate for a check.
- **Slow searches**: something that took long to find and that one pointer in
  a doc would fix.
- **Waste**: slow or repeated commands, personas that found nothing, output
  far bigger than the answer in it.
- **Missing access**: a fact the session needed and couldn't reach.
- **Corrections from the user**: what would have made each unnecessary?

Report **at most five**, most valuable first, a line or two each: what
happened, the change, and the file it goes in. Fewer is fine, and so is none.
Change nothing until the user picks. Then ship the picks through /change on
`factory`, or save a preference to memory.
