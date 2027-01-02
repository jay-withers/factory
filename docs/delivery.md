# Delivery: how a change reaches Azure

How code and infrastructure get from a merged PR to the `dev` environment,
across every `jay-withers` repo. The mechanics live in
[jay-withers/workflows](https://github.com/jay-withers/workflows) (shared
reusable workflows) and
[jay-withers/github-repos](https://github.com/jay-withers/github-repos)
(identities, permissions, required checks). Each repo's own workflows are thin
callers. This page is the map. Each repo's README and CLAUDE.md cover its own
details.

## The flow

```text
PR ──► required checks ──► merge (you, or Renovate auto-merge)
         │                    │
         │                    ├─► cd-tag ──► version tag
         │                    │      └─ app files changed? ──► cd-publish
         │                    │                                 ├─ build + push image (ghcr.io)
         │                    │                                 ├─ wait for cd-terraform to finish
         │                    │                                 └─ gate: no major, Terraform applied, nothing held?
         │                    │                                      ├─ yes ──► deploy: `make deploy IMAGE_TAG=<tag>` to dev
         │                    │                                      │            └─ `make smoke` ──► fails? roll back
         │                    │                                      ├─ only your docs/chore commits ──► no deploy, no hold
         │                    │                                      └─ no ──► `deploy-pending` issue
         │                    │                                                └─ your yes: run cd-publish with the tag ──► deploy
         │                    │
         │                    └─► cd-terraform (terraform/** changed) ──► plan dev
         │                           ├─ only adds or in-place changes ──► apply
         │                           └─ deletes or replaces, or an admin repo ──► `terraform-pending` issue
         │                                           └─ your yes: Run workflow ──► apply
         │
         ├─ terraform-plan: dev plan, commented on the PR (fails on error)
         └─ container-build: image builds and passes Trivy (skipped = pass)
```

- **App code:** `cd-tag` creates a tag on every merge. It calls `cd-publish`
  only when `src/`, `Dockerfile`, `pyproject.toml` or `uv.lock` changed since
  the previous tag. `cd-publish` runs as jobs inside the `cd-tag` run. Only
  manual runs appear under cd-publish in the Actions sidebar, each named
  after the tag it deploys (`run-name: ${{ inputs.version }}`); a merge's
  run keeps cd-tag's name, since GitHub ignores `run-name` in a called
  workflow.
- **Releases deploy themselves, whoever merged them, unless they carry a major**
  (`deploy-on-merge: no-majors`, workflows v1.50.0+). The shared deploy's
  `gate` job also holds a release while Terraform is waiting or failed, and any
  release while an earlier one is held. A person's release whose commits since
  the last tag are all `docs`/`style`/`test`/`ci`/`chore` (not `(deps)`) neither
  deploys nor holds (v1.43.0+). See
  [What waits for you](#what-waits-for-you-and-how-you-hear-about-it).
- **Infrastructure:** `cd-terraform` applies dev on any merge that touches
  `terraform/**` (`apply-on-merge: true`, v1.50.0+), **unless the plan deletes
  or replaces anything**: then it applies nothing and waits for a run by hand
  (Actions → Run workflow), which applies exactly the plan it prints. So read
  the PR's plan comment before merging: an in-place change goes live unasked.
- **One merge applies before it deploys.** A release waits for `cd-terraform`
  (`wait-for-terraform`), so code never goes live ahead of the secret or job it
  needs. The reverse order takes two PRs: to remove something the live app still
  uses, deploy the release that stops using it first.
- **Still only plan on merge:** github-repos, azure-landingzone and
  gcp-landingzone, whose identities have admin rights and whose PRs show no plan,
  by decision (2026-12-28); and market-agent and terraform-root-aks, which are
  parked. market-agent also still holds every release a person merges.
- **Every app deploy is smoke-tested, and rolls back on failure.** See
  [Smoke test and rollback](#smoke-test-and-rollback).
- **Redeploy an existing tag:** run `cd-publish` from the Actions tab with the
  tag. Do this after a failed deploy, or after an apply that recreated a job
  (it comes back on Terraform's placeholder image).
- **Only dev** is ever applied or deployed.

Repos with this flow:

- career, security-testing: app + infra. career's `/mcp` takes
  its own token (`MCP-TOKEN` in its Key Vault), set by hand like its other
  secrets. So is its Sentry address (`SENTRY-DSN`), which it runs without.
- repo-agent: app + infra on AWS. `cd-publish` attaches `repoagent.zip` to the
  release and deploys it to Lambda. Its secrets are in Parameter Store, set
  with `make secrets`.
- health, finances, gcp-observability: app + infra on Google Cloud, deploying
  to Cloud Run. Each one's `/mcp` takes its own token (`MCP-TOKEN`). Terraform
  creates the secret and its accessor grant, and the user stores the value by
  hand, like the other secrets. `/mcp` answers 503 before the apply and 404
  until a value is stored. The rest of the app is unaffected either way.
  Each one's Sentry address (`SENTRY-DSN`) is made the same way. A new
  revision picks it up, jobs on their next run, and the app runs without it.
  health also has a standby on Azure, which cloudflare's failover Worker sends people to
  when Google fails ([the plan](plans/health-failover.md)). `cd-publish` deploys each release to it once
  Google's smoke test has passed, as the app `health-standby`, with its own lock and
  issues; `make deploy-standby` does it without Google. It has a second Terraform root with Azure-held
  state, applied by its own `cd-terraform-standby`, so an Azure failure doesn't
  hold Google's releases. An open `terraform-pending` issue for either root does.
  Its `failover_url` turns on copying saves there, an hourly `health-replicate` job and
  an alert; health's README has the order to do it in. `schedule-game-day` opens an issue
  each quarter for the user's failover exercise, from health's `docs/failover-runbook.md`.
- observability: obsview (its dashboards app, which replaced Grafana), app +
  infra. Its `make deploy` sets the whole env with `--replace-env-vars`, so a
  container app secret leaves its env (deploy) before Terraform removes it
  (apply), in two PRs. Its `/mcp` token is a Terraform `random_password` held as the
  container app secret `mcp-token`. `make deploy` stops until that output
  exists, which the wait for Terraform takes care of on a merge.
- market-agent: app + infra. An apply that recreates its dashboard
  certificate on `cae-platform-dev` runs locally.
- azure-container-apps: infra.
- github-repos: infra, one main-only environment and no PR plan. See
  [Identities and permissions](#identities-and-permissions).
- cloudflare: infra, applied to Cloudflare, not Azure: the `jaywithers.uk` DNS
  records, the backup bucket, and the failover Worker in front of `health.jaywithers.uk`
  ([the plan](plans/health-failover.md)). Applies run in its main-only `apply` environment. A merge that changes the Worker's code
  uploads it. The Worker's secrets are set in Cloudflare's dashboard.
- developer-portal: infra, applied to Port, not Azure, plus `schedule-catalogue`,
  which copies every public repo into Port each morning. Applies, the drift check
  and the sync all run in its main-only `apply` environment, so there is no PR plan.
- azure-landingzone: infra, one main-only `apply` environment and no PR plan,
  like github-repos. cd-terraform has a job per component (management →
  governance → connectivity → landingzones), chained so a manual run applies
  in order and stops at the first failure. Each component gets its own
  `terraform-pending` issue. `bootstrap` (local state) is always `make apply`.
- terraform-root-aks: infra, in `dev` as the identity the landing zone vends
  (`uai-aks-dev`), not a `state_consumers` one.
- template-repo-terraform-root ships a dormant `cd-terraform` that switches
  on once a repo made from it adds `terraform/backends/dev.hcl`.
- gcp-landingzone: infra on Google Cloud, one main-only `apply` environment
  and no PR plan, like azure-landingzone. `bootstrap` is always applied by
  hand; its later components use cd-terraform with `cloud: gcp`.
- aws-landingzone: infra on AWS, applied by hand only (`make apply`, signed in
  with `aws login`), so it has no `cd-terraform` and no pipeline identity.

Some repos log in as identities a landing zone creates, not github-repos.
github-repos' `pipeline_environments` creates their GitHub environments and
variables, plus the events grant for the Azure ones (see
[Identities and permissions](#identities-and-permissions)).

## Smoke test and rollback

A green `az containerapp update` only means Azure accepted the image. Every app
scales to zero, so a revision whose container never starts can go live
unnoticed. So the shared `container-apps-deploy.yml` (workflows v1.13.0+)
proves each deploy, for any repo whose Makefile has a `smoke` target. From
workflows v1.42.0 each stage is its own job, so a run's graph shows
`Gate (dev)`, then `Deploy` holding `Deploy`, `Test`, `Rollback` (skipped
unless something failed) and `Report`, all under one lock per repo, environment and `app` so no
other deploy can land between them:

1. `make deployed-tag` records the tag live now (nothing for Terraform's
   placeholder image).
2. `make deploy IMAGE_TAG=<tag>`.
3. `make smoke IMAGE_TAG=<tag>` runs workflows' `scripts/smoke.sh`, fetched
   at the commit `cd-publish.yml` pins (v1.30.0+). For an app it checks
   that the configured image is right and that `/healthz` on the app's
   default FQDN reports `version == <tag>`, waiting up to 5 minutes for a cold
   start. Then `/readyz` must answer 200. For a job it checks the configured
   image, then starts **one `selfcheck` run** of it: the job's own template
   (image, identity, env, secret references) with its args swapped for
   `selfcheck`, through ARM's `jobs/start` API (`az containerapp job start
   --args` rebuilds the template from its flags and drops the env). The app's
   `selfcheck` command loads settings, resolves the secrets the job reads and
   reaches its storage or database, then exits. It never emails, calls an LLM,
   trades or scans. Every job's run starts before any is awaited (10 minutes
   at most). With `browser-check: true` (workflows v1.30.0+; career,
   finances, health, observability) it also loads each app's `/` in Chromium once `/readyz`
   passes, which is the login page, unauthenticated: anything but a 200, or
   any console error (a CSP block is one), fails. From v1.42.0 Chromium
   installs in the Test job, after the deploy, so a CDN blip there (or any
   other Test setup failure) rolls the release back, and the issue says the
   Test stage failed before the smoke test ran. Before v1.42.0 it installed
   before deploying and a blip left dev untouched.
4. If step 2 or 3 fails, the workflow redeploys and smoke-tests the recorded
   tag with `SMOKE_PHASE=rollback` (workflows v1.14.0+), then **fails the run
   anyway**. On a rollback the selfcheck runs are skipped, and so is `/readyz`
   for an image without `version`: the old image may predate them, and it has
   already run here. The `deploy-failed` issue says whether
   the rollback held. To try the release again, run `cd-publish` with the
   tag (or *Re-run all jobs*): *Re-run failed jobs* repeats only Test and
   Rollback against the rolled-back version, so it can never land it.

The Environments page records one deployment per run, from the Deploy job
(v1.42.0+), so it shows that Azure accepted the image, not whether the
smoke test passed. A rolled-back release still shows there as deployed.
`Deployments_CL` (obsview's Deploys page) has the real outcome.

Repos with it: health, finances, career, market-agent, observability
(apps, most with jobs; health's and finances' are Cloud Run, below, and health's standby a container app); security-testing (jobs).
repo-agent's `make smoke` is its own: it runs `selfcheck` on the Lambda function.
`scripts/smoke.sh` (and `smoke-cloud-run.sh`, below) lives in
jay-withers/workflows, and each repo's
`make smoke` fetches it at its pinned commit. Change it there, and it reaches
each repo with that repo's next pin bump.

- **Keep `version` in `/healthz`.** Without it the check falls back to
  "the latest ready revision runs the image", a weaker test that exists only
  so a rollback to an older image passes.
- **Keep `selfcheck` side-effect free, and complete.** It runs on every
  deploy, so anything it sends is sent every time. And a secret a job starts
  reading but `selfcheck` doesn't check deploys green and fails at the first
  scheduled run.
- **A rollback moves the image, nothing else.** A release that changes stored
  data or a schema in a way the previous version can't read must not rely on
  it.
- **One environment, one revision.** There's no staging and no blue-green: with
  one replica and one user, the gain over rolling back is seconds of downtime,
  against `revision_mode = "Multiple"` and traffic management in every app.

## Backups

health, finances and career each run a nightly **backup job**
(`<app> backup`: 02:30, 02:45 and 03:00 UTC) that copies its documents, exactly
as stored, to the cloudflare repo's R2 bucket `jw-app-backups`, off the app's
own cloud. Each copy is age-encrypted to the owner's offline key and to a
**drill key** in the app's Key Vault (health, finances: documents in Cloud
Storage and secrets in Secret Manager), then downloaded, decrypted with the drill
key, compared byte for byte and parsed, so every run proves its copy restores.
`daily/<app>/<timestamp>/` is kept 30 days and `monthly/<app>/<yyyy-mm>/` a
year, by R2 lifecycle rules in the cloudflare repo; nothing in the apps deletes.
health's are also locked, a day short of that, so not even the R2 token can
delete them early.

- **A failed run** is a failed job, which obsview or gcp-observability shows
  and the daily estate check reports. For health and finances, the
  missing-backup alert also emails once 25 hours pass without a verified copy.
  Its log names each problem as `backup: FAIL ...`.
- **Each app needs three secrets (Key Vault or Secret Manager) before the first release with the
  job deploys:** `R2-ACCESS-KEY-ID`, `R2-SECRET-ACCESS-KEY` (one R2 token,
  Object Read & Write on that bucket only, shared by the three apps) and its
  own `BACKUP-AGE-DRILL-KEY`. The backup job's `selfcheck` checks all three, so
  a missing one fails the smoke test and rolls the release back (finances'
  first deploy did exactly that).
- **The owner's private key never goes to Azure, CI or a repository.** The drill
  key lives in the app's own project or vault, so if that is lost too, the
  owner's key is the only one that opens the backups. June's game day (health's
  `docs/failover-runbook.md`) tests it against all three apps.
- **To restore,** download the files and run `make restore-local` in the app's repo
  (appkit's `appkit.restore`). It asks for the owner's key and writes only local files,
  and `make run` then never touches live storage. Copying one back to the cloud is by
  hand: the app's README has the steps.
- The job is appkit's `appkit.backup`. Each app's `backup.py` only declares
  its documents, so a fix goes in appkit and reaches every app on its next
  appkit bump.

## Deploy history

Every Azure run of `container-apps-deploy.yml` (workflows v1.16.0+; for
`cloud: gcp` see the Google Cloud section) ends by writing one row to `Deployments_CL` in the platform's Log Analytics workspace, through
the Logs Ingestion API: repo, app, version and previous version, outcome
(`success`, `untested`, `rolled_back`, `failed`), `renovate`, `manual` (a
person's change, including any run by hand that resolves a hold, whoever
authored the tag) or `redeploy`
trigger, commit, run URL and lead time. It runs whatever the outcome (from
v1.42.0, in the separate `Report` job), unless a stage was cancelled, after
the `deploy-failed` issue step, so a failed post turns the run red without
reading as a failed deploy. health's standby is there as `health-standby`; its Google
deploys aren't.

- **It needs** `EVENTS_INGESTION_ENDPOINT` and `EVENTS_DCR_IMMUTABLE_ID` on the
  repo's `dev` environment and `Monitoring Metrics Publisher` on
  `dcr-platform-events-dev`. github-repos sets both for a consumer with
  `send_events = true`. Without the variables the step is skipped with a
  notice.
- **A repo records nothing until its pin reaches v1.16.0.**
- **`OpsEvents_CL`** sits beside it: one row per check result, `Kind` and
  `Name` saying what was checked, `Status` `ok`, `failed`, `drifted`,
  `pending`, `expiring`, `overdue` or `running`. Seven emitters so far:
  - **drift**, nightly from `schedule-drift.yml` in every repo with a
    cd-terraform (workflows' `terraform-deploy.yml` with `drift: true`,
    v1.20.0+ so `TF_VAR_*` variables reach the plan). It never applies and
    never opens a `terraform-pending` issue; a drifted root is a green run.
    From v1.24.0, a plan with changes while the root's `terraform-pending`
    issue is open records `pending`, not `drifted`: a merged change waiting
    for its apply (terraform-root-aks while #94 waits). obsview and the
    daily estate check don't count it, since the issue has already emailed.
    Off Azure (health, finances, gcp-observability and gcp-landingzone on
    Google Cloud, repo-agent on AWS) there's no row: a `drift` issue
    stands in for it (v1.49.0+, see [What waits for
    you](#what-waits-for-you-and-how-you-hear-about-it)). health's Azure
    standby does write rows, but its `gcp` topic makes their heartbeat read
    `removed`, so nothing says if that check stops running.
  - **expiry**, nightly from observability: TLS on every custom domain.
  - **heartbeat**, daily from observability: one per Container Apps job,
    cadence learned from 30 days of system logs, so adding a job needs no
    edit anywhere. A job Resource Graph no longer lists reads `removed`, not
    `overdue`, so deleting one needs no edit either. Plus one for
    `Deployments_CL` (overdue after 14 days), and a `check:` one per daily
    check (each root's drift, cost-feed, vuln-feed, delivery-feed, expiry,
    session), overdue after 36 hours without a row. A drift root whose repo `gh repo list` no
    longer shows (renamed, archived or deleted), or that has the `gcp` or
    `aws` topic, reads `removed` instead.
  - **session**, nightly from observability: one per billable category
    (firewall, running AKS, a VM not deallocated, gateways, a non-Developer
    bastion, a workload profile), `running` when one is still up. Tag a
    resource `session-until=YYYY-MM-DD` to keep it overnight on purpose.
  - **cost-feed**, daily from observability: whether the cost feed below
    posted.
  - **vuln-feed**, daily from observability: whether the vulnerability
    feed below posted.
  - **delivery-feed**, daily from observability: whether the delivery feed
    below posted.
- **`Costs_CL`** holds cost per day, resource (`ResourceId`) and service,
  with the resource group read from the ID, which observability's
  `schedule-costs` reads from Cost Management and re-sends for the last
  seven days each night. Readers take each day's rows from the latest run
  that posted it and sum them. It shows the charge before any credit,
  i.e. what pay-as-you-go would bill. obsview's Costs view reads it.
- **`Vulnerabilities_CL`** holds every repo's open security findings as a
  daily snapshot from observability's `schedule-vulnerabilities`: open
  code-scanning alerts (Trivy, CodeQL), open Dependabot alerts, and every
  checkov skip on the default branch as an `accepted` waiver. It reads
  GitHub as a read-only GitHub App (`SECURITY_FEED_APP_ID` and
  `SECURITY_FEED_APP_KEY` on observability's `dev` environment, set by
  hand). Readers take the newest run that finished (its last row,
  `run-complete`, posts only once every row before it has); a repo with
  nothing open gets one `none` row, and one with no source enabled an
  `unscanned` row. obsview's Security view reads it,
  beside security-testing's ZAP `scan_finished` lines in
  `ContainerAppConsoleLogs_CL`. The App is created by hand, outside
  Terraform (observability's README, first-time setup), and installed on
  every repo.
- **`Delivery_CL`** holds what each repo shipped in the last 90 days, and the
  critical and high vulnerabilities it fixed, as a daily snapshot from
  observability's `schedule-delivery`. It reads commits, release tags and
  alerts as the same GitHub App, and readers take the newest finished run,
  as above. obsview's Delivery view joins it with `Deployments_CL`, so an
  app's change counts as shipped once a successful deploy includes it.
- **obsview reads `OpsEvents_CL`** as checks: the latest row per check, and
  the checks that have gone quiet for two days, which catches a dead
  emitter. The daily estate check reads both. Two days because every
  emitter is daily and **GitHub starts scheduled runs 5–8 hours late**
  (November 2026, every repo), and drops most hourly ones: nothing here
  should need a schedule to fire on time, or more than daily.
  (gcp-observability's `schedule-sentry` asks for every 30 minutes, and each run
  catches up on what the dropped ones missed.) A repo whose identity
  lacks `send_events` skips its row with a notice, and so goes unwatched.
- **obsview** ([observability](https://github.com/jay-withers/observability)),
  which replaced Grafana, reads all five tables. Its Deployments view is
  the queryable form of this history.
- **Spend has three alarms, none of which stops anything:** a `running`
  session row, which the daily estate check reports, azure-landingzone governance's
  Cost Management anomaly alert (a day well outside the pattern), and its
  subscription budget (50/80/100% actual, 100% forecast). The budget is
  10 a month in the billing currency (GBP), set by `monthly_budget`. The
  subscription has no spending limit behind it, so nothing is a hard stop.

## What waits for you, and how you hear about it

**Terraform that deletes or replaces something waits.** So does any change to
the repos listed under [The flow](#the-flow) as only planning. The plan opens a
**`terraform-pending`** issue (one per directory and environment) with the plan
summary and the deletes and replaces. Creating it emails you, later merges only
refresh it, and repo-agent's weekly digest lists it
(`delivery.terraform_pending`). A new `cd-terraform` run applies the whole plan
and closes the issue. No labels, no blocked PRs. **While one is open, the repo's
app releases wait too**, because they may need what it creates.

**A failed catalogue sync** opens a **`sync-failed`** issue in developer-portal, which
the next success closes. Until then Port shows old information, and nothing else is
affected.

**App releases with a major wait**, as do releases while Terraform is waiting or
its last run failed. Everyone's `docs:`, `style:`, `test:`, `ci:` and `chore:`
releases neither deploy nor hold (v1.43.0+, `skip-types`), and go live with the
next release. The image is built and pushed on merge, but a held release opens a
**`deploy-pending`** issue (one per environment and app) giving the tag and the
reason. A `cd-publish` run with that tag deploys, smoke-tests, and closes the
issue. A later merge moves the issue to the newer tag, which carries everything
before it, so everything after a hold waits with it. Deploying a tag that
contains the held one closes it as well. So does deploying an earlier tag, when
every commit from there to the held one is Renovate's (or a skip type) and the
lock files show no major across them (workflows v1.41.2+). The closing comment
names what's left, and it goes live with the next release that deploys.
Re-running a held run also deploys. So don't re-run a merge's gate that failed
because it couldn't read the `deploy-pending` issue (v1.41.2+): the re-run
deploys without ever checking the hold. Run `cd-publish` with the held tag
instead, or wait for the next merge.

**Say yes in chat and Claude starts the held run.** Claude shows what the plan
deletes or which major it is, you approve that one run, and it starts a new
`cd-terraform` or `cd-publish` run and watches it. The Actions tab still works.
Never *Re-run* an old one.

Majors are read from the lock files because pyproject sets only lower bounds,
so most arrive inside lock-file maintenance, which Renovate never calls major.
With `no-majors` the gate reads `uv.lock`, and the direct runtime dependencies in
`package-lock.json`, `packages.lock.json` and `go.mod`. It can't see a major of a
base image, an SDK or a tool. `deploy-on-merge: all` never holds a major.

**Failed deploys open an issue.** GitHub emails a failed run only to whoever
triggered it, and Renovate triggers most deploys. So a failed deploy or apply
on `main` opens a **`deploy-failed`** issue that @-mentions you. A repeat
failure comments on it, the next success closes it, and the digest lists it
while open (`delivery.deploy_failed`). gcp-observability's `schedule-sentry` also
sends failed deploys to Sentry with the job's log, but hours later: the issue
is the prompt alert.

**Drift outside Azure opens an issue.** A nightly drift check on Google
Cloud or AWS has no event table to write to, so drift, or a plan that
fails, opens a **`drift`** issue in that repo (one per directory and
environment, workflows v1.49.0+) that @-mentions you. A repeat only refreshes
it, a switch between drift and a failed plan comments, and only a clean plan
closes it; a `pending` result leaves it open. The daily estate check lists
the open ones. To clear drift, change the code to match, or start a new
`cd-terraform` run to put the resources back.

**A failing build of main opens an issue too.** The Trivy gate only runs when
something builds, and nothing builds main between merges, so a fix published
upstream after the last merge first showed up as every Renovate PR failing
`container-build` for an unrelated reason (security-testing's pyasn1 held five
PRs for 13 days, November 2026). Every app's `ci-container-build` therefore
also runs **daily on main** (05:xx UTC, staggered) and by hand, with
`docker.yml`'s `failure-issue` (workflows v1.25.0+): a failed build or gate
opens a **`build-failed`** issue that @-mentions you, a repeat comments on it,
and the next green build closes it. Run `ci-container-build` by hand after a
fix to close it at once. The digest lists it while open
(`delivery.build_failed`), above `renovate.blocked_prs`, whose cause it
usually is. Outside a pull request the `changes` path filter is skipped and
the build always runs; pull requests behave as before. dev-containers has its
own `schedule-patch-check` instead.

**Stuck Renovate PRs are named.** A Renovate PR that can't merge (a required
check failing, or a conflict) for 5 days appears in the digest as
`renovate.blocked_prs`, by name. Five, not seven, because the scan runs Sunday
18:00 and Monday's batch is 5-6 whole days old then: at seven a blocked batch
was always missed once and named at 12-13 days. Auto-merge never takes those, and every update
inside stays unapplied. The lock-file maintenance PRs sat like that for a month,
freezing CVE fixes.

repo-agent reads these issues through its GitHub App's **Issues: read**
permission; without it the delivery checks stay silent.

**Problems in the running estate arrive once a day.** The **daily estate
check**, a Claude cloud scheduled task (08:00 Europe/London, managed at
claude.ai/code/routines), reads obsview and gcp-observability over MCP: checks
and gone-quiet emitters, crashes and failed runs, errors, deploys, SLOs,
security findings and spend. It also lists the open `drift` issues in the
five repos that deploy off Azure. When something needs you, it comments on the
open factory issue labelled **`estate-check`** (opening one if none is
open), and it closes that issue on an all-clear day. Every repo is public, so
the issue names only the app and the kind of problem; the detail is in the
private run. After reporting, it looks for the likely cause of each problem
(what changed just before, and the code behind it) and suggests a fix
in that run. Its sources are every repo except the parked market-agent and
terraform-root-aks; add a new repo to the task by hand. It only suggests: it changes nothing. It replaced the Azure Monitor and Cloud Monitoring alerts it can
see ([the plan](plans/daily-estate-check.md)). The alerts on what it can't
see still email: the landing zone's security and service-health alerts, the
Log Analytics cap alerts, every budget, and health and finances' crash and
missing-backup alerts, and health's for a stale Azure copy (off for now). If no comment or close appears for days, the check
itself has stopped.

**A hung job fails, and still tells you.** Every job in the shared workflows
has a `timeout-minutes` (workflows v1.40.0+), and callers set one on every
job that runs its own steps (repo-standard.md). The steps whose failure opens an issue
(the deploy, smoke test, rollback and their setup steps, an image build,
Terraform plan and apply) have a step limit inside the job's, so a hang fails the step rather than cancelling the job, and
the `deploy-failed`, `build-failed` or Terraform issue still opens. A
Terraform apply gets 90 minutes; if one is ever killed, the state stays
locked until `manual-terraform-unlock` releases it.

## Security scanning

| What | Where | Blocks |
| --- | --- | --- |
| Terraform: Checkov + tflint | pre-commit, locally and in CI | Yes (`pre-commit / Pre-commit`) |
| Container images: Trivy | shared `docker.yml`, every build, and daily on main | PRs on fixable CRITICAL/HIGH (`container-build`); never a publish. A failing daily build opens a `build-failed` issue |
| Image Python vs `mise.toml` | shared `docker.yml` (v1.35.0+), every non-push build, and daily on main | PRs on a major.minor mismatch (`container-build`). A failing daily build opens a `build-failed` issue |
| Code: CodeQL | `ci-codeql`: each app's code (`python`, `javascript-typescript`, or `go`, autobuilt with mise's Go in workflows v1.38.0+) and every repo's workflows (`actions`) | PRs that add a high or critical security alert, or an error (github-repos `code_scanning`); the rest are alerts in the Security tab |
| Workflows: zizmor | pre-commit in workflows and dev-containers, where the workflow logic lives | Yes (`pre-commit / Pre-commit`) |
| Secrets: gitleaks | pre-commit | Locally, and in CI |
| Secrets: GitHub secret scanning + push protection | every repo (github-repos `repo_defaults`) | Pushes containing a known secret |
| Image provenance + SBOM | shared `docker.yml` attests every pushed image (v1.22.0+) | Deploys: `container-apps-deploy.yml` refuses an unattested tag when `verify-images` is set |
| Azure posture | azure-landingzone `governance`: Defender foundational CSPM, baseline policy | Storage without secure transfer (Deny); the rest audit |

**Provenance.** On a push, `docker.yml` signs build provenance and a Trivy
CycloneDX SBOM over the image digest (`actions/attest-*`) and pushes both to the
registry. Before `make deploy`, `container-apps-deploy.yml` runs `gh attestation
verify --bundle-from-oci --repo <repo> --signer-workflow
jay-withers/workflows/.github/workflows/docker.yml` for each `verify-images`
entry at the release tag, so a tag re-pointed by hand never goes live. A
failure stops the run before anything changes (a `deploy-failed` issue).
Rollbacks aren't checked. Every image-publishing repo passes `verify-images`
(2026-10-31); their publish jobs grant `id-token: write` and `attestations:
write`, and cd-tag's calling job grants `attestations: write` too. Non-provider
secret patterns stay off: GitHub ignores them on user-owned repos.

**Runner egress.** The credentialled jobs of `terraform-deploy.yml` and
`container-apps-deploy.yml` start with harden-runner in **audit** mode (v1.22.0+):
an inventory of outbound connections, nothing blocked yet.

**Privilege alerts.** governance emails on every role assignment and role
definition write or delete, policy assignment delete, policy exemption write,
federated credential write, Key Vault delete and management lock delete,
whoever the caller. CD's own
grants (a new repo in github-repos, an app's vault grant) email too.

Trivy and CodeQL findings land in each repo's Security tab (code scanning),
which repo-agent's digest reads. obsview's Security view gathers them, with
Dependabot alerts, checkov skips and the ZAP results, across every repo
(`Vulnerabilities_CL`, above). It leads with what can be acted on: a Trivy
CVE with no fixed version is shown as "waiting upstream", since a rebuild
can't clear it and the `container-build` gate already blocks every fixable
CRITICAL/HIGH. Accepted image risks go in `.trivyignore`.
**Private vulnerability reporting** is on for every repo (github-repos): a
"Report a vulnerability" button that turns a report into a private draft
advisory, so a hole in a public repo needn't be disclosed in a public issue.

## Required checks

Set per repo in github-repos' `terraform.tfvars` (`required_status_checks`):

| Check | Meaning |
| --- | --- |
| `pre-commit / Pre-commit` | All hooks |
| `test / Test` | Test suite (app repos, and cloudflare's failover Worker) |
| `terraform / Terraform` | Credential-free init + validate. Fails on a cancelled job or a failed change detection (workflows v1.41.0+) |
| `go / Test`, `node / Test`, `dotnet / Test` | workflows only: `_self_ci.yml`'s self-tests of `go.yml`, `node.yml` and `dotnet.yml` (its `terraform / Terraform` self-tests `terraform.yml`), so a Renovate bump that breaks a reusable workflow can't auto-merge |
| `terraform-plan` | Dev plan; fails only on error |
| `container-build` | Image builds and has no fixable CRITICAL/HIGH vulnerability (app repos) |

**A required check must report on every PR.** One that never reports leaves
PRs pending for ever. So nothing required is path-filtered on its trigger.
Filters live in a `changes` job (dorny/paths-filter), and an always-reporting
gate job (`terraform-plan`, `container-build`) passes when the work was skipped
and fails when it failed. Add the gate to the repo first, then require it in
github-repos.

## Renovate

Shared preset: [jay-withers/renovate](https://github.com/jay-withers/renovate).
It auto-merges everything, majors included (Node's apart, and Terraform
providers and modules while the HashiCorp freeze below lasts), once required
checks pass, in a batch on Mondays, and only for releases at least 3 days old. What a merged
update then does:

| Update | After auto-merge |
| --- | --- |
| Python deps (`uv.lock`), base-image digest | build + deploy; build + `deploy-pending` if a package rose a major (a minor, below 1.0) |
| Terraform providers (`versions.tf` + `.terraform.lock.hcl`) | plan, and apply any changes; a `terraform-pending` issue instead if it deletes or replaces anything |
| **HashiCorp freeze** (since 2026-12-08): every `hashicorp/*` provider, mise's `terraform`, `hashicorp/setup-terraform`, Terraform lock-file maintenance | never raised, and other Terraform providers and modules open PRs that don't auto-merge: HashiCorp's GitHub organization was breached on 5 December 2026, exposing release-signing keys and a Terraform Registry token. Check each provider or module PR against its own GitHub tag before merging. Lift it in renovate's terraform preset once HashiCorp confirms credential rotation, and take a HashiCorp release published after 5 December only once its tag, changelog and announcement match |
| GitHub Actions, pre-commit hooks, shared workflow pins | tag only |
| mise tools (`mise.toml` + `mise.lock`) | tag only; CI already ran on the new versions |
| Python base-image **minor** (3.14 → 3.15), or Python's in `mise.toml` | never auto-merged; review it, and move both together so CI tests the interpreter that ships |
| .NET SDK and NuGet (`mise.toml`'s `dotnet` + its `mise.lock` entry, `packages.lock.json`) | SDK patches and feature bands in the mise tools PR, NuGet non-majors in one "nuget packages" PR. The SDK major, ASP.NET Core, EF Core and `mcr.microsoft.com/dotnet` majors are never raised (renovate's dotnet preset) |
| Node **major** (`mise.toml`'s `node`, the Dockerfile's `node` image, `@types/node`) | never raised (renovate's npm preset); move all three by hand in one PR once the new major is LTS. Minors move the image with `mise.toml` in the mise tools PR |

## Identities and permissions

github-repos' `state_consumers` creates one user-assigned identity per repo
(`uai-<repo>-deploy-dev` in `rg-tfstate-shared`), federated to the repo's `dev`
GitHub environment. It sets `AZURE_CLIENT_ID`, `AZURE_TENANT_ID` and
`AZURE_SUBSCRIPTION_ID` on that environment.

- **State containers:** github-repos creates each consumer's container in
  `sttfsharedjw2` too (`azurerm_storage_container.consumer`, `prevent_destroy`,
  github-repos#93), so a new consumer is one tfvars entry.
  `scripts/bootstrap-state.ps1` only makes the account and github-repos' own
  container.
- **cloudflare** has a state-only identity: no resource group and no Reader,
  only its state container and (`send_events`) the events rule for its drift
  check. The provider authenticates with `CLOUDFLARE_API_TOKEN`, an environment
  secret with a different token in each environment. The one that edits the zone's
  DNS and Worker routes and the account's R2 and Workers belongs only on `apply`,
  which only `main` can use (`apply_environment` in `state_consumers`). `dev`, for PR
  plans and the drift check, should hold a read-only one, since a pushed branch can
  reach it. Both environments share the identity, so a pushed branch can still write
  the state. `terraform-deploy.yml` (v1.21.0+) maps it like
  `TF_GITHUB_TOKEN`, and every caller passes `secrets: inherit`.
- **developer-portal** has a state-only identity too. `PORT_CLIENT_ID` and
  `PORT_CLIENT_SECRET` can change everything in Port, so they are only on `apply`
  (`terraform-deploy.yml` v1.53.0+ maps them), and `dev` has none.

- **OIDC subject:** repos use GitHub's immutable form,
  `repo:jay-withers@<owner id>/<repo>@<repo id>:environment:dev`. The readable
  `repo:jay-withers/<repo>` never matches (AADSTS700213).
- **Jobs must run in the `dev` environment** to see the variables and get that
  subject. A calling job outside it reads them as empty, which is why callers
  pass no credentials and can't gate on them. The shared workflows set
  `environment:` themselves (a job that calls a reusable workflow can't).
- **Resource groups:** with `create_resource_groups = true` on its
  `state_consumers` entry, github-repos creates the repo's
  `deploy_resource_groups` itself (`prevent_destroy`, in `northeurope`, the
  environment's region) and the repo reads them by data source. Without it,
  the repo creates its own group with a local first apply and github-repos
  looks it up. Every app repo has moved; only azure-container-apps
  (`rg-platform-dev`) stays on the lookup, deliberately: RBAC Administrator
  there would reach the shared workspace and events rule.
- **Grants:** Contributor on the repo's own resource group(s); Reader on the
  subscription (plans resolve shared resources); Storage Blob Data Contributor
  on its state container; **Container Apps Environment Joiner** (custom role:
  read + join) on `cae-platform-dev`. Writing any container app or job checks
  `managedEnvironments/join/action` on the environment
  (`LinkedAuthorizationFailed` without it). With `send_events`,
  **Monitoring Metrics Publisher** on the platform's events rule.
- **Role assignments inside the repo's own group** (Key Vault, storage
  containers): only with `create_resource_groups`, which also grants **Role
  Based Access Control Administrator** on each group, conditioned to exclude
  Owner, User Access Administrator and RBAC Administrator (Microsoft's "Allow
  most roles, but don't allow others to assign roles" example). Those apply in
  CD (first proved by health#106 on 2026-10-29). The pipeline can't grant
  or remove any of the three, and can't create a custom role to get round it.
- **Not granted: role assignments anywhere else.** A grant outside the repo's
  own group (observability's Log Analytics Reader on the platform workspace,
  security-testing's subscription Reader), or any grant in a repo still on
  `create_resource_groups = false`, fails in CD, so run `make apply` locally
  for it.
- **Delete locks: pipelines create, people remove.** Every consumer has
  **Resource Lock Creator** (custom role: `locks/read` + `locks/write`, no
  `delete`) on each of its `deploy_resource_groups`. Each store of record
  (the resources already carrying `prevent_destroy`: career's,
  market-agent's and health's standby's storage accounts) has a `CanNotDelete`
  `azurerm_management_lock` beside it, as bootstrap's state accounts do.
  Rule: a new `prevent_destroy` store gets a lock too. career's,
  security-testing's and health's standby's Key Vaults are locked as well, since a re-run of
  an old cd-terraform deleted career's on 2026-12-16. **Never use *Re-run* on
  cd-terraform:** it applies the old commit, undoing every change since. Start
  a new run instead. workflows v1.46.0+ refuses it, but not for a run
  made before its repo took that version. Whole
  resource groups are deliberately **not** locked: a group lock covers every
  resource inside, so every destroy or replace in CD would fail. To remove a
  lock, run github-repos' **manual-remove-lock** by hand (it runs in `apply`
  as the apply identity, whose User Access Administrator includes
  `locks/delete`; only for groups in `deploy_resource_groups`; dry run by
  default), then drop the resource. Otherwise the next plan recreates it.
  While a lock stands, deleting anything inside the resource through ARM fails
  too (blob containers, databases, role assignments scoped to it).
- **Stuck state lock:** every repo with `cd-terraform` has
  **manual-terraform-unlock** (workflows' `terraform-unlock.yml`, v1.23.0+).
  Run it by hand with the lock ID from "Error acquiring the state lock". It
  uses cd-terraform's own environment and identity, needs no extra grant, and
  refuses while another Terraform run is in progress. azure-landingzone and
  gcp-landingzone take the component as an input, and their `bootstrap`
  components are unlocked locally.
- **The operator's identifiers are environment secrets, not code or variables.**
  Actions prints variables in its public logs, and masks secrets.
  github-repos' `var.operator` (Entra object ID, UPN, alert email) sets
  `TF_VAR_KEY_VAULT_ADMINISTRATOR_OBJECT_IDS`, `TF_VAR_ADMINISTRATOR_OBJECT_ID`
  and `TF_VAR_ALERT_EMAIL_ADDRESS` on the `dev` environment of every consumer with `deploy_resource_groups`,
  and wherever `pipeline_environments` sets `operator_secrets`
  (azure-landingzone's `apply` and terraform-root-aks among them).
  `terraform-deploy.yml` (v1.51.0+) reads those, `TF_VAR_OPERATOR` and
  `TF_VAR_MICROSOFT_GUEST_OBJECT_IDS`, by name, so a new one needs a change there
  and its caller must pass `secrets: inherit`. Any other `TF_VAR_*` variable
  still reaches Terraform, in plain sight. Masking covers logs, not
  plan comments or `terraform-pending` issues, so the Terraform variables are also
  `sensitive` unless they are `for_each` keys. The consumers declare these variables required, so a missing
  one fails the plan rather than dropping a grant. github-repos itself reads
  `TF_VAR_OPERATOR` from its `apply` environment, set by hand. A
  local plan needs the same values exported, and GitHub won't show them again.
  azure-landingzone's `bootstrap` still keeps the object ID in its tfvars.
- **People sign in inside each app, never through EasyAuth or IAP.** The apps on
  Google Cloud have Google sign-in and the ones on Azure Microsoft
  sign-in, beside the passcode, by the user's decision of 2026-12-28:
  [plans/google-sign-in.md](plans/google-sign-in.md). It stays hidden until set
  up: Google's needs a secret and a restart, and Microsoft's a client ID in the
  app's tfvars, applied by cd-terraform, then a cd-publish. health's Azure standby
  has Microsoft's, as Google may be what is down; its client ID is in
  `terraform/standby/terraform.tfvars` there. EasyAuth was tried on
  health and reverted on 2026-10-31 (health#118, azure-landingzone#68).
- **Called workflows never exceed their caller's permissions.** `cd-tag`'s
  `publish` job grants `id-token: write` and `issues: write` so `cd-publish`'s
  deploy can use them.

**github-repos applies through `cd-terraform` too, from one environment with
one PAT.** It holds rights over every repo and every pipeline's permissions,
so:

- **Merge plans, applies and the nightly drift check** run in its `apply`
  environment, which only `main` can deploy to, as `uai-github-repos-apply-dev`
  (Contributor + User Access Administrator on the subscription, Storage Blob
  Data Contributor on its state container), with an admin `TF_GITHUB_TOKEN`.
  It has no `dev` environment and isn't a `state_consumers` entry.
- **No credentialled plan on PRs** (github-repos#97). A read-only PAT can't
  see each repo's merge settings, so its plans proposed phantom changes on
  every repo, and the only credentials that read everything are the apply
  ones, which branch code never gets. PRs run validate; read the real plan in
  the `terraform-pending` issue before Run workflow.
- **azure-landingzone's `governance` creates and grants that identity**
  (`main.github-repos.tf`), never github-repos itself, so no apply can
  widen or remove its own rights. Changing it is a manual apply there.
- The shared `terraform-deploy.yml` (v1.18.0+) takes `github-environment`
  (run in a GitHub environment other than `environment`) and
  `environment-files: false` (use the root's own backend block and
  `terraform.tfvars`) for this, and maps an environment's `TF_GITHUB_TOKEN`
  secret to `GITHUB_TOKEN` (v1.18.1+). The calling job must pass
  `secrets: inherit`: without it the called job sees no secrets at all, its
  own environment's included, and the provider runs unauthenticated
  (`403 API rate limit of 60`). Keep that token an environment secret: a
  repository secret reaches every branch.
- **Break-glass:** `make apply` locally still works, for an apply that broke
  the `apply` environment or its identity, or a required check nothing
  reports.

**azure-landingzone applies the same way, as its own identity.**
`uai-azure-landingzone-apply-dev` (Contributor + User Access Administrator
on the subscription, Storage Blob Data Contributor on the platform `tfstate`
container) is federated only to its main-only `apply` environment.

- **Its `bootstrap` component creates and grants it** (`main.pipeline.tf`).
  bootstrap's state is local and it never runs in CI, so no pipeline apply
  can remove or re-scope the identity it runs as.
- **No PR plan,** same as github-repos. PRs run validate, and the real plan
  is in each component's `terraform-pending` issue.
- **A fresh subscription is bootstrapped by hand:** `make apply` for every
  component in order, because the identity doesn't exist until bootstrap has
  run. After that, cd-terraform takes over.

**aws-landingzone is applied by hand only.** It creates GitHub's OIDC provider
and one deploy role per repo, so far `repo-agent-deploy`, trusting only
repo-agent's `environment:dev` subject.

- The role can create other roles only with the `repoagent-boundary` policy on
  them, can't edit itself, and can't delete the state table.
- A new AWS service or runtime action in repo-agent needs aws-landingzone
  changed and applied first.
- Terraform state is in the S3 bucket `jaywithers-tfstate`, one prefix per
  repo, with S3's own lock file. Google's state bucket has the same name.

**gcp-landingzone applies the same way as azure-landingzone, on Google Cloud.** Its `bootstrap`
creates `gcp-landingzone-apply@jaywithers-platform.iam.gserviceaccount.com`
and binds it, through the `github` Workload Identity pool, to the main-only
`apply` environment's subject alone.

- **Sign-in:** `terraform-deploy.yml` and `terraform-unlock.yml` with
  `cloud: gcp` (v1.32.0+) exchange the job's GitHub OIDC token for Google
  credentials. The environment holds `GCP_WORKLOAD_IDENTITY_PROVIDER` and
  `GCP_SERVICE_ACCOUNT`, set by github-repos' `pipeline_environments` (a `gcp`
  block) as literals from bootstrap's outputs: github-repos has no Google
  access. The pool admits jay-withers tokens only; each identity's binding
  names one full subject.
- **Its roles stop at the `apps` folder,** the platform project and its own
  `gcp-landingzone/` state prefix. It holds nothing on the organization, so
  org policy, folders, projects, billing and every app's state grant stay
  with bootstrap, applied by a person.
- **State:** one bucket, `jaywithers-tfstate`, one prefix per repo.
  bootstrap's own is `bootstrap/`, which no pipeline can reach.
- **Apps deploy as a service account bootstrap creates** (`apps`:
  `health-deploy@jaywithers-health-dev`, `finances-deploy@jaywithers-finances-dev`), bound to the app repo's
  `environment:dev` subject. It holds the app's state prefix and roles that
  stop at its own project, apart from writing events (below). A service account, not the bare GitHub principal,
  because a Cloud Run domain mapping's creator must be a Search Console
  owner. github-repos' `pipeline_environments` gives the app's `dev`
  environment the matching `GCP_*` variables.
- **Delete protection is a deny policy, not a lock:** GCP has no
  `CanNotDelete` lock, so each app project carries `no-bucket-delete`, an IAM
  deny policy on `buckets.delete` for everyone, owners included, plus
  `prevent_destroy` in the app's Terraform ("pipelines create, people
  remove", as on Azure).
- **`foundation`** (cd-terraform, `cloud: gcp`) holds the Artifact Registry
  remote repository `ghcr` in `jaywithers-platform`, proxying public ghcr.io,
  and grants read on it to each app project's Cloud Run service agent, which
  pulls, and `<app>-deploy` account, since Cloud Run checks the deployer can
  read the image. Cloud Run can't pull from ghcr.io directly.
- **health calls Gemini as itself:** bootstrap grants its runtime account a role
  that does nothing else, in health's own project.
- **Domain mappings are made by hand,** once, by an owner of the domain in
  Search Console. The deploy account isn't one (Search Console wouldn't take
  it), and Terraform replaces an adopted mapping, so apps don't manage it.
- **Cloud Run deploys:** `container-apps-deploy.yml` with `cloud: gcp`
  (workflows v1.44.0+) signs in the same way and runs the same gate, smoke
  test, rollback and issues. `make smoke` fetches `scripts/smoke-cloud-run.sh`,
  which checks the service's image and health and ready paths through gcloud
  (both paths are set by the caller, since Cloud Run's front end can answer
  paths ending in `z` itself), and starts one `selfcheck` execution of each
  job. Callers gitignore and dockerignore `gha-creds-*.json`, which the
  sign-in writes into the workspace. A GCP deploy writes no `Deployments_CL`
  row. From the next workflows release it writes the same fields to the
  `deployments` log of the project in `GCP_EVENTS_PROJECT` (set by
  github-repos' `gcp.events_project`), which a caller sees once its pin moves.
  A failed write only warns.
- **Central logs:** bootstrap keeps a 30-day `estate` log bucket in
  `jaywithers-observability-dev`, fed by sinks on the `apps` folder and the
  platform project. Each app's deploy account may write log entries there
  (`logging.logWriter`), and the project's metrics scope covers the others.
  gcp-observability reads it; its deploy account has no
  `logging.configWriter`, so it can't delete or filter the bucket.
- **gcp-observability's feeds:** its `schedule-costs`,
  `schedule-vulnerabilities` and `schedule-delivery` workflows write the
  `costs`, `vulnerabilities`, `delivery` and `ops-events` logs as its deploy
  account, which also reads the billing export. The last two feeds need a
  read-only GitHub App (`SECURITY_FEED_APP_ID` and `SECURITY_FEED_APP_KEY` on
  its `dev` environment) and skip without it.
- **GitHub to Sentry:** gcp-observability's `schedule-sentry` sends failed runs
  on every public repo's default branch, except the parked ones, to Sentry with
  the failed job's log. It records each successful deploy of the apps that
  report there as a release. It needs no cloud sign-in: only
  `SENTRY_GITHUB_DSN` and `SENTRY_RELEASE_TOKEN` (an `org:ci` token) on its
  `dev` environment, and each half skips without its own. It finds deploys by
  the shared workflows' job names, so renaming a deploy stage stops releases
  without an error.
- **No drift event.** The events table is Azure's, so a GCP drift check
  opens a `drift` issue instead (v1.49.0+), as repo-agent's on AWS does.

**Spokes use the identity the landing zone vends.** landingzones creates
each spoke's resource group, identity, hub grants and state container, and
federates the identity to the spoke repo's `pull_request`, `main` and
`environment:dev` subjects. github-repos' `pipeline_environments` creates
that repo's `dev` environment from the identity's name. terraform-root-aks
still issues readable OIDC subjects, not the immutable form.

## Traps found the hard way

- **"Whoever applies" RBAC.** Role assignments keyed on
  `data.azurerm_client_config.current.object_id` move to the pipeline identity
  on every CD apply (and fail). Grant them to explicit object IDs in
  `environments/dev.tfvars` (`key_vault_administrator_object_ids`).
- **Terraform-managed Key Vault secrets** need data-plane access just to plan.
  A repo that manages them must grant its pipeline identity Key Vault
  Secrets Officer on the vault.
- **Managed-certificate custom domains:** after `make bind-domain` the domain
  is `SniEnabled`. Without
  `ignore_changes = [certificate_binding_type, container_app_environment_certificate_id]`
  every plan proposes replacing it, which unbinds the certificate. The DNS
  half (CNAME and `asuid` TXT) is one line in cloudflare's `app_domains`,
  applied before the certificate; it must stay DNS only, never proxied.
  Never edit those records in the dashboard: the next apply reverts them,
  and the nightly drift check reports them.
- **Set `workload_profile_name = "Consumption"` on every container app and
  job.** The shared environment is Consumption-only and the API reports that
  back. Left unset, every plan shows `"Consumption" -> null`, so every merge
  opens a `terraform-pending` issue for nothing.
- **A cached OS-upgrade layer goes stale.** CI caches image layers by
  instruction, so an `apt-get upgrade`/`apk upgrade` step is reused until its
  line or the base digest changes, and a fix published since never reaches
  the image. Trivy then fails a PR on a "fixable" CVE the step exists to fix
  (market-agent's curl and libssl3, October 2026, which also held up
  Renovate's digest PR). `docker.yml` (workflows v1.15.0+) passes
  `OS_PATCH_DATE`, today's UTC date, to every build: declare `ARG
  OS_PATCH_DATE` directly before the upgrade step and that layer re-runs once
  a day while everything above it stays cached. Declared in
  security-testing's image and market-agent's dashboard. repo-agent has no
  image: its Go modules move with the go preset's PRs. The Python app
  images (health, finances, career, market-agent's API) carry no
  upgrade step of their own: they build on dev-containers' `python-app` and
  `python-app-builder`, which upgrade on their own rebuild (`ARG REBUILD`),
  so they pick up OS fixes through Renovate's digest bumps of those images.
  observability's .NET image is the same with dev-containers' `dotnet-app`
  and `dotnet-app-builder` (Ubuntu, `apt-get upgrade` behind `REBUILD`), and
  dev-containers' `schedule-patch-check` scans `dotnet-app:latest` as well as
  `python-app:latest`, so a fixable Ubuntu finding dispatches an early
  rebuild. Renovate moves the `dotnet-app` pair together, at any time of the
  week, like the Python pair.
- **New Python minors break image builds** before tests notice. Compiled deps
  (httptools, pydantic-core, psycopg-binary) have no wheels yet, and the slim
  image has no compiler.
- **An app's tested Python is `mise.toml`'s, and must be its image's.**
  `ci-python` runs on the interpreter mise installs (`python-version` only
  applies without mise), and the image's is its base's (dev-containers
  `python-app`). `docker.yml` (workflows
  v1.35.0+) compares the two when an image sets `"python"`, on every PR that
  builds the image (`mise.toml` is in each app's image path filter) and in the
  daily build of main, and fails on a major.minor mismatch, which on main opens
  `build-failed`. Renovate never raises mise's Python minor on its own
  (jay-withers/renovate's mise preset): the `python-app` PR that moves the
  interpreter fails the check, and bumping `mise.toml` in that PR lands both.
- **A TypeScript app's Node is `mise.toml`'s, and its image's major must
  match.** security-testing's `ci-node` runs `node.yml` on mise's Node, and
  its image copies `node` out of dev-containers' `node-app`, which carries
  the same release. `docker.yml` (workflows v1.36.0+) compares the majors
  when an image sets `"node"`. Renovate raises the `node-app` pair in one PR
  at any time (the docker preset), as it does `python-app`'s, because its
  releases are security rebuilds; in dev-containers it moves `node-app`'s
  Node minors and patches, and never the major (the npm preset): that moves
  by hand, with `mise.toml`'s `node` and `@types/node`, once the new major
  is LTS.
- **A .NET app's SDK is `mise.toml`'s, and its image's runtime must match
  it.** observability's `ci-dotnet` builds and tests with mise's SDK, and a
  framework-dependent app won't start on a runtime of another major.
  `docker.yml` (workflows v1.39.0+) runs `dotnet --list-runtimes` in the
  image when it sets `"dotnet"` and fails unless every runtime has the SDK
  pin's major.minor. Renovate never raises the SDK's major, nor ASP.NET Core,
  EF Core or Microsoft's .NET image majors (the dotnet preset). A new runtime
  moves the `TargetFramework`, `mise.toml` and the dev-containers base
  together, by hand.
- **terraform-docs must not read the lock file** (`lockfile: false`). Reading
  it, every lock refresh rewrote the README, Renovate's lock-file maintenance
  PRs (which can't run hooks) failed pre-commit for a month, and the
  transitive Python dependencies they carried, CVE fixes included, never
  merged.
- **Name slugs** (each repo's `terraform/locals.naming.tf`, the archived
  Azure/naming module's formula written out): a user-assigned identity is
  `uai-…`, not `id-…`.
- **Moving a resource group to github-repos goes import first.** Add
  `create_resource_groups = true` and an `import` block for the group in
  github-repos and apply it, then drop it from the repo with
  `removed { from = azurerm_resource_group.this  lifecycle { destroy = false } }`
  and a data source of the same name. Name, region and tags must match, or
  the import shows a diff. The other order leaves the group unmanaged for a
  while; a plain delete of the resource block would destroy it. Delete the
  `import` block in a later change.

## Adding an app repo to this flow

1. github-repos: add the repo to `var.repos` and `state_consumers` with
   `deploy_resource_groups`, `create_resource_groups = true`,
   `join_container_app_environments` and `send_events = true`, merge, then
   have github-repos' `cd-terraform` run by hand. That creates the resource group, the
   state container, the identity and every grant on the group.
2. In the repo: `ci-terraform` (plan via `terraform-deploy.yml` +
   `terraform-plan` gate), `cd-terraform` (`apply-on-merge: true`), `ci-container-build` (`changes` job
   + `container-build` gate), `cd-tag` → `cd-publish` with a `deploy` job
   (`container-apps-deploy.yml`, with `deploy-on-merge: no-majors`,
   `wait-for-terraform: cd-terraform.yml` and `actions: read`), and a `make deploy` target that takes
   `IMAGE_TAG` and `ENV`. Copy from health.
3. Grant admin RBAC to explicit object IDs, never to "whoever applies", and
   set `workload_profile_name = "Consumption"` on each app and job.
   Create every app and job on `ghcr.io/jay-withers/dev-containers/placeholder:latest`
   with the image under `ignore_changes`, never on a release tag: no release
   exists before the first apply, and a guessed tag passes plan and apply and
   fails only on the pull. The placeholder answers 200 on every path on
   `$PORT` (set it to the ingress target port) and exits 0 inside a job.
   Set `args`, never `command`: a `command` replaces the placeholder's
   entrypoint, so it can't start (market-agent still sets one).
   Read the resource group with `data "azurerm_resource_group"`, never create
   it: github-repos owns it.
4. Apply through `cd-terraform`; no local first apply is needed unless the
   repo grants roles outside its own group (then `make apply` locally for
   those). Then require `terraform-plan` and `container-build` in github-repos.
