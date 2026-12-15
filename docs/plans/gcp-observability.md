# Google observability: gcp-observability

**Status:** in progress
**Owner of decisions:** the user. Open questions below need their answer.

## Why

obsview runs on Azure and reads only the Log Analytics workspace. health left
it when it moved to Cloud Run, so Google apps have only Cloud Monitoring's
alert emails, and a Google deploy records no event. The user wants a dedicated
observability app per cloud, with no Azure dependency, so it keeps working in
an Azure outage, with the same views as obsview and its own central log store.

## Outcome

- Given an Azure outage, when the app is opened, then every page still works.
- Given a Google app deploys or runs a job, when the app is opened, then the
  event shows, read from the central log bucket.
- Given the app, when its code, workflows and settings are searched, then there
  is no Azure SDK, identity, secret or variable.
- Given a month of running, when the budget reports, then the extra spend is
  pennies at most.

## Out of scope

- Changing obsview, or watching Azure apps from Google.
- Alerting: it stays in Cloud Monitoring, as in health.
- An uptime check, which would keep waking a service that scales to zero.

## Decisions

- A new app and repo, `gcp-observability`, not obsview with a Google source
  (user: it must survive an Azure outage).
- The same views as obsview: deploys, jobs, errors, requests and SLO, costs,
  platform, security, delivery (user).
- A central log bucket `estate` in a new project,
  `jaywithers-observability-dev` (user: a dedicated Google workspace). A sink
  on the `apps` folder and the platform project routes logs into it, 30 days.
- Workflow events are structured log entries there, one log name per kind:
  `deployments`, `ops-events`, `costs`, `vulnerabilities`, `delivery`.
- The observability project is the metrics scope for every app project.
- Python, FastAPI and appkit, like health, on Cloud Run in `europe-west1`,
  scale to zero, behind the passcode.
- The app never holds a GitHub token: scheduled workflows write the feeds.
- Costs come from the billing export to BigQuery.
- Bindings outside the app's own project are made in gcp-landingzone's
  hand-applied `bootstrap`. The runtime account reads the log view, metrics
  and Cloud Run; workflows may only write log entries. Those reads are granted
  after the app's first apply, which creates the account.
- Anyone who can write log entries could forge rows, as on Azure. The app
  trusts a `deployments` row only from a workflow run of the app it names, and
  the feeds only from this repo's runs.

## Open questions

None.

## Steps

| # | Repo | Change | Criteria it delivers | PR | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | factory | This plan | | #124 | done |
| 2 | github-repos | Add the `gcp-observability` repo. The user applies | | github-repos#192 | done |
| 3 | gcp-landingzone | `bootstrap`: project, deploy identity, public invoker, log bucket and sink, metrics scope, write bindings, BigQuery dataset; then `observability` as a `foundation` registry reader. The user applies | no Azure, events | gcp-landingzone#22, #23 | done |
| 4 | none (the user) | Turn on the billing export into the dataset | costs | | done |
| 5 | workflows, github-repos | `cloud: gcp` deploy records a `deployments` entry in `GCP_EVENTS_PROJECT`, which github-repos sets. A failed write only warns. A shared script waits for the feeds (steps 9, 10) | events | workflows#134, github-repos#194 | done |
| 6 | gcp-observability | Service and runtime account; deploys, jobs, errors and SLO pages; a check that nothing is Azure. The user applies | outage, no Azure | gcp-observability#2 | done |
| 7 | gcp-landingzone | `bootstrap`: the runtime account's reads of the log view, metrics and Cloud Run. The user applies | no Azure, events | gcp-landingzone#25 | merged |
| 8 | health | Take the new workflows release | events | health#392 | done |
| 9 | gcp-observability | Costs and platform pages, and the costs workflow | costs | gcp-observability#6 | merged, deploy pending |
| 10 | gcp-observability | Security and delivery feeds and pages | events | gcp-observability#6 | merged, needs the GitHub App |
| 11 | factory, security-testing | Architecture map, delivery.md, greenfield.md, scan target | | security-testing, factory | in progress |
| 12 | cloudflare | Optional: `observability-gcp.jaywithers.uk`, mapped by hand | | cloudflare#55 | DNS merged; mapping by hand |

## Risks and rollback

- **Quota or cost surprise.** Log ingestion is free to 50 GiB a project a
  month. The budget alert is the notice.
- **The sink copies logs**, so a log is stored in its own project too unless
  excluded there. Check the ingestion figures after step 3.
- Rollback is removing the sink and the project. Other apps' deploys write
  into it, but only warn when that fails.
