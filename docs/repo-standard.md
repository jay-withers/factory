# The standard repo shape

What every `jay-withers` repo looks like, read off the estate as it is
(2026-11-29). Use it to build a new repo, to check an old one, and to tell
a deliberate exception from drift. Each repo's own CLAUDE.md wins where it
says otherwise. Where a row below lists exceptions, those are the only ones
known.

`make standard-check` (`scripts/standard-check.py`) checks the file-level
rules here against every clone, and the session sync reports a count as
`standard check:`. Its `EXCEPTIONS` and `SKIP` mirror the exceptions this doc
names: change one, change the other. repo-agent's weekly digest ports part of
the script (`standard.drift`, in its `internal/checks/standard.go`), so change a
ported rule, `SKIP` or `EXCEPTIONS` there too. developer-portal shows the
findings as a scorecard in Port, from `--json`, so give a new rule a title in
that repo's list of rules too.

## Every repo

| Path | What | Notes |
| --- | --- | --- |
| `README.md` | Why, how to run, first-time setup | The person-facing half |
| `CLAUDE.md` | Traps and decisions not to undo | Not a copy of the README. Declined changes go under exactly `## Decisions not to re-litigate` (one heading, so it greps), so the next review doesn't propose them again |
| `LICENSE` | | |
| `Makefile` | `make` with no target prints help | `help`, `install`, `lint` at minimum |
| `.pre-commit-config.yaml` | Hooks pinned by SHA, tag as a comment | Base hooks (below), gitleaks, actionlint, shellcheck, commitlint, `no-commit-to-branch` (blocks commits to `main`) |
| `commitlint.config.js` | Conventional Commits | template-repo-base's file, unchanged. An ES module (`export default`) where `package.json` says `"type": "module"` (security-testing) |
| `renovate.json` | Extends `github>jay-withers/renovate` | Never the old `template-renovate` name |
| `mise.toml` | Every developer and CI tool, by exact version | Replaced `.devcontainer/` and `.terraform-version`; set a machine up with toolchain. toolchain has none: it installs mise |
| `mise.lock` | Each tool's download URL and checksum, per platform | CI installs `--locked` when it exists; Renovate regenerates it in mise PRs; after a hand edit of `mise.toml`, run `mise lock` |
| `.vscode/extensions.json` | Recommended VS Code extensions | |
| `.editorconfig`, `.gitattributes` | LF, UTF-8, final newline; binaries marked | template-repo-base's, so editors agree with the hooks before they run |
| `.github/workflows/` | Thin callers of `jay-withers/workflows`, pinned by SHA | See below. Every other action too |

The base hooks, from `pre-commit/pre-commit-hooks`: `trailing-whitespace`,
`end-of-file-fixer`, `mixed-line-ending`, `check-yaml`,
`check-merge-conflict`, `check-case-conflict`, `check-symlinks`,
`check-added-large-files`, `forbid-new-submodules` and
`check-shebang-scripts-are-executable`. Terraform repos add `terraform_fmt`,
`terraform_validate`, `terraform_docs`, `check-tf-standards`, and tflint and
checkov per environment. Image repos add hadolint: the upstream hook's
`id: hadolint`, with the binary pinned in `mise.toml`, so lint needs no Docker
daemon (not `hadolint-docker`).
workflows and dev-containers add zizmor (workflow security), since theirs is
where the workflow logic lives. The other repos mostly just call them, so they
don't need it.

**Only where it's needed:** `docs/plans/<slug>.md`, for work that spans
several PRs (a port, a migration, a programme of features), started from
factory's [plan-template.md](plan-template.md) and merged before the first
PR it plans. It stays as the record once the work is done, with its status
updated. Not checked by `standard-check.py`: most repos never need one.

**Absent on purpose:** `SECURITY.md`, `CODEOWNERS`, dependabot (Renovate
replaces it), PR and issue templates, and `CHANGELOG` (each release's notes
replace it). Don't add them one repo at a time.

git-demo is the deliberate exception to all of it: no CI, hooks there to fail
on purpose.

**Keep running costs to a minimum.** Use a service with free minutes or
credits, otherwise the cheapest alternative. A repo that takes on ongoing
spend says why in its CLAUDE.md.

Repo settings (merge methods, the "Protect main" ruleset, required checks,
description, topics) are never set in the repo. They live in
`repos/github-repos/terraform/terraform.tfvars`.

