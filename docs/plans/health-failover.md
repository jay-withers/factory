# health: automatic failover, disaster recovery and chaos tests

**Status:** in progress (approved by the user 2026-12-29)
**Owner of decisions:** the user.

## Why

health runs in one Google region, with one instance and one data bucket. Bad
saves are covered (versioning, 30-day soft delete, no bucket deletes) and an
encrypted copy goes to Cloudflare R2 each night. Losing Google, or the account,
still means up to a day of lost data and a rebuild by hand.

## Outcome

- Given Google stops serving health, when 3 checks a minute apart have failed
  and the Azure standby is ready, then `health.jaywithers.uk` moves to the
  standby and the user is emailed, all within about 5 minutes.
- Given a save was reported as successful and copied, when failover happens,
  then the standby shows it.
- Given Azure can't be reached and Google is active, when the user saves, then the save succeeds on
  Google, and an alert emails if the copy stays behind.
- Given the standby has taken a save, when anything on Google tries to write
  (including the Garmin and insight jobs), then it is refused, even if Google
  can't reach Azure to check.
- Given Google is back, when the user starts the failback, then the standby's
  data is on Google and Google is active. If both sides hold saves the other
  lacks, it stops and keeps both.
- Given only an R2 backup and the owner's key, when the user runs one command,
  then health runs on a laptop with that data.

## Out of scope

- finances and the other apps.
- Scheduled chaos in the live app.
- Both clouds taking writes at once.
- AI, Garmin sync, the weekly email and backups on the standby.

## Decisions

- Automatic failover with almost no data loss (user), over a laptop restore
  and rebuild.
- A Cloudflare Worker switches traffic (user), over a DNS switch. Cloudflare
  can then see health's traffic unencrypted. This is a router, not the app:
  hosting apps on Cloudflare stays declined.
- Fault tests in CI plus game days (user), over scheduled live chaos.
- The standby is Azure Container Apps, on the shared environment.
- Failback is by hand, so a recovering Google can't make traffic flap.
- The standby offers Microsoft sign-in (user, 2026-12-29) as well as the passcode,
  since Google's login may be down too. Set up as in career. It doesn't offer Google:
  appkit's gate holds one provider's sessions at a time. Someone signed in with Google
  signs in again after a switch; a passcode session carries over.
- **health keeps its passcode**, so sign-in works when Google's doesn't. That
  exempts it from step 9 of [google-sign-in.md](google-sign-in.md).

## Design

```mermaid
flowchart LR
  user(["browser, Claude"]) --> worker["Worker<br/>health.jaywithers.uk"]
  worker -- "active" --> run["Cloud Run"]
  worker -. "standby" .-> aca["Azure Container App"]
  run --> gcs[("Google bucket")]
  run -- "copy on each save" --> blob[("Azure blob")]
  aca --> blob
```

**Switching** (the Worker, in cloudflare)

- Each minute it checks Google's `/ready`, which reads the real log. After 3
  failures in a row, and only if the standby's `/takeover` answers 200 with exactly
  `{"ready": true}`, Azure becomes active. `/readyz` isn't enough: it passes on an
  empty log, and the placeholder image answers 200 to everything. A no can take
  6 seconds or more, and no answer in time counts as one.
- One Durable Object holds the active side. KV is only eventually consistent,
  so two requests could disagree.
- It never switches back by itself or replays a save on the other side. Until
  the switch, a failed request gets a short "try again shortly" page.
- Each failed check also asks the standby, which wakes it: a cold start took more than 30
  seconds in the first drill.
- An admin route behind a token offers `status`, `drill` (treat Google as
  down), `freeze` and `activate`. Which side is active is also readable without
  the token, for the writer check.

