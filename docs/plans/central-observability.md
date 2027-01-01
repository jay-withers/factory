# Central observability: a New Relic trial

**Status:** stopped 2027-01-01, replaced by [Sentry](sentry.md): New Relic's free
plan has no MCP, which is how the daily estate check reads the estate. It stays
on gcp-observability until that plan's step 3.
**Owner of decisions:** the user.

## Why

Monitoring is split by cloud: obsview for Azure, gcp-observability for Google,
and no dashboard for AWS (repo-agent). Neither dashboard shows a slow request
step by step, or searches logs across apps. The user wants one place to look,
deeper debugging, less to maintain, and experience with a real tool.

This trials New Relic's free plan on one app, then decides. While both
dashboards stay it is a third thing to look after, so "less to maintain" only
comes if something is retired afterwards.

## Outcome

1. Given a page load on the trial app, when the user opens New Relic, then they
   see that request, the calls it made and how long each took.
2. Given a request with a query string, cookie, client IP or sign-in code, when
   its trace and log lines are exported, then none of those are in them,
   tracebacks included.
3. Given no token, a wrong token or New Relic being down, when the app is used,
   then every page and `/ready` still work.
4. Given 50 requests followed by a scale to zero, when the traces are counted,
   then at least 95% arrived.
5. Given the trial app is sending, when the user opens it in Port, then they see
   its open issues and performance from New Relic. (Met in part: see Decisions.)

## Out of scope

- Alerts, and moving the daily estate check.
- Changing obsview, or retiring either dashboard during the trial.
- The parked apps, market-agent and terraform-root-aks.

## Decisions

- **Hosted, on a free plan** (the user), not one home-made app, a front page
  over both dashboards, or a self-hosted stack that needs an always-on server.
- **Both dashboards stay** (the user), at least until the trial is judged.
- **New Relic** (the user), because Port has an integration for it. Grafana
  Cloud was approved first, but no Port integration was found for it and its
  dashboards can't be embedded there. Datadog has one, but its free plan lists
  only basic monitoring of five hosts.
- **Its free plan:** 100 GB a month in total, one full user, no card, data kept
  at least 8 days. Past 100 GB it stops taking data until the next month.
- **Sent over OpenTelemetry**, so changing tool means changing an endpoint and a
  token.
- **gcp-observability first.** It holds no health or money data, and its pages
  wait on several Google APIs, so traces should be useful.
- **Traces and logs, no app metrics.** Apps that scale to zero make poor metric
  sources, and request rate, errors and speed can be read from traces.
- **No cloud credentials in New Relic.** Apps push with an ingest key, which
  can't read anything back. Letting it query each cloud would give a third party long-lived access.
- **Only listed fields leave.** Route template, method, status, timing,
  outbound host, app name, version, cloud, and the app's own log lines. Never a
  query string, body, header, cookie, client IP, user agent or sign-in callback.
  Log lines and tracebacks are free text, so their URLs lose the query string.
- **Sent in the background and flushed at shutdown.** Cloud Run slows the CPU
  between requests, so some may arrive late or be lost. The trial measures it.
  CPU that is always on would cost money.
- **The dashboard is made by hand during the trial.** A Terraform repo for it
  comes only after a yes.
- **Port reads New Relic with a key that isn't read-only** (the user,
  2027-01-01), for the trial only. New Relic's free plan can't change a group's
  role, so the key belongs to a separate Basic user, `port`, whose group is a
  product admin. It may be able to change things in New Relic, but reaches
  nothing else, and deleting that user ends it. Port then holds performance
  data, which isn't public, unlike everything else it holds.
- **Decide that again before health or finances send anything**: the key could
  read their data too.

- **Port shows a score, not response times** (found 2027-01-01). Its integration
  fills in response time, throughput and error rate only for apps running New
  Relic's own agent. It does show service levels, but seemingly scored over the
  last hour, so an app nobody has just visited reads blank.
- **The two service levels are made by hand**: 95% of page requests under 3
  seconds, and 99% without a 5xx, over 7 days, leaving out `/static`. New Relic's
  automatic ones count a metric we don't send, so they were changed to count
  `Span`.

## Open questions

- Is EU storage free? The account is in the EU (2027-01-01), but New Relic's
  pricing lists EU storage as a paid extra of $0.05 a GB. Check its usage page
  after the first week.
- Carry on after two weeks? Yes only if most of these hold: the user opened
  New Relic by choice and it was bearable on a phone; it explained a slow or
  failed request the dashboards couldn't; outcome 4 was met; pages and cold
  starts got no noticeably slower; and usage stayed under 10% of the free plan.

## Steps

| # | Repo | Change | Criteria it delivers | PR | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | factory | This plan | | #202 | done |
| 2 | (New Relic) | The user signs up on the free plan, without a card, picking the EU only if it is free, and makes an ingest key | | | done 2027-01-01, EU |
| 3 | appkit | A `telemetry` module and an `otel` extra, adapted from career's Azure-only one | 2, 3 | appkit#55 | done, v0.15.0 |
| 4 | gcp-observability | Turn it on, with an `OTLP-TOKEN` secret the user fills in. Then a new revision picks it up | 1, 3, 4 | gcp-observability#41 | done 2027-01-01, v0.7.0. 50 of 50 test visits arrived, and their fields held nothing private |
| 5 | factory | The architecture deck, delivery.md and greenfield.md | | #203 | done |
| 6 | (Port) | The New Relic integration, for the trial app | 5, in part | | done 2027-01-01 |
| 7 | (the user) | Use it for two weeks, then answer the open question | | | dropped |

After a yes, a second plan covers a Terraform repo for the dashboards, the
other apps (repo-agent first, as AWS has nothing) and which old pages to retire. It would also put the service levels in Terraform, and have
developer-portal's daily sync copy their 7-day scores into Port, in place of Port's
own integration and its key. health and finances join only once the user has seen
exactly what the trial sent.

## Risks and rollback

- **Personal data reaches a third party.** The list of allowed fields, its
  tests, and starting with the least private app.
- **Slower cold starts from the extra libraries.** Over half a second counts
  against carrying on.
- **The free plan shrinks.** Only the endpoint and token change.
- **Port's New Relic key is stolen.** It could change New Relic's settings and
  read the trial app's data. Delete the `port` user.
- **Undo:** remove the Port integration, delete the account, and revert step 4.
  That revert deletes the secret, so its `cd-terraform` run waits for the user's
  yes. Nothing else depends on it.