- **Comments are the exception.** The code should read the way a careful
  developer writes it: a comment only for a non-obvious *why*, in a line or
  two. No comments that restate the code, narrate history (commits hold that)
  or cross-reference other files. The same goes for CLAUDE.md and README
  prose: say what a reader needs, once.

## Workflows

The name says when it mainly runs: `ci-` on pull requests, `cd-` after merge,
`schedule-` on a cron, `manual-` only when someone runs it. A `ci-` or `cd-`
workflow may also run on a cron (CodeQL, container-build); one that runs
*only* on a cron is `schedule-`. Each one calls a workflow in `jay-withers/workflows`
and holds only what is specific to the repo. The shared workflows themselves,
which only run when called, are named for what they do (`python.yml`), and
workflows' own CI is `_self_*.yml`.
dev-containers is the exception: its build, scan and prune workflows are its
own, because the images are what the shared workflows build on.

| File | Calls | Required check | Who has it |
| --- | --- | --- | --- |
| `ci-pre-commit.yml` | `pre-commit.yml` | `pre-commit / Pre-commit` | Every repo (named `ci-lint.yml` in appkit, github-repos, renovate, template-repo-base) |
| `ci-codeql.yml` | `codeql.yml` | none (blocks on new high/critical alerts) | Every repo |
| `cd-tag.yml` | `release.yml` | | Every repo |
| `ci-terraform.yml` | `terraform.yml` (+ `terraform-deploy.yml` plan) | `terraform / Terraform`, `terraform-plan` | Terraform repos |
| `cd-terraform.yml` | `terraform-deploy.yml` | | Terraform repos with a backend |
| `schedule-drift.yml` | `terraform-deploy.yml` with `drift: true` | | Every repo with `cd-terraform` |
| `manual-terraform-unlock.yml` | `terraform-unlock.yml` | | Every repo with `cd-terraform` |
| `ci-python.yml` | `python.yml` | `test / Test` | Python apps |
| `ci-dotnet.yml` | `dotnet.yml` | `test / Test` | .NET apps (observability) |
| `ci-container-build.yml` | `docker.yml` | `container-build` (gate) | Image repos |
| `cd-publish.yml` | `docker.yml` + `container-apps-deploy.yml` | | Container Apps apps, called from `cd-tag` |

Rules that hold everywhere:

- **A required check reports on every PR.** No path filter on the trigger.
  Filter in a `changes` job and add an always-reporting gate job. Put the
  gate in the repo before requiring it in github-repos.
