<!-- markdownlint-configure-file { "MD033": { "allowed_elements": ["details", "summary"] } } -->

# Architecture: the jay-withers estate

A talk-through deck for the whole estate: what runs where, how a change gets
there, and what keeps it safe. Each slide has a diagram, a few points, and
speaker notes. The other docs hold the detail: [delivery.md](delivery.md),
[repo-standard.md](repo-standard.md), [greenfield.md](greenfield.md) and
[autonomy.md](autonomy.md).

**Presenting it.** On GitHub, or in VS Code's Markdown preview with the
recommended `bierner.markdown-mermaid` extension, each `---` rule starts a
new slide. Scroll one slide at a time and open the speaker notes as you go.
It takes about 20 minutes. For a short version, use slides 1, 4 and 5.

**Keeping it current.** The estate map on slide 1 must name every repo in
`CATALOG.md`, and nothing else. `scripts/architecture-check.py` enforces
that at every session sync, in `make docs-check`, and in `verify.sh` for a
factory worktree. Everything else is kept current through the docs step of
/change: this file owns *how the pieces connect*, so a change that adds or
removes a repo, a shared resource, a dependency, a trust path or a delivery
stage updates the slide that draws it.

Slides: [1 Estate map](#1-the-estate-at-a-glance) ·
[2 Landing zone](#2-the-azure-landing-zone) ·
[3 Shared platform](#3-the-shared-container-apps-platform) ·
[4 An app](#4-anatomy-of-an-app) ·
[5 A change](#5-how-a-change-reaches-dev) ·
[6 Identities](#6-identities-and-trust) ·
[7 Shared tooling](#7-shared-tooling-one-change-everywhere) ·
[8 Watching it](#8-how-you-hear-about-things) ·
[9 Backups](#9-backups) ·
[10 Google Cloud](#10-google-cloud) ·
[11 Guardrails](#11-what-stays-human)

---

## 1. The estate at a glance

```mermaid
flowchart LR
  %% estate-map: every repo in CATALOG.md, plus factory, each declared on its own line.
  %% Checked by scripts/architecture-check.py.
  subgraph found["Foundations"]
    azure-landingzone["azure-landingzone"]
    gcp-landingzone["gcp-landingzone"]
    aws-landingzone["aws-landingzone"]
    github-repos["github-repos"]
    cloudflare["cloudflare"]
  end
  subgraph plat["Shared platform"]
    azure-container-apps["azure-container-apps"]
    terraform-root-aks["terraform-root-aks (parked)"]
  end
  subgraph apps["Workloads"]
    health["health"]
    finances["finances"]
    career["career"]
    repo-agent["repo-agent"]
    security-testing["security-testing"]
    observability["observability"]
    gcp-observability["gcp-observability"]
    market-agent["market-agent (paused)"]
  end
  subgraph tool["Shared tooling"]
    workflows["workflows"]
    renovate["renovate"]
    dev-containers["dev-containers"]
    appkit["appkit"]
    toolchain["toolchain"]
    factory["factory"]
    developer-portal["developer-portal"]
  end
  subgraph tmpl["Templates"]
    template-repo-base["template-repo-base"]
    template-repo-terraform-root["template-repo-terraform-root"]
  end
  subgraph alone["Standalone"]
    git-demo["git-demo"]
  end

  azure-landingzone --> azure-container-apps
  azure-landingzone --> terraform-root-aks
  azure-container-apps --> apps
  gcp-landingzone --> health
  gcp-landingzone --> finances
  gcp-landingzone --> gcp-observability
  aws-landingzone --> repo-agent
  github-repos -. "settings, identities, state" .-> apps
  cloudflare -. "DNS, health's failover" .-> apps
  tool -. "consumed by" .-> apps
  tmpl -. "new repos start here" .-> tool

  classDef parked stroke-dasharray: 5 5
  class terraform-root-aks,market-agent parked
```

- health, finances and gcp-observability run on Google Cloud (slide 10), and
  health has a standby on Azure for when Google fails;
  repo-agent runs on AWS Lambda, on aws-landingzone's foundations; the
  other apps run on Azure.
- **Foundations** are applied first and change rarely. **Workloads** are the
  apps, each with its own Terraform, image and CD. **Shared tooling** is
  consumed by nearly every repo, so a change there reaches everywhere.
- Everything is one person's estate, on one personal Azure subscription with a
  £10/month budget alert. Most of it scales to zero.
- Dashed boxes are parked: terraform-root-aks (AKS) and market-agent are kept,
  but nothing is being done with them.

<details><summary>Speaker notes</summary>

Start here, and come back to this slide whenever someone gets lost. Every
box is a GitHub repo. The arrows mean "has to exist first" (solid) or
"configures or feeds" (dashed).

The canonical list, with its *why*, is the comments in
`repos/github-repos/terraform/terraform.tfvars`. Terraform there creates
every repo and sets the descriptions you see in `CATALOG.md`, so once it's
applied, that file is the truth.

factory, this repo, holds no application code. It's where the work is done:
a clone of every repo, and a worktree per change.

</details>

---

## 2. The Azure landing zone

```mermaid
flowchart TB
  bootstrap["bootstrap<br/>state accounts, apply identity<br/>(local state, always by hand)"]
  management["management<br/>Log Analytics, action group"]
  governance["governance<br/>policy, budget, Defender CSPM,<br/>privilege alerts, github-repos identity"]
  connectivity["connectivity<br/>hub VNet, private DNS,<br/>firewall (off)"]
  landingzones["landingzones<br/>spoke resource groups + identities"]
  bootstrap --> management --> governance --> connectivity --> landingzones
  landingzones --> aks["terraform-root-aks spoke"]
  governance -. "allowed: westeurope, northeurope" .-> sub(("subscription"))
```

- One repo, `azure-landingzone`, with one Terraform state per component,
  applied in this order. `bootstrap` is always applied by hand. The other four
  plan on merge and apply when `cd-terraform` is run by hand, as one chained job.
- Policy confines everything to two regions. The budget, the anomaly alert and
  the privilege-change alerts all email.
- The landing zone *vends* to spokes: a resource group, an identity and hub
  grants. Only AKS uses that path. Apps take the lighter github-repos path on
  slide 6.

<details><summary>Speaker notes</summary>

The order matters. Nothing can `init` before bootstrap creates the state
accounts. governance reads management's workspace. Guardrails go in before
the infrastructure they guard.

bootstrap creates the identity the pipeline applies as, so no pipeline apply
can widen or remove its own rights. That pattern repeats on slide 6.

Rebuilding in a new tenant follows the same order:
[greenfield.md](greenfield.md).

</details>

---

## 3. The shared Container Apps platform

```mermaid
flowchart LR
  subgraph rgp["rg-platform-dev (azure-container-apps)"]
    cae["cae-platform-dev<br/>Container Apps environment<br/>(consumption only, free at idle)"]
    law["Log Analytics workspace<br/>+ Application Insights"]
    dcr["dcr-platform-events-dev<br/>Deployments_CL, OpsEvents_CL,<br/>Costs_CL, Vulnerabilities_CL,<br/>Delivery_CL"]
    alerts["Azure Monitor alerts<br/>log quota, budget"]
    cae --> law
    dcr --> law
    law --> alerts
  end
  subgraph rga["rg-#lt;app#gt;-dev (one per app)"]
    app["container app / jobs"]
    kv["Key Vault"]
    uai["managed identity"]
    st["storage account<br/>(store of record: locked)"]
    app --> uai
    uai --> kv
    uai --> st
  end
  app -- "joins by name" --> cae
  alerts --> mail(["email to you"])
```

- **One environment for every Azure app.** It holds only what is really shared: the
  environment, the workspace, Application Insights, the alerts and the event
  tables. No Key Vault, identity, registry or database.
- **Each app owns the rest** in its own resource group, and finds the
  environment by name with a data source. No repo reads another's state.
- Nothing here bills while idle: no workload profile and no database server,
  and ingestion stays inside the free grant.

<details><summary>Speaker notes</summary>

This split is the main design choice. An app is "a tenant": its blast radius
is its own resource group. Deleting an app never touches the platform, and
the platform can't reach into an app's data.

The trade-off is a shared Log Analytics daily cap. If one app floods it,
ingestion stops for everyone, so the quota is still alerted on: the daily
estate check reads logs, so it can't report the cap that stops them.

Stores of record (health, finances, career, market-agent storage) carry
`prevent_destroy` and a `CanNotDelete` lock. Pipelines can create locks but
not delete them.

</details>

---

## 4. Anatomy of an app

```mermaid
flowchart LR
  user(["browser"]) -- "career.jaywithers.uk" --> dns["Cloudflare DNS<br/>CNAME + asuid TXT<br/>(DNS only, not proxied)"]
  claude(["claude.ai connector"]) -- "/mcp, bearer token" --> dns
  dns --> ca["container app<br/>managed certificate<br/>scale to zero"]
  subgraph image["image: dev-containers python-app base"]
    gate["appkit: security headers,<br/>passcode gate, secrets"]
    mcp["appkit.mcp: bearer gate,<br/>read-only tools"]
    api["FastAPI app<br/>/healthz /readyz"]
    gate --> api
    mcp --> api
  end
  ca --> image
  api -- "managed identity" --> blob[("blob storage<br/>documents")]
  api -- "managed identity" --> kv["Key Vault<br/>secrets"]
  jobs["scheduled jobs<br/>sync, insights, backup"] --> blob
  jobs -- "nightly, age-encrypted" --> r2[("Cloudflare R2<br/>jw-app-backups")]
  ca -. "logs" .-> law["shared Log Analytics"]
  ca -. "errors only" .-> sentry["Sentry (EU)"]
```

- career is the example. health and finances have the same shape on Cloud Run
  (slide 10).
  observability (obsview) is a stateless app over the workspace, and the one
  web app that isn't Python: ASP.NET Core on dev-containers' `dotnet-app`,
  with its passcode gate and headers ported from appkit rather than
  imported. repo-agent and security-testing are jobs only, with no ingress,
  and aren't Python either: repo-agent is a Go binary on AWS Lambda,
  security-testing TypeScript on the ZAP image (with `node` copied out of
  dev-containers' `node-app`), so neither uses appkit or python-app.
- **appkit** is the shared library: security headers, the passcode gate, Google sign-in,
  secret resolution, `selfcheck`, the backup job, `appkit.mcp` and
  `appkit.sentry`. A fix there reaches every app on its next bump.
- **Claude can read the apps.** health, finances, career, gcp-observability
  and obsview each serve a read-only MCP server at `/mcp` for a claude.ai
  connector. Each takes its own bearer token (`MCP-TOKEN`), never the
  passcode, and the two never open each other's door. It is POST only, so
  scale to zero still works. obsview ports appkit's gate to .NET.
- Each public app keeps its own passcode gate. gcp-observability, health and
  finances also take Google sign-in, from appkit, for the people on each app's
  list, and career and observability take Microsoft's (obsview has its own .NET
  version). Without its settings, an app shows only the passcode
  ([plan](plans/google-sign-in.md)).

<details><summary>Speaker notes</summary>

Walk a request through: DNS at Cloudflare points straight at the
container app (it must stay DNS-only, or the managed certificate can't
validate). The app wakes from zero, appkit's gate checks the passcode or sign-in, and
FastAPI reads its documents from blob storage as its managed identity. There
are no keys in config.

`/healthz` reports the running version and `/readyz` that dependencies
answer. Every deploy is smoke-tested on those (slide 5). Each job has a
side-effect-free `selfcheck` command for the same reason.

</details>

---

## 5. How a change reaches dev

```mermaid
flowchart TB
  ask(["you ask Claude, in factory"]) --> wt["worktree + branch<br/>edit, tests, docs, make run"]
  wt --> verify["verify.sh<br/>lint, docs check, tests,<br/>red check"]
  verify --> pr["PR: required checks<br/>pre-commit, test, terraform-plan,<br/>container-build"]
  pr --> merge["squash merge"]
  merge --> tag["cd-tag: version tag"]
  tag --> pub["cd-publish: build, attest, push<br/>image to ghcr.io"]
  pub --> gate{"no major update,<br/>Terraform applied?"}
  gate -- "yes" --> deploy["deploy to dev<br/>smoke test, roll back on failure"]
  gate -- "no" --> dp["deploy-pending issue"]
  dp -- "you say yes: cd-publish" --> deploy
  merge --> tf["cd-terraform: plan dev"]
  tf -- "adds, in-place changes" --> apply["apply"]
  tf -- "deletes or replaces,<br/>or an admin repo" --> tp["terraform-pending issue"]
  tp -- "you say yes: cd-terraform" --> apply
  apply -. "before" .-> gate
```

- **Nothing ships unverified.** A Claude Code hook blocks `git push` and
  `gh pr create` unless the commit is exactly what `verify.sh` passed. For a
  feature or fix, that includes its new tests failing on the old code.
- **Merging is enough, unless the change is risky.** Releases deploy and
  Terraform applies. A major update waits in a `deploy-pending` issue, and a plan
  that deletes something, or touches the admin repos, in a `terraform-pending`
  one. Say yes and Claude starts the run.
- Every deploy is smoke-tested (`/healthz` version, `/readyz`, one `selfcheck`
  run per job, a browser load), and rolled back if it fails.

<details><summary>Speaker notes</summary>

This is the slide most people need. Two lanes leave the merge: app code
(image, then deploy) and infrastructure (plan, then apply), and the deploy waits
for the apply. Only dev exists. There's no staging, by decision.

Repos are thin callers. The real pipeline is the reusable workflows in
`workflows` (slide 7), so a fix to delivery is made once.

The detail, including every gate and trap, is in
[delivery.md](delivery.md#the-flow).

</details>

---

## 6. Identities and trust

```mermaid
flowchart LR
  subgraph gh["GitHub Actions"]
    devenv["repo's dev environment"]
    applyenv["main-only apply environment<br/>(github-repos, landing zones)"]
  end
  devenv -- "OIDC, immutable subject" --> uai["uai-#lt;repo#gt;-deploy-dev<br/>Contributor on its own RG,<br/>join the environment,<br/>its own state container"]
  applyenv -- "OIDC" --> appl["apply identities<br/>Contributor + User Access Admin"]
  lz["azure-landingzone<br/>bootstrap / governance"] -- "creates and grants" --> appl
  ghr["github-repos"] -- "creates and grants" --> uai
  uai --> state[("sttfsharedjw2<br/>Terraform state")]
  appl --> state
```

- **No secrets for Azure.** Every pipeline signs in by OIDC, federated to one
  GitHub environment. A job outside it gets nothing.
- **Per-repo deploy identities** come from github-repos. Each one can change
  its own resource group and nothing else, and can't grant Owner, User Access
  Administrator or RBAC Administrator.
- **cloudflare has both environments on one identity.** Its `apply` is there to keep the
  Cloudflare token that can make changes away from pull requests.
- **No identity creates itself.** The apply identities are made by a
  component they can't apply (landing zone `bootstrap` and `governance`), so
  no pipeline can widen its own rights.

<details><summary>Speaker notes</summary>

The rule of thumb: the more an identity can do, the fewer places can use it.
Deploy identities work from any `dev` run, but only reach one resource group.
Apply identities reach the subscription, but only from `main`, in an
environment no branch can deploy to. That's also why github-repos and the
landing zones get no credentialled plan on a PR.

Every role assignment, federated credential and lock deletion emails, whoever
did it.

The full grant list and its traps: [delivery.md](delivery.md#identities-and-permissions).

</details>

---

## 7. Shared tooling: one change, everywhere

```mermaid
flowchart LR
  tmpl["template-repo-base<br/>template-repo-terraform-root"] -- "new repo from" --> repo["every repo"]
  wf["workflows<br/>reusable CI/CD, pinned by SHA"] --> repo
  ren["renovate<br/>shared presets"] --> repo
  dc["dev-containers<br/>python, dotnet and node app images (ghcr.io)"] --> apps["app repos"]
  ak["appkit<br/>git tag"] --> apps
  tc["toolchain<br/>machine setup"] --> laptop(["your machine"])
  repo -. "mise.toml pins tools" .-> laptop
  ren -. "opens bump PRs for" .-> wf
  ren -. "opens bump PRs for" .-> dc
  ren -. "opens bump PRs for" .-> ak
```

- **A repo's workflows are thin callers** of `workflows`. A fix there reaches
  each repo with its next pin bump, which Renovate opens.
- **Renovate's policy lives in one preset:** a batched Monday schedule, and
  auto-merge for low-risk updates.
- New repos start from a template and follow
  [repo-standard.md](repo-standard.md). That doc also tells a deliberate
  exception from drift.

<details><summary>Speaker notes</summary>

The pinning is deliberate: nothing changes under a repo without a PR in that
repo, through its own checks. The cost is a wave of bump PRs after each
shared release. Renovate opens them, and most auto-merge.

Tools come from mise. toolchain sets a machine up once, and each repo's
`mise.toml` pins its versions. CI installs the same ones.

</details>

---

## 8. How you hear about things

```mermaid
flowchart LR
  deploys["every deploy"] --> dcl[("Deployments_CL")]
  checks["drift, TLS expiry, job heartbeats,<br/>billable sessions, cost feed"] --> ocl[("OpsEvents_CL")]
  cost["Cost Management, nightly"] --> ccl[("Costs_CL")]
  dcl --> obs["obsview<br/>observability.jaywithers.uk"]
  ocl --> obs
  ccl --> obs
  gh["GitHub: code scanning, Dependabot,<br/>checkov skips, daily"] --> vcl[("Vulnerabilities_CL")]
  vcl --> obs
  shipped["GitHub: features and fixes shipped,<br/>vulnerabilities fixed, daily"] --> dvl[("Delivery_CL")]
  dvl --> obs
  obs -- "MCP, daily 08:00" --> chk["Claude: daily estate check"]
  obsg["gcp-observability"] -- "MCP" --> chk
  chk --> eci["GitHub issue: estate-check"]
  eci --> mail(["email"])
  issues["GitHub issues: terraform-pending,<br/>deploy-pending, deploy-failed, build-failed"] --> mail
  ra["repo-agent: weekly digest<br/>(issues, stuck Renovate PRs, findings)"] --> mail
  st["security-testing: scheduled DAST"] --> mail
  st -. "scan results (console logs)" .-> obs
```

- **A daily estate check reports problems**: a Claude scheduled task reads
  obsview and gcp-observability over MCP at 08:00 and comments on one
  `estate-check` issue in factory (app and kind only, since the repo is
  public), closing it on an all-clear day. It then looks for each problem's
  likely cause and suggests a fix, in the private run only. It replaced the alerts it can see;
  the ones on what it can't (log cap, budgets, landing-zone security, GCP
  crash and missing backup) still email. obsview is for reading: deploys, health, jobs, spend, what
  shipped and how long fixes took, and security findings (CVEs, code scanning,
  Dependabot, checkov waivers, ZAP).
- **Anything waiting for you is a GitHub issue.** Opening it emails you, and
  repo-agent's Sunday digest lists everything still open.
- **health and finances aren't in obsview**, except health's Azure standby.
  gcp-observability shows them, from Google alone, and the daily check reads both.
- **A silent emitter is reported too:** obsview lists checks quiet for two
  days.

<details><summary>Speaker notes</summary>

Three channels, on purpose. The morning estate check for "something is
broken", plus a few alerts for what it can't see. Issues for "something is
waiting for you". The digest for "here's what drifted this
week", including any Renovate PR stuck for five days.

Spend has three alarms (a running billable session, a cost anomaly, the
budget), and none of them stops anything.

</details>

---

## 9. Backups

```mermaid
flowchart LR
  subgraph az["Azure"]
    blob[("app storage<br/>career")]
    job["backup job, nightly<br/>(appkit.backup)"]
    drill["drill key<br/>in Key Vault"]
  end
  blob --> job
  job -- "age-encrypt to owner key + drill key" --> r2[("Cloudflare R2<br/>daily/ 30 days, monthly/ 1 year")]
  r2 -- "download, decrypt with drill key,<br/>compare byte for byte" --> job
  owner(["owner's offline key"]) -. "make restore-local,<br/>on a laptop" .-> r2
```

- health and finances do the same from Cloud Run, with their documents in Cloud
  Storage buckets and their drill keys in Secret Manager.
- Off Azure entirely, in R2, which the `cloudflare` repo manages. Retention is
  R2 lifecycle rules, and nothing in the apps deletes. health's copies are also
  locked until just before they expire.
- **Every run proves its copy restores.** It reads the copy back, decrypts it
  with the drill key and compares it. A failure fails the job, which the
  daily estate check reports.
- The owner's private key never goes to Azure, CI or a repo. Each June the user
  restores all three apps with it on a laptop, to prove it still works.

<details><summary>Speaker notes</summary>

The drill key exists so the backup can be tested on every run without the
real key ever being online. Losing the drill key costs nothing. Losing the
offline key leaves only the drill key, which lives in the app's own cloud: lose
that project or vault as well and nothing opens the backups.

</details>

---

## 10. Google Cloud

```mermaid
flowchart LR
  subgraph org["GCP organization (Cloud Identity on jaywithers.uk)"]
    boot["gcp-landingzone bootstrap<br/>projects, org policy, state bucket,<br/>Workload Identity pool, budget<br/>(by hand)"]
    found["foundation components<br/>Artifact Registry proxy for ghcr.io<br/>(cd-terraform, cloud: gcp)"]
    run["Cloud Run, europe-west1<br/>health, finances: service, jobs, secrets, data bucket"]
    logs[("estate log bucket<br/>logs, deploy events and feeds")]
    obsg["gcp-observability<br/>(Cloud Run)"]
    run -- "log sinks" --> logs
    logs --> obsg
    boot -- "creates the pool and identities" --> found
    found --> run
  end
  person(["you"]) -- "applies" --> boot
  gha["GitHub Actions"] -- "Workload Identity Federation" --> found
  gha -- "daily costs, security<br/>and delivery feeds" --> logs
  sentry["Sentry (EU)"]
  run & obsg -- "their own errors" --> sentry
  gha -- "failed runs with logs,<br/>and releases" --> sentry
```

- `gcp-landingzone` is the counterpart of azure-landingzone. Org policy plays
  the part of Azure Policy: one region, no service-account keys, no public
  buckets.
- **health and finances run here**, on Cloud Run, each in its own project:
  there's no shared environment to join. Their monitoring is gcp-observability plus
  Google's own crash and missing-backup alerts, not obsview.
- **health has a standby on Azure**, for when Google fails: a container app on the
  shared environment with its own storage and Key Vault. Each release reaches it once
  Google's smoke test has passed. Google copies each save to
  it with its own service account's token, so there is no stored key. A Cloudflare
  Worker (in the cloudflare repo) in front of `health.jaywithers.uk` checks Google each
  minute and sends people to the active side.
- Every project's logs land in one log bucket in the observability project,
  with deploy events. gcp-observability reads them, and its scheduled
  workflows add costs, security findings and delivery. It uses nothing from
  Azure, so it works in an Azure outage.
- **These three, and career on Azure, send their own errors and their jobs' to Sentry**
  ([the plan](plans/sentry.md)): types, stack frames and log templates, never
  an error's text. Claude reads them over Sentry's MCP server and Port shows the
  open issues. The apps work the same without it, and health's Azure standby
  sends nothing.
- **GitHub's failures go there too**: a scheduled workflow in gcp-observability
  sends failed runs from every repo, with the job's log, and records each
  successful deploy as a release. Those logs are already public on GitHub.
- health, finances and gcp-observability each serve a read-only MCP server
  at `/mcp` (slide 4), behind its own bearer token (`MCP-TOKEN` in Secret
  Manager), not the passcode. health's returns every stored record, medical
  history and chat included.
- health's insight and Chat call Gemini on Vertex AI at its EU endpoint, as the
  app's own service account, in its own project. bootstrap grants it that one
  permission.
- The domain mapping is made by hand, because only an owner of the domain can
  create one.
- Same trust model as slide 6: bootstrap is applied by a person, and pipelines
  get no rights on the organization.

<details><summary>Speaker notes</summary>

health and finances left Azure in December 2026. health's old app is gone, and its
standby there is new, for when Google is down; finances' old app stays until the old
subscription goes, as the rollback.

</details>

---

## 11. What stays human

```mermaid
flowchart LR
  claude(["Claude"]) -- "may" --> may["branch, edit, test, verify,<br/>open PR, squash-merge when green"]
  claude -- "never" --> never["push to main, force-push,<br/>bypass the ruleset, terraform apply,<br/>delete, archive or rename a repo"]
  claude -- "after your yes, each time" --> asked["start a held cd-terraform<br/>or cd-publish run"]
  you(["you"]) --> human["approve deletes, majors and<br/>admin changes, remove locks, bootstrap"]
```

- Every repo's `main` is protected by a ruleset with required checks. There
  is no admin bypass, and merges are squash only.
- Deleting infrastructure, taking a major update, changing the admin repos and
  removing a delete lock always need a person's decision.
- When Claude asks and when it just proceeds: [autonomy.md](autonomy.md).

<details><summary>Speaker notes</summary>

End on this: the speed comes from automation, and the safety from a few
steps that stay with a person. Those steps are small and each is announced
by an issue, so nothing waits silently.

</details>
