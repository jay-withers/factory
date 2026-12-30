# Daily estate check instead of alerts

**Status:** in progress
**Owner of decisions:** the user. Open questions below need their answer.

## Why

The estate emails an alert for each thing that breaks, from Azure Monitor and
Google Cloud Monitoring, so problems arrive as many separate mails. Both
observability apps now serve read-only MCP, so a Claude cloud scheduled task
can read them every morning and report everything in one place. When this is
done, one daily report replaces the alerts it can see. Only the few alerts
covering what it can't see still email.

## Outcome

- Given the scheduled task "Daily estate check", when it runs each day at
  08:00 Europe/London, then it reads obsview and gcp-observability over MCP
  for the last 24 hours.
- Given something needs attention, when the check runs, then it comments on
  the open factory issue labelled `estate-check` (creating it if none is
  open), naming only the app and the kind of problem, since every repo is
  public. The detail stays in the private claude.ai run.
- Given all clear, when the check runs, then it closes an open
  `estate-check` issue and otherwise changes nothing.
- Given the check can see what an alert watched, when this plan is done,
  then that alert no longer exists.
- Given an alert watches something the check can't see, then it stays.
- Given something was reported, when the issue comment is posted, then the
  run looks for each problem's likely cause and ends with the evidence, its
  confidence and a suggested fix, or "cause not found".

## Out of scope

- The alerts and budgets that stay (see Decisions).
- market-agent and terraform-root-aks: both are parked; their alerts stay
  as they are.
- Teaching gcp-observability's `errors` tool to read Cloud Run's crash lines
  logged below ERROR, which would let health and finances' crash alert go
  later.

## Decisions

- **Replace the alerts the check can see** (the user, 2026-12-27), not
  keep both.
- **Daily at 08:00 Europe/London** (the user), not more often.
- **Report through one rolling GitHub issue in factory** (the user), not
  email or a dashboard. Because every repo is public, the issue gives only
  app and kind; the detail stays in the private claude.ai run.
- **Keep what the check can't see** (the user): the landing zone's
  security and service-health alerts, the Log Analytics daily-cap alerts
  (management's `law_daily_cap`, azure-container-apps' `log_quota`, which
  keeps its action group) and every budget (Azure and AWS).
- **Keep health and finances' `backup_missing`**: only it counts the log
  line a real backup writes. A job run can't tell a real backup from
  smoke's selfcheck.
- **Keep health and finances' `service_crashed`**: Cloud Run logs some
  crash lines below ERROR, which gcp-observability's `errors` tool doesn't
  read.
- **Repeated 4xx responses are an accepted loss.** The removed `app_error`
  rule fired on repeated 4xx as well as 5xx; obsview's MCP tools show only
  5xx and error lines, so a path that keeps returning 403, 404 or 422 now
  goes unreported.
- **The task gets only the two observability connectors**, trimmed after
  creation, since the server attaches every account connector by default.
- **Drift off Azure arrives as a `drift` issue in its own repo** (added
  2026-12-28). Those roots write no `OpsEvents_CL` row, and an issue in
  factory would need a new cross-repo credential, so the task has the five
  repos (repo-agent, health, finances, gcp-observability, gcp-landingzone)
  as read-only sources and lists their open `drift` issues.
- **It investigates but never fixes** (the user, 2026-12-30). It reports
  first, so a stuck investigation can't delay the issue, and the findings stay
  in the private run.
- **It can read every repo's code except the two parked ones** (the user,
  2026-12-30), so an Azure app's problem can be traced as far as a Google
  one's. A new repo has to be added to the task by hand.

## Open questions

None.

## Steps

| # | Repo | Change | Criteria it delivers | PR | Status |
| --- | --- | --- | --- | --- | --- |
| 0 | (claude.ai) | Create the scheduled task, test run | 1–3 | trig_016SJPBf3gVrYa1ynUuv6FxT, test run opened #148 | done |
| 1 | factory | This plan | | #149 | done |
| 2 | azure-container-apps | Remove `workload_crashed`, `app_error`, `ops_event_bad`, `ops_events_silent` | 4, 5 | azure-container-apps#128 | merged, apply pending |
| 3 | security-testing | Remove the `findings` alert | 4 | security-testing#214 | merged, apply pending |
| 4 | health | Remove `job_failed` | 4, 5 | health#445 | merged, apply pending |
| 5 | finances | Remove `job_failed` | 4, 5 | finances#378 | merged, apply pending |
| 6 | observability, career, workflows, github-repos | Docs naming the removed alerts | 4 | observability#238, career#342, workflows#145, github-repos#214 | merged |
| 7 | factory | delivery.md and the architecture deck | 4 | #150 | merged |
| 8 | workflows, factory, (claude.ai) | Drift off Azure opens a `drift` issue the check reads | 1 | workflows#149, this repo's docs | merged; callers move with Renovate |
| 9 | (claude.ai), factory | Investigate the likely cause after reporting | 6 | this repo's docs | done |

Steps 2–5 each open a `terraform-pending` issue. Applying them is the
user's step, and can wait until the check has run for a few mornings.

## Risks and rollback

- **The check stops running** (connector token rotated, scheduled task
  paused or failing). Nothing would email. The check reports a connector it
  can't read, but not its own absence. Notice: no comment and no closed
  issue for days. Rollback: revert the step's PR and apply it.
- **A false all-clear** from a model misreading a tool. The prompt asks for
  every tool's outcome in the run's final message, so a run can be audited.
- **Rollback of any step** is a revert PR and a new `cd-terraform` run; the
  alert definitions are in git history.
