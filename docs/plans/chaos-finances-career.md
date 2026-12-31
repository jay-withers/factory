# Fault tests and restore drills for finances and career

**Status:** done 2026-12-31, except replacing career's SerpApi key (by hand, by the user)
**Owner of decisions:** the user.

## Why

health has fault tests in CI, a one-command restore and a quarterly game day
([its plan](health-failover.md)). finances and career hold data that can't be
recreated, but have only basic storage tests and a restore typed by hand.

## Outcome

- Given storage fails, stalls or loses its reply at any point in a save, when
  the user saves, then a save reported as successful is stored exactly once,
  and a failed one never says it worked.
- Given a downloaded backup and the owner's key, when the user runs
  `restore-local` with the file, then the app runs on a laptop with that data.
- Given a wrong key, a wrong file or a damaged file, when the user runs it,
  then nothing changes.
- Given June's game day, when its issue opens, then one runbook section covers
  restoring all three apps.

## Out of scope

- Scheduled chaos on live apps, alarm drills and bad-release drills.
- Restoring straight into a live bucket. That stays the manual step in each README.
- A second cloud for finances or career.

## Decisions

- **Fault tests in CI and restore drills** (the user), over alarm and
  bad-release drills.
- **The hands-on part joins health's game day** (the user), over new reminders.
- **The shared part of restoring goes in appkit**, over a copy in each app.
- **After a conflict, a stored document that is exactly what we tried to write
  counts as saved.** Reading the code suggests a save whose reply is lost can
  be applied twice (career) or reported as not added (finances). A failing test
  through the real storage library comes before the fix. Both were real.
- **Accepted:** a lost reply with someone else saving before the retry isn't recognised.
  Closing that needs an id stored with every save.

## Open questions

None.

## Steps

Steps 1 to 3 are independent. Steps 4 to 6 need step 3 released.

| # | Repo | Change | Criteria it delivers | PR | Status |
| --- | --- | --- | --- | --- | --- |
| 0 | factory | This plan | | [factory#192](https://github.com/jay-withers/factory/pull/192) | merged 2026-12-31 |
| 1 | career | Fault tests, the lost-reply fix, and a missing container raises | First | [career#369](https://github.com/jay-withers/career/pull/369) | merged 2026-12-31 |
| 2 | finances | Fault tests and the lost-reply fix | First | [finances#398](https://github.com/jay-withers/finances/pull/398) | merged 2026-12-31 |
| 3 | appkit | `appkit.restore`: the shared part of health's `restore.py` | Second, third | [appkit#54](https://github.com/jay-withers/appkit/pull/54) | merged 2026-12-31 |
| 4 | finances | `restore-local` | Second, third | [finances#400](https://github.com/jay-withers/finances/pull/400) | merged 2026-12-31 |
| 5 | career | `restore-local` | Second, third | [career#371](https://github.com/jay-withers/career/pull/371) | merged 2026-12-31 |
| 6 | health | Use `appkit.restore`; June's runbook section covers all three apps | Fourth | [health#483](https://github.com/jay-withers/health/pull/483) | merged 2026-12-31 |
| 7 | factory | The Backups section of `delivery.md` | | this change | |

## Found on the way

The fault tests also turned up career's SerpApi key in its Azure logs and traces, in the
URL of every search. career#369 stops that. The key itself still needs replacing.

## Risks and rollback

- **The lost-reply fix changes the save path.** Stored data keeps its shape, so
  the previous release is the rollback.
- **Moving health onto appkit could break a working restore.** Its existing
  tests must pass unmodified.
