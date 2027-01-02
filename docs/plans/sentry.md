# Errors in Sentry

**Status:** in progress (approved by the user 2027-01-01)
**Owner of decisions:** the user.

## Why

The user rarely opens the dashboards: the daily estate check reads obsview and
gcp-observability over MCP instead. They still want errors from every app in one
place, readable by Claude and shown in Port, in a widely used tool. New Relic was
[tried first](central-observability.md), but its free plan has no MCP.

## Outcome

1. Given an app or one of its background jobs crashes or logs an error, when
   Claude reads Sentry, then there is one issue for it, with its version, its
   page's route or job's name, and where in the code it happened.
2. Given a request with a query string, cookie, client IP or typed value, when
   its error is sent, then none of those are in it, and nor is the exception's
   message.
3. Given no Sentry address, a wrong one, or Sentry being down, when an app is
   used, then every page and `/ready` still work.
4. Given the same error thousands of times, when it is logged, then what is sent
   is capped, so the month's allowance lasts.
5. Given an open issue, when the user opens Port, then it is there.
6. Given a workflow fails on a default branch, or a deployment fails, when
   Claude reads Sentry, then there is an issue naming the repo and workflow,
   with a link to the run and the failed job's log.
7. Given a deployment succeeds, when Claude reads Sentry, then that version is
   recorded as a release deployed at that time, so an error can be traced to the
   version it first appeared in.
8. Given a slow page, when Claude reads Sentry, then it sees the page's route,
   how long it took and which outside calls it waited on, with nothing typed or
   personal in it.
9. Given the daily estate check runs, when Sentry has new issues, then it
   reports them, and it can't change anything in Sentry.

## Out of scope

- A searchable copy of every log line.
- Successful workflow runs other than deployments, and failures on pull requests.
- Deployment statistics (how often, success rate, lead time, time to fix):
  obsview and gcp-observability already work these out, and serve them over MCP.
- obsview, security-testing and repo-agent, until this has proved useful.
- The parked apps, market-agent and terraform-root-aks.
- Replacing obsview or gcp-observability: they also cover costs, backups,
  deployments, security findings and drift.

## Decisions

- **Sentry** (the user, 2027-01-01). Of New Relic, Grafana Cloud, Honeycomb and
  Sentry, it was the only one found with a free plan, MCP on that plan and a
  Port integration.
- **Its free plan**: one user, 5,000 errors a month, kept 30 days. The account
  is in the EU region, which can't be changed later.
- **Proved first, 2027-01-01**: one made-up error was read by Claude, by a cloud
  scheduled task and by Port's integration, whose token needs only read access.
- **Errors first, from a list of allowed fields**, built in `appkit.sentry`.
- **Slow pages next, once errors work** (the user, 2027-01-01). The free plan
  takes 5 million timing records a month.
- **Failed jobs' logs go too, passing ones don't** (the user, 2027-01-01). They
  are already public on GitHub, which masks secrets, and about 24 runs a week
  fail on default branches.
- **GitHub's failures are collected on a schedule, not by a webhook** (the user,
  2027-01-02): nothing public to secure. It asks for every 30 minutes, but
  GitHub starts schedules hours late, so a failure can take hours to show.
- **Cloud logs stay as they are.** Both dashboards and the daily check read them,
  and they cost nothing today.
- **career keeps Application Insights**, since only its errors go to Sentry.
- **The daily check waits for read-only access.** Listing permitted tools on the
  test task didn't hide Sentry's write tools, and an error can carry a
  stranger's text.

## Open questions

- How can the daily check's access to Sentry be made read-only?
- Is it useful enough to add obsview, security-testing and repo-agent?

## Steps

| # | Repo | Change | Criteria it delivers | PR | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | factory | This plan | | #206 | done |
| 2 | appkit | A `sentry` module and extra | 1–4 | appkit#56, #57, #58, #60 | done, v1.0.1 |
| 3 | gcp-observability | Sentry in, New Relic out of the app | 1–5 | gcp-observability#42 | live 2027-01-01, v0.8.0, DSN stored |
| 4 | appkit, gcp-observability | Remove what New Relic leaves: `telemetry` and the `otel` extra, then the `OTLP-TOKEN` secret and `otlp_endpoint` output, kept until v0.7.0 is no longer a rollback target. Deleting the secret holds its `cd-terraform` run for the user's yes | | appkit#59 | appkit done, v1.0.0 |
| 5 | finances | Errors to Sentry | 1–5 | finances#408 | live 2027-01-02, v0.47.0, DSN stored; a forced error from its `digest` job arrived the same day |
| 6 | health | Errors to Sentry, and no exercise names, dates or Garmin IDs in its log lines. Its Azure standby sends nothing | 1–5 | health#493 | live 2027-01-02, v0.86.0, DSN stored |
| 7 | career | Errors to Sentry | 1–5 | career#380 | live 2027-01-02, v0.35.0, DSN stored |
| 8 | gcp-observability | Failed runs on default branches and failed deployments, with their logs, and each successful deployment as a release | 6, 7 | gcp-observability#43 | merged 2027-01-02; waits for the user to store its two secrets |
| 9 | appkit, then gcp-observability, finances, health and career | Page timings | 8 | | |
| 10 | (claude.ai) | The daily estate check reads Sentry | 9 | | |
| 11 | (the user) | Remove New Relic's Port integration, keys and account | | | |

## Risks and rollback

- **Personal data reaches a third party.** The allowed fields and their tests,
  and starting with the least private app.
- **The free plan shrinks or the allowance runs out.** The cap in each app; the
  cloud logs still have every error.
- **Undo:** disable the app's `SENTRY-DSN` secret and start a new revision.
  Nothing else depends on it.
