# A developer portal for the estate, on Port

**Status:** in progress (approved by the user 2026-12-31)
**Owner of decisions:** the user.

## Why

What there is to know about the estate is spread over `CATALOG.md`,
github-repos' `terraform.tfvars`, `make standard-check`, GitHub issues and the
Actions tab. When this is done, one place shows every repo and which ones meet
the standard, and has forms to request a repo and start a held deploy. It is
also the user's first internal developer platform, wanted for real use rather
than as a trial.

## Outcome

1. Given any active repo, when the user opens Port, then they see its
   description, cloud, live address, docs, dependencies, open PR count and any
   open `terraform-pending`, `deploy-pending`, `deploy-failed`, `build-failed`
   or `drift` issue.
2. Given the standard check finds something in a repo, when the sync has run,
   then that repo's scorecard shows the failing rules.
3. Given the new-repo form is filled in, when the user approves the run, then a
   PR opens on github-repos adding the entry, and nothing is merged or applied.
4. Given a held run, when the user presses its button, then they see what is
   held, and it starts only after they approve it in GitHub.
5. Given Port is down or dropped, then every way of working from before it
   still works.

## Out of scope

- Costs, errors and security findings: obsview and gcp-observability keep them.
- Port's AI features.
- Replacing `CATALOG.md` or the daily estate check.

## Decisions

- **Port, hosted** (the user), not Backstage, which needs hosting, upgrades and
  a PostgreSQL database, nor more pages in obsview. The plan moved to Backstage
  on the laptop for part of 2026-12-31, when Port's sign-up refused the user's
  email. It moved back the same day: signing in with Google worked, and the
  laptop has 7.4 GB of memory where Backstage's guide asks for at least 6 GB
  for itself.
- **All four jobs** (the user): catalogue, scorecards, new repo, held deploys.
- **A new public repo, `developer-portal`**, from
  `template-repo-terraform-root`. Terraform holds Port's blueprints, scorecards
  and forms, with a state-only identity as cloudflare has. Port's credentials
  sit in a main-only `apply` environment, so PRs get no credentialled plan.
- **A daily script pushes the catalogue to Port's API.** Every repo is public,
  so it reads GitHub with the workflow's own token and needs no GitHub App. It
  sends only what is already public. Clouds come from topics, dependencies from
  the pins of `workflows`, `appkit` and `dev-containers` plus a short hand-kept
  file.
- **Port reaches one repo only.** Its GitHub integration is installed on
  `developer-portal` alone, and starts only `new-repo.yml` and
  `start-held-run.yml`. Each first prints what it will do, then waits in a
  main-only environment for the user's approval.
- **Two GitHub Apps, with keys in those environments, never in Port.** *New
  repo* has contents and pull requests write on github-repos only. *Start runs*
  has actions write and issues read on the deployable repos only.
- **`start-held-run.yml` works from a fixed list**: listed repos,
  `cd-terraform.yml` or `cd-publish.yml`, on `main`. It refuses when no matching
  issue is open, and always starts a new run, never a re-run.
- **No button for github-repos, azure-landingzone or gcp-landingzone**, whose
  identities are privileged, nor for the paused market-agent and
  terraform-root-aks.
- **Claude never presses these buttons or approves these runs.**

## Open questions

Answered with the user in step 0, before anything is built:

- Does the free plan include scorecards and forms, and do API syncs count as
  runs? The pricing page lists 5 seats, 10,000 entities and 400 workflow runs
  and doesn't say. Without scorecards, findings become plain fields on each
  repo.
- Does the GitHub integration work on a personal account, limited to one repo?
  The docs describe partial support. If not, steps 5 and 6 are dropped and Port
  links to the Actions page instead.
- Can the Terraform provider manage Port's "workflows"? Port calls the older
  "actions" legacy, so use workflows if it can.

## Steps

Pause after step 4 for a week or two of use: steps 5 and 6 add write access.

| # | Repo | Change | Criteria it delivers | PR | Status |
| --- | --- | --- | --- | --- | --- |
| 0 | (Port) | The user signs up: free plan, EU region. Answer the open questions | | | signed up; questions open |
| 1 | factory | This plan | | #193, #195, then this PR | done |
| 2 | github-repos | `var.repos` and `state_consumers` entries; held for the user's yes | | | |
| 3 | developer-portal | Blueprints and the catalogue sync, with tests | 1, 5 | | |
| 4 | factory, developer-portal | `--json` on `scripts/standard-check.py`, then scorecards from it | 2 | | |
| 5 | developer-portal | New-repo form and workflow; the user creates its GitHub App | 3 | | |
| 6 | developer-portal | Held-run button and workflow; the user creates its GitHub App | 4 | | |
| 7 | factory | delivery.md, the architecture deck, greenfield.md and CLAUDE.md's hard rules | | | |

The deck's estate map must name the new repo as soon as it is in `CATALOG.md`,
so that slide changes with step 2, not step 7.

## Risks and rollback

- **The free plan shrinks.** Nothing depends on Port, and the definitions and
  sync are in git, so a move rewrites only the part that talks to Port.
- **A stolen Port login** could fill in forms but can't approve a GitHub run.
- **A stale catalogue.** Each entry shows when it was last synced, and a failed
  sync opens an issue.
- **Undo:** uninstall the GitHub Apps, delete the Port account and archive the
  repo (the user's step).