- **Credentials only in a GitHub environment** (`dev`, or a main-only
  `apply`), never as repo-level variables. The shared workflow sets
  `environment:`. The calling job passes no credentials and never gates on
  `vars.AZURE_CLIENT_ID`. `secrets: inherit` is the one form allowed, where
  the called job needs a secret of its own environment (cloudflare's
  `CLOUDFLARE_API_TOKEN`, github-repos' `TF_GITHUB_TOKEN`): without it the
  called job sees none. Those repos have no repository secrets, so nothing
  else passes.
- **Every `uses:` is pinned to a commit SHA, its tag as a comment**
  (`actions/checkout@<40-hex> # v6.0.1`), in workflows and in any
  `.github/actions/*/action.yml`: Renovate's digest pinning writes that form.
  Only `./` (this repo), `$/` (this repo at the calling file's commit), an
  expression, or a `docker://` image by `@sha256:` digest goes without one.
  `standard-check.py` reports the rest as `action-pin` (and
  `jay-withers/workflows` calls as `workflow-pin`).
- **Pins move through Renovate**, not by hand, unless a fix can't wait for
  Monday. Its `github-actions` group moves every `jay-withers/workflows`
  call in a repo in one PR, so all of a repo's calls sit on **one tag**. A
  hand bump for a new input moves them all.
- **`permissions:` at the top of every triggered workflow** (`contents: read`,
  or `{}`), widened per job. A shared workflow's jobs get no more than the
  caller grants, so they set their own per job.
- **`timeout-minutes` on every job that runs steps**, in a caller or a
  shared workflow. A job that calls a shared workflow can't set one: the
  shared workflow's jobs carry it.
- **Terraform state is never planned or applied twice at once:**
  `terraform-deploy.yml` holds a `concurrency` group per repo, directory,
  environment and mode, never cancelling one in progress. The state lock
  backs it up.

## Terraform repos

```text
terraform/
  versions.tf              # terraform{} + provider{}, the only place for both
  main.tf, main.<topic>.tf # resources
  data.tf, locals.tf, outputs.tf (or <kind>.<topic>.tf)
  variables.required.tf    # (or variables.tf) no defaults
  variables.optional.tf
  moved.tf, imports.tf     # refactors and adoptions, when there are any
  backends/dev.hcl         # partial azurerm backend; Entra auth
  environments/dev.tfvars  # only dev is applied
  .terraform.lock.hcl      # committed, never gitignored
  .tflint.hcl
  README.md                # prose above, terraform-docs block below
scripts/check-tf-standards.sh  # template-repo-terraform-root's, verbatim; re-copy, never edit
```

Terraform's own version comes from `mise.toml`, like every tool.

- **Layout is enforced** by `check-tf-standards.sh` in pre-commit.
- **The lock file is committed and has hashes for** linux_amd64, linux_arm64
  and darwin_arm64. A root is not a reusable module: never gitignore it.
- **terraform-docs runs with `lockfile: false`.**
- **Versions:** `required_version = ">= 1.9"`, and providers pinned
  `~> MAJOR.0` (`azurerm ~> 4.0`, `random ~> 3.0`), never an open `>=`.
  The lock file holds the exact version; Renovate moves both. The two roots
  with S3 state, aws-landingzone and repo-agent, differ: they need `>= 1.11`
  for the backend's `use_lockfile`, and pin `hashicorp/aws` to an exact
  release from before HashiCorp's breach until the freeze in
  [delivery.md](delivery.md) lifts. Then drop their `tf-provider-version`
  exception and go back to `~>`.
- **Modules are pinned to a commit, never taken from the registry.** The
  lock file locks providers, not modules, so a module source is
  `git::https://github.com/<owner>/<repo>.git[//subdir]?ref=<40-hex SHA>` with
  the tag as a comment on the same line (`# v0.4.1`), and no `version`
  argument. That is the only form jay-withers/renovate's custom manager reads
  and moves; any other is never updated. Local sources (`./`, `../`) are
  fine. `standard-check.py` reports a registry source, any other git form and
  a `checkov:skip=CKV_TF_1` as `tf-module-pin`. See
  [plans/terraform-module-pins.md](plans/terraform-module-pins.md).
- **Every variable and output has a `description`.** A variable that can be
  wrong in a way Terraform won't catch gets a `validation` block.
- **Every checkov skip gives its reason** (`checkov:skip=CKV_X:why`). Never
  `CKV_TF_1`: modules are SHA-pinned, so it passes.
- **One `.tflint.hcl` per root.** Exclude resource types from a rule rather
  than turning the rule off, with a comment saying why.
- **Tags:** `local.default_tags` (`environment`, `managed-by`) merged into
  `local.tags`, applied to everything that takes tags.
- **A resource that is the only one of its kind is named `this`.**
- **Make targets:** `init`, `fmt`, `validate`, `plan` (and `apply`, which only
  a person runs).
- **Look shared resources up by name**, never with `terraform_remote_state`.
  Read the resource group with a data source: github-repos (or the landing
  zone, for a spoke) owns it.
- **Never grant to "whoever applies".** Grants go to explicit object IDs from
  `TF_VAR_*` variables. github-repos sets them.
- **Roots that differ on purpose:** azure-landingzone (one directory per
  component, backend in `backend.tf`, `terraform.tfvars`, and no
  `check-tf-standards.sh`, whose layout it doesn't have) and github-repos
  (single `terraform.tfvars`, `environment-files: false`). Both apply from a
  main-only `apply` environment with no PR plan. gcp-landingzone is laid out
  like azure-landingzone (a `bootstrap` component on a GCS backend) and is
  applied by hand, so it has `ci-terraform` but no `cd-terraform` yet.
  aws-landingzone is one root on an S3 backend, applied by hand only, with no
  `cd-terraform` on purpose.

## App repos (Container Apps)

`src/`, `tests/`, `pyproject.toml` + `uv.lock`, `Dockerfile` (built on
dev-containers' `python-app` images), `.dockerignore`, `.env.example`, and
`make run`, `test`, `typecheck`, `build`, `deploy`, `deployed-tag`, `smoke`,
`secrets`, `logs`, `url`. A job-only app (repo-agent, security-testing) keeps
`url`, which says it has none, and `run` runs the job once locally.
That is the Python shape, which most apps have. repo-agent (Go),
security-testing (TypeScript) and observability (.NET) are the deliberate
exceptions, below: the same Makefile targets, Terraform, workflows and
required checks, a different language inside.

- **`mise.toml`'s `python` is the image's Python** (major.minor). Local runs
  and `ci-python` test on it, so `ci-container-build` passes `"python":
  "python"` on the image (workflows v1.35.0+) and lists `mise.toml` in its
  path filter, and the build fails when they differ. No `python-version` input in `ci-python`: under mise it is ignored.

- **Shared Python comes from [appkit](https://github.com/jay-withers/appkit)**,
  never a copy: security headers, `/healthz` and `/readyz`, the passcode
  gate, secret resolution, the R2 backup job, the selfcheck loop and the
  browser-test helpers. Pin it by
  tag in `[tool.uv.sources]`
  (`appkit = { git = "https://github.com/jay-withers/appkit", tag = "vX.Y.Z" }`,
  with `"appkit[...]"` in `dependencies`), never as a PEP 508
  `appkit @ git+https://...` reference: Renovate bumps a uv git source's tag
  (running `uv lock`) but skips a direct reference. Take only the extras you
  use: `web` (headers, health, passcode, Google sign-in), `azure` (keyvault), `backup`, and `e2e` in
  the dev extra. The builder needs dev-containers v0.22.0+, which has git. A
  fix to one of those goes in appkit with its regression test. career,
  finances, health and market-agent use it. repo-agent (Go) and
  security-testing (TypeScript) can't, and are the deliberate exceptions
  (below): repo-agent ports appkit's secret resolution into
  `internal/settings`, and security-testing's lookup is one env-then-vault
  helper.
- **security-testing is the TypeScript app** (ported from Python in
  November 2026): `package.json` + `package-lock.json` in place of
  `pyproject.toml` + `uv.lock`, and Node from `mise.toml`. The image copies
  `node` out of dev-containers' `node-app` onto the ZAP base (it can't build
  `FROM` it), installs `node_modules` in `node-app-builder`, and checks with
  `"node": "node"` (workflows v1.36.0+, major only). `ci-node` calls
  `node.yml` from a job named `test`, so it reports `test / Test` like every
  other app. Node runs the `.ts` sources directly, with no build step, and
  the image runs it under `tini`, because the ZAP wrappers orphan processes
  that Node can't reap as PID 1.
- **repo-agent is the Go app** (ported from Python in November 2026, with
  golden files the Python wrote proving no visible change). In place of the
  Python files: `go.mod` + `go.sum`, `cmd/repoagent` and `internal/`, and
  `testdata/golden` pinning every visible output.
  - Go and golangci-lint come from `mise.toml`, and CI, CodeQL and the release
    all build with that Go (`GOTOOLCHAIN=local`).
  - `ci-go` calls workflows' `go.yml` from a job named `test`, so it reports
    `test / Test`, with gofmt, vet, golangci-lint, `go mod tidy -diff`,
    `-race` and the same 90% floors. `ci-codeql` passes
    `languages: '["go", "actions"]'` (workflows v1.38.0+ autobuilds Go).
  - **There is no image**: `make build` makes a static arm64 binary
    (`CGO_ENABLED=0`) and zips it as `dist/repoagent.zip`, which `cd-publish`
    attaches to the release and deploys to AWS Lambda (`provided.al2023`).
    So it has no `Dockerfile` or `ci-container-build`, and Parameter Store
    takes the place of Key Vault.
  - Logs keep the Python line format.

  A second Go app is the point at which `internal/settings` (and probably
  `internal/fetch`) become a shared Go module, the Go counterpart of appkit.
- **observability is the .NET app** (obsview, ported from FastAPI in November
  2026 with its routes, cookies and pages unchanged, and its tests ported to
  xunit). In place of the Python files, under `app/`:
  - `Obsview.slnx`, `src/Obsview` (ASP.NET Core, MVC with Razor views) and
    `tests/Obsview.Tests` (xunit.v3).
  - `global.json`, opting `dotnet test` into Microsoft.Testing.Platform, which
    workflows' `dotnet.yml` requires.
  - `Directory.Build.props`: `RestorePackagesWithLockFile`, plus analyzers and
    `EnforceCodeStyleInBuild`, so warnings-as-errors is the lint gate.
    `TreatWarningsAsErrors` stays out of it, or a new NuGet advisory would
    fail restore.
  - A `packages.lock.json` per project, committed and excluded from the
    `end-of-file-fixer` and `pretty-format-json` hooks: NuGet rewrites the
    file in its own format on every restore, and `dotnet.yml`'s `locked`
    check fails on any change.
  - A `root = true` `.editorconfig`, so `dotnet format` reads the same in
    CI as on a laptop, whatever folder the clone sits under.
  - The SDK comes from `mise.toml`'s `dotnet` (`core:dotnet`). `ci-dotnet`
    calls `dotnet.yml` from a job named `test`, so it reports `test / Test`,
    with a locked restore, the build with warnings as errors, `dotnet
    format`, and the same 90% floors. `ci-codeql` passes
    `languages: '["csharp", "actions"]'` (build-mode none).
  - The image builds on dev-containers' `dotnet-app-builder` and runs on
    `dotnet-app`, at the same version. `ci-container-build` passes
    `"dotnet": "dotnet"` (workflows v1.39.0+), which fails the build when the
    image's .NET runtime isn't `mise.toml`'s SDK major.minor.
  - Renovate's `dotnet` preset keeps the SDK pin current.
  - Nothing comes from appkit, which is Python: the passcode session and CSRF
    are ports of appkit's rules, and change there by hand.
- **Web apps have browser tests in `tests/e2e/`** (Playwright, through
  `appkit.testing`): the real app on a free port against seeded local data,
  covering the passcode gate, every screen, and each main write checked after
  a reload, with an autouse check that fails on any console error (a CSP
  block is one). `ci-python.yml` passes `playwright: true` (workflows
  v1.29.0+), so they run inside `test / Test` with no new required check.
  They skip locally without Chromium and fail under CI; `make e2e` installs
  it, and jay-withers/toolchain installs the system libraries it links on
  Linux. career, finances and health have them.
- **The smoke test is jay-withers/workflows' `scripts/smoke.sh`**
  (workflows v1.30.0+), never a copy: `make smoke` fetches it at the commit
  `cd-publish.yml` pins `container-apps-deploy.yml` to, so CI and a local run
  agree and Renovate's pin bump moves it. The README of workflows has the
  Makefile snippet. A web app whose `/` answers 200 unauthenticated (the
  login page or a redirect to it) sets `browser-check: true` in
  `cd-publish.yml`: career, finances, health and observability.
  market-agent's dashboard is the deliberate exception: its nginx gate
  answers `/` with the login form as a 401 body so deep links survive, which
  the check reads as a failure. Its own Playwright suite covers it in CI.
  Renovate keeps the check's Playwright pin current (workflows' renovate.json).
- **mypy, configured in `pyproject.toml`** (`check_untyped_defs`, the pydantic
  plugin), pinned in the dev dependencies and run by `make typecheck`.
  `ci-python.yml` passes `typecheck: mypy`, `lint: true`, `coverage-min: "90"`
  and `diff-coverage: "90"` (workflows v1.34.0+), all inside `test / Test`:
  ruff (`ruff check` and `ruff format --check`, from the locked dev extra, so
  the same ruff as `make lint` and the pre-commit hook), at least 90% total
  coverage on every run, main included, and at least 90% of the lines a PR
  changes run by a test. **No PR coverage comment**: the floors enforce it,
  and the table is in the job summary, so callers grant no
  `pull-requests: write`. Every Python repo was at 90% or more when the floor
  went on (2026-11-25). Don't meet a floor with a test that only asserts a
  mock.
- **`/healthz` reports `version`**, and **`selfcheck`** is side-effect free
  and checks every secret a job reads.
- **A web app shows its release beside its name** in the header of every
  signed-in page: `IMAGE_TAG`, trimmed, through an `app_version` template
  global, small and dimmed, and nothing when it is unset (a local run). Not
  on the sign-in page. That is a choice about the page, not a secret, since
  `/healthz` reports the tag to anyone. Keep it beside the home link, not
  inside it, so the link's name is stable. career, finances, health and
  observability do this; market-agent's dashboard does the same from its
  `config.json`.
- **Create apps on `dev-containers/placeholder:latest`** with the image under
  `ignore_changes`. Set `args`, never `command`, and
  `workload_profile_name = "Consumption"`.
- **Sizing:** `min_replicas = 0`, `max_replicas = 1`, 0.25 CPU and 0.5Gi,
  unless the repo's CLAUDE.md says why not (security-testing's ZAP needs 1
  CPU and 2Gi). A web app's liveness probe is `/healthz` and its readiness
  probe `/readyz` (observability's readiness still points at `/healthz`).
- **Every `FROM` is pinned by digest** (`image:tag@sha256:<64-hex>`), in
  every Dockerfile a repo has, and Renovate moves tag and digest together.
  `FROM scratch` and an earlier stage's name need none; `FROM ${ARG}` is fine
  when the `ARG`'s default in the same file is digest-pinned (dev-containers'
  builders). `standard-check.py` reports the rest as `docker-pin`.
- **The image runs as a non-root `USER`**, uid 10001 unless its base image
  forces another. A web app's image has a `HEALTHCHECK`; a job's says
  `HEALTHCHECK NONE`, so nobody wonders whether one was forgotten.
- **Logs use one line format**, `%(asctime)s %(levelname)-7s %(name)s
  %(message)s` or its equivalent in the app's language, so obsview groups
  errors the same way for every app.
- **Image scanning and attestation come from workflows**: the Trivy gate in
  `docker.yml`, and provenance and SBOM in `cd-publish`. Never a copy.
- **The full checklist for a new app** is in [delivery.md](delivery.md#adding-an-app-repo-to-this-flow).
  Copy from health.

## App repos (Cloud Run)

health was the first, and is the one to copy; finances is the second. Everything under Container Apps
applies except what differs here. The foundations are gcp-landingzone's, and
[delivery.md](delivery.md#identities-and-permissions) has the identities and
deploys.

- **Region** europe-west1; org policy allows nothing outside it.
- **Terraform** uses a partial `gcs` backend, the `hashicorp/google` provider
  and `default_labels` for `environment`, `managed-by` and `repo`. The deploy
  identity has no project IAM: a project-wide grant or a new API belongs in
  gcp-landingzone.
- **Both `cd-publish` and `cd-terraform` pass `cloud: gcp`** to the shared
  workflows, and `gha-creds-*.json` is in `.gitignore` and `.dockerignore`.
- **Sizing:** min 0, max 1 instance, 1 CPU and 512Mi, `cpu_idle` and
  `startup_cpu_boost` on.
- **Jobs** are Cloud Run jobs started by Cloud Scheduler, each with its name
  in `CONTAINER_APP_JOB_NAME` so the placeholder image exits.
- **Images** come from ghcr.io through gcp-landingzone's Artifact Registry
  proxy, the placeholder included, and are built for linux/amd64. `make
  deploy` owns the image and env, under `ignore_changes`.
- **Probes and smoke test use `/health` and `/ready`:** Cloud Run may answer
  paths ending in `z` itself. `make smoke` fetches
  `scripts/smoke-cloud-run.sh` from workflows. <!-- docs-check: ignore -->
- **Secrets** are in Secret Manager. Terraform makes the empty containers,
  one for every secret the code reads, and grants access per secret; values
  are set by hand (`make secrets` prints how).
- **A custom domain mapping is made by hand**, outside Terraform.
- **Not yet covered:** a GCP deploy or drift check records no event, so
  obsview doesn't show it.

## Known drift from this standard

`standard-check.py` skips git-demo, terraform-root-aks and market-agent
whole. Fix their drift when they come back, not before.

- **terraform-root-aks issues readable OIDC subjects**, not the immutable
  form. Moving needs its repo's OIDC customisation changed and new subjects
  applied in azure-landingzone's `landingzones`. Do it when the cluster comes
  back.
- **terraform-root-aks is parked** (2026-11-19): its workflow pins are at
  v1.31.6, and `cd-dev-power.yml` runs on a cron, so it should be
  `schedule-`. It carries the `no-scan` topic while parked, so repo-agent's
  digest skips it. Drop the topic, and move its AVM modules to the minor
  lines azure-landingzone uses, when it comes back.
- **market-agent is paused** (2026-11-24). Beyond `command`, below: its API's
  `/healthz` doesn't report `version` (the dashboard's does), it has no
  `run` or `url` target, its `workload_profile_name` can be null, and its
  dashboard image builds on `node` and `nginx-unprivileged` rather than
  dev-containers.
- **market-agent sets `command`** and creates its workloads on a real release
  tag rather than the placeholder. It works, because the image's ENTRYPOINT is
  the same `marketagent` and `command` is under `ignore_changes`. Don't copy
  it. Move it to the placeholder and `args` only if those resources are being
  recreated anyway.