**Copying saves** (health's `store.py`)

- Save to Google first, with today's generation check, then copy to Azure with
  a short timeout. `gymlog.json` and `chat.json` are copied; the Garmin session
  isn't.
- Each Azure blob's metadata holds its `gcs_generation`. Copies use `If-Match`
  and never replace a newer generation.
- If Azure can't be reached the save still succeeds and logs `replica: behind`.
  An hourly `health replicate` job catches up.
- Google reaches Azure by workload identity federation, with no stored key.

**One writer.** One small blob, `writer.json`, says which cloud may write, for
the log and the chat together. The standby sets it to `azure` before its first
save of either. Google reads it before each save and refuses while it says
`azure`. It takes over only if the Worker says Azure is active, so opening its address
directly can't lock Google out. This covers Google being unreachable rather than dead. If Google can't
read it, it asks the Worker which side is active, and saves only if the answer is
Google. If neither answers, it refuses.

**Failback.** A `health-failback` Cloud Run job freezes saves, checks the
copies haven't diverged, copies Azure to Google, sets the writer to `gcp` and
activates Google. While it runs the writer is `failback`, and neither side saves.
It can be run again after stopping at any point.

**Cost:** pennies a month, checked 2026-12-29. A check a minute is about 43,000
requests a month.

| Service | Free allowance |
| --- | --- |
| Workers | 100,000 requests a day, 10 ms CPU each, 5 cron triggers an account |
| Durable Objects | included in the free Workers plan, within its limits |
| Cloud Run | 2 million requests and 180,000 vCPU-seconds a month; an idle instance is free when the minimum is none |
| Container Apps | 2 million requests and 180,000 vCPU-seconds a month, shared with the other Azure apps |

## Chaos tests

**In CI, on every PR.** Every test asserts one rule: *a save reported as
successful is never silently lost*. Faults: storage errors and timeouts on
either cloud, a crash between the save and the copy, copies out of order,
Google returning after Azure took over (with and without access to Azure), a
chat message as the standby's first save, a missing secret; and in the Worker,
flapping checks, both sides down and a save failing part-way.

**Game days**, one a quarter, started by the user. Before each, take a fresh
backup, check the copy is current and have the undo ready.

1. `drill` a failover, log a set on Azure, fail back and find it.
2. Restore the newest R2 backup on a laptop with the owner's key, timed.
3. Remove Google's access to the Azure copy: saves work, the alert arrives, and
   the copy catches up once access is back.
4. Release a broken version: it rolls back without a failover.

## Drill, 30 December 2026

On `health-next.jaywithers.uk`, while `health.jaywithers.uk` still went straight to Google.

| Tested | Result |
| --- | --- |
| Move to Azure by itself | 3 min 20 s after `drill` |
| Emails | Refused by Resend until sent from `jaywithers.uk` (cloudflare#71) |
| Save on Azure, then Google refuses | Yes. Google keeps saving until the first save on Azure |
| `health-failback` | 23 s, and the Azure save was on Google |

Learnt: sign in to the temporary name with the passcode, and check the address bar before
saving. The first test save went to Google by mistake.

## Open questions

Before step 9, settled on 30 December 2026:

- **The slow sign-in page on Azure** was the cold start, about 55 seconds. The Worker now
  keeps the standby awake while it is active
  ([cloudflare#73](https://github.com/jay-withers/cloudflare/pull/73)).
- **The free 100,000 requests a day.** No rate limit: the free plan's single rule wouldn't stop
  one visitor using the lot. `health.jaywithers.uk` reaches the Worker by a route on a proxied
  record, which can fail open, so past the limit people go straight to Google. Turning that on is
  a dashboard step.
- **The token PR plans use** will only read. The one that edits moves to a main-only `apply`
  environment
  ([github-repos#230](https://github.com/jay-withers/github-repos/pull/230),
  [cloudflare#74](https://github.com/jay-withers/cloudflare/pull/74)).

## Steps

| # | Repo | Change | Criteria it delivers | PR | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | factory | This plan, and docs that say what losing the Google project does to the drill key |  | [factory#178](https://github.com/jay-withers/factory/pull/178) | merged 2026-12-29 |
| 2 | cloudflare | An R2 bucket lock on `daily/health/` and `monthly/health/`, shorter than their expiry: today one token shared by three apps could delete every backup | Sixth | [cloudflare#68](https://github.com/jay-withers/cloudflare/pull/68) | merged 2026-12-29 |
| 3 | health | `make restore-local`: decrypt a backup, check it and run the app on it | Sixth | [health#466](https://github.com/jay-withers/health/pull/466) | merged 2026-12-29 |
| 4 | github-repos | health's Azure identity, `rg-health-dev` and environment join, like career's. The user approves the held apply |  | [github-repos#224](https://github.com/jay-withers/github-repos/pull/224) | merged 2026-12-29 |
| 5 | health | The standby's Terraform, as its own root with state in Azure so a Google outage can't block it |  | [health#467](https://github.com/jay-withers/health/pull/467) | merged 2026-12-29 |
| 6 | health | The Azure store, copy on save (off until step 8's Worker answers the writer check), the writer check, `replicate`, `failback`, the alert and the fault tests | Second to fifth | [health#468](https://github.com/jay-withers/health/pull/468), [health#469](https://github.com/jay-withers/health/pull/469) | merged 2026-12-29, switched on by health#472 |
| 7 | health | Deploy to Azure only after Google's smoke test passes, so one bad release can't break both. The standby's secrets from its Key Vault, Microsoft sign-in, and AI features that say they're unavailable. The user stored the passcode and registered Microsoft sign-in |  | [health#470](https://github.com/jay-withers/health/pull/470), [workflows#159](https://github.com/jay-withers/workflows/pull/159), [health#471](https://github.com/jay-withers/health/pull/471) | merged 2026-12-29 |
| 8 | cloudflare | The Worker and its tests, on a temporary hostname, with a full drill | First | [cloudflare#69](https://github.com/jay-withers/cloudflare/pull/69), [github-repos#226](https://github.com/jay-withers/github-repos/pull/226), [health#472](https://github.com/jay-withers/health/pull/472), [cloudflare#71](https://github.com/jay-withers/cloudflare/pull/71) | done 2026-12-30, [drill](#drill-30-december-2026) passed |
| 9 | cloudflare | Put the Worker in front of `health.jaywithers.uk`, on the user's yes. Then set health's standby to that address | First | [github-repos#230](https://github.com/jay-withers/github-repos/pull/230), [cloudflare#74](https://github.com/jay-withers/cloudflare/pull/74), [cloudflare#75](https://github.com/jay-withers/cloudflare/pull/75), [health#479](https://github.com/jay-withers/health/pull/479) | live 2026-12-31. The standby still needs a deploy to pick up health#479 |
| 10 | gcp-observability, security-testing, observability | Leave the minute checks out of requests and SLOs; confirm scans still reach health; make obsview's heartbeat watch the standby's drift check, check Google's own certificate for the name, which the proxy hides, and stop its health card, deploy SLO and delivery view counting the standby's deploys as health's | | [observability#256](https://github.com/jay-withers/observability/pull/256), [health#481](https://github.com/jay-withers/health/pull/481), [gcp-observability#37](https://github.com/jay-withers/gcp-observability/pull/37) | live 2026-12-31. A request with the scanner's user agent gets through; check the scan on Monday 4 January |
| 11 | health, factory | The runbook, the game-day script, a quarterly reminder and the estate docs | All | [health#482](https://github.com/jay-withers/health/pull/482), [cloudflare#77](https://github.com/jay-withers/cloudflare/pull/77) | merged 2026-12-31 |

By hand, by the user: the standby's secrets (the same passcode, so sessions
survive), registering it for Microsoft sign-in, Workers permission on the
Cloudflare token, the Worker's admin and email secrets, and that same admin token
as health's `FAILOVER-ADMIN-TOKEN`.

## Risks and rollback

- **Lost saves:** if Azure was unreachable for the last saves *and* Google then
  fails, the standby lacks them. The alert limits how long that can last, and
  failback finds it.
- **Cloudflare becomes a dependency.** The direct Cloud Run address still
  works, and goes in the runbook.
- **A false switch** needs 3 failures and a ready standby, and failback loses
  nothing.
- **Undoing step 9:** make Google active, then follow the steps in the cloudflare repo's
  README. They need Google's own certificate for the name, which it may not renew
  while the name is proxied. The current one ends on 10 March 2027.
- **Undoing step 6:** empty `failover_url`, merge and deploy. Stop the Worker failing over
  first: the standby keeps an old log and would take saves on top of it.
