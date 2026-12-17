# Move finances to Google Cloud

**Status:** done 2026-12-17
**Owner of decisions:** the user.

## Why

finances runs on the old Azure subscription, which goes at the end of
December 2026 ([leave-azure-subscription.md](leave-azure-subscription.md)).
It moves to Google Cloud Run, as health did (health#366), so the move needs
nothing from the new Azure tenant. Part of the aim is multicloud experience.

## Outcome

- Given the move is finished, when the user opens `finances.jaywithers.uk`,
  then it works from Cloud Run with every account, transaction and setting
  that the Azure app held.
- Given the nightly backup and the weekly digest, when each runs on Google
  Cloud, then the backup lands in R2 and the digest email arrives, as before.
- Given the old subscription is gone, when finances' repos and docs are
  searched, then nothing points at it.

## Out of scope

- career, which goes to the user's own Azure.
- Redesigning the app. Storage, secrets and telemetry change, and nothing the
  user sees does.
- Changing the backup format or the R2 bucket.

## Decisions

- Same shape as health: one Cloud Run service, a Cloud Run job each for the
  digest and the backup, Cloud Scheduler for the cron, Secret Manager,
  a Cloud Storage bucket for the data blob (user's decision: Google Cloud).
- Own project, `jaywithers-finances-dev`, built by gcp-landingzone's
  bootstrap, like health's.
- If it isn't cut over 10 days after step 3 merges (about 25 Dec), put it on
  the user's own Azure and port it later.

## Open questions

None.

## Steps

| # | Repo | Change | Criteria it delivers | PR | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | gcp-landingzone | Add the `finances` project, its services and its app identity (`apps.finances`), and the foundation reader. The user applies bootstrap, then foundation | project exists |  | done |
| 2 | github-repos | Give finances' `dev` environment its GCP variables (from step 1's outputs) and `events_project`. The Azure identity stays until step 6 | pipeline can deploy | [#202](https://github.com/jay-withers/github-repos/pull/202) | done |
| 3 | finances | Port the app: store and settings to Cloud Storage and Secret Manager, telemetry to Cloud Logging, the CLI, a migration script, Terraform (Cloud Run service and jobs, Scheduler, secrets, domain), workflows, docs | works, none lost | [#344](https://github.com/jay-withers/finances/pull/344) | done |
| 4 | gcp-observability | Add finances to `feed_repos` | on the dashboards | [#12](https://github.com/jay-withers/gcp-observability/pull/12) | done |
| 5 | the user, then cloudflare | The user runs the migration script, then `make bind-domain`-style mapping for the domain. cloudflare points `finances` at `ghs.googlehosted.com` | cut over | [#60](https://github.com/jay-withers/cloudflare/pull/60) | done 2026-12-16 |
| 6 | github-repos, azure-container-apps, observability | Retire finances' Azure identity, group, state and tenant entry, and its obsview row | nothing old | [github-repos#204](https://github.com/jay-withers/github-repos/pull/204), [observability#212](https://github.com/jay-withers/observability/pull/212), [security-testing#189](https://github.com/jay-withers/security-testing/pull/189) | done. The old app goes with the old subscription |
| 7 | factory | Update delivery.md, architecture.md, greenfield.md and the catalogue wording | docs true | [#140](https://github.com/jay-withers/factory/pull/140) | done |

## Risks and rollback

- **Data is the one unrecoverable part.** Freeze edits, copy, compare record
  counts, and keep the Azure app until the new one is checked. Daily backups
  are also in R2.
- **Domain mapping is a hand step.** Only a verified domain owner can create
  it; the pipeline can't.
- **Little time.** The fallback above is own Azure.
