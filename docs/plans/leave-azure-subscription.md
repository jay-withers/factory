# Leave the current Azure subscription

**Status:** active. The deadline is the end of December 2026.
**Owner of decisions:** the user.

## Why

The current Azure subscription is going away. Everything on it moves to the
user's own Google Cloud, their own Azure subscription (a separate tenant) or
AWS. health has already left. The split across three clouds is deliberate:
the user wants multicloud experience, so don't consolidate it to save work.

## Outcome

- Given the old subscription is gone, when each app is used, then it works from
  its new home.
- Given the move is finished, when repos, variables and DNS records are
  searched, then nothing points at the old tenant.
- Given the move is finished, when data and secrets are compared with the old
  ones, then none were lost.

## Out of scope

- Moving health or gcp-observability, which are already on Google Cloud.
- Running the AKS cluster or resuming market-agent.
- Hosting apps on Cloudflare, considered and declined for now: Containers cost
  about $5/month and need a new pipeline. A new app is the place to try it.

## Decisions

Destinations (user):

| Thing | Goes to | Code change |
| --- | --- | --- |
| finances | Google Cloud Run, like health | yes |
| career, security-testing, observability (obsview) | own Azure | literals only |
| market-agent (stays paused), landing zone, AKS root (no cluster) | own Azure | literals only |
| repo-agent | AWS Lambda, switched straight over | yes |
| github-repos and cloudflare state, pipeline identities | own Azure | literals |

## Open questions

None.

## Steps

| # | Repo | Change | Criteria it delivers | PR | Status |
| --- | --- | --- | --- | --- | --- |
| 0 | none (the user) | Copy off the old subscription: github-repos and cloudflare state (`sttfsharedjw`), every app's blobs and Key Vault secrets, and last month's cost by service | none lost | | done |
| 1a | factory | Fix [greenfield.md](../greenfield.md): github-repos and cloudflare state must be copied, not started fresh | none lost | [#135](https://github.com/jay-withers/factory/pull/135) | done |
| 1b | every repo with a literal | At rebuild time, when the new subscription exists: change the tenant literals, rename `sttfsharedjw`, and size `monthly_budget` (no credit and no spending cap) from step 0's costs. Backend renames merge only after the new account exists, or the old pipelines break | nothing old | | |
| 2 | none (the user applies) | Rebuild by greenfield.md steps 0 to 9. Push the github-repos state after `terraform state rm` of its `azurerm_*` resources, and cloudflare's as it is | apps work | | done 2026-12-17, except market-agent (paused) and repo-agent (step 4) |
| 3 | gcp-landingzone, github-repos, finances, cloudflare | Move finances to Google Cloud, using health's move (health#366) as the template; planned in [finances-to-gcp.md](finances-to-gcp.md). If it isn't cut over 10 days in, put it on own Azure and port it later | apps work, none lost | [finances#344](https://github.com/jay-withers/finances/pull/344), [cloudflare#60](https://github.com/jay-withers/cloudflare/pull/60) | done 2026-12-17 |
| 4 | github-repos, aws-landingzone, repo-agent | After the deadline work. Rewrite [aws-learning.md](aws-learning.md) without the shadow run. Pin an AWS provider from before 5 December 2026 (HashiCorp freeze) | apps work | | |
| 5 | factory and others | Update the docs and search `repos/` for old IDs, then let the old subscription go | nothing old | | |

## Risks and rollback

- **Little time, over Christmas.** Only step 0 is unrecoverable. finances and
  career also back up daily to Cloudflare R2.
- **greenfield.md has never been run end to end.** Expect fix-up PRs.
- **Rollback.** Until the old subscription goes, the old apps keep running and
  DNS can be pointed back.
