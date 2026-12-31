# A developer portal for the estate, on Backstage

**Status:** in progress (approved by the user 2026-12-31 for Port; moved to
Backstage the same day, see Decisions)
**Owner of decisions:** the user.

## Why

What there is to know about the estate is spread over `CATALOG.md`,
github-repos' `terraform.tfvars`, `make standard-check`, GitHub issues and the
Actions tab. When this is done, one place shows every repo and which ones meet
the standard, and has forms to request a repo and start a held deploy. It is
also the user's first internal developer platform, wanted for real use.

## Outcome

1. Given the clones are synced, when the user runs `make run` and opens the
   portal, then every active repo shows its description, cloud, live address,
   docs, dependencies, open PR count and any open `terraform-pending`,
   `deploy-pending`, `deploy-failed`, `build-failed` or `drift` issue.
2. Given the standard check finds something in a repo, when the catalogue is
   refreshed, then that repo's page shows the failing rules.
3. Given the new-repo form is filled in, when the user approves the run, then a
   PR opens on github-repos adding the entry, and nothing is merged or applied.
4. Given a held run, when the user presses its button, then they see what is
   held, and it starts only after they approve it in GitHub.
5. Given the portal is stopped or dropped, then every way of working from
   before it still works.

## Out of scope

- Hosting it. The user decides that after using it locally; it would need
  sign-in, a PostgreSQL database and somewhere to run.
- Costs, errors and security findings: obsview and gcp-observability keep them.
- Replacing `CATALOG.md` or the daily estate check.

## Decisions

- **Backstage, run locally first** (the user, 2026-12-31). Port, hosted, was
  the first choice, but its sign-up refused the user's own-domain address.
- **All four jobs** (the user): catalogue, scorecards, new repo, held deploys.
- **A new public repo, `developer-portal`**, from `template-repo-base`: the
  Backstage app and a catalogue script, with no Terraform while it runs only
  on the laptop.
- **It listens on localhost only**, with Backstage's guest sign-in and a
  throwaway SQLite database. The catalogue is rebuilt from source, so there is
  nothing to back up.
- **A script writes the catalogue as Backstage entity files**, into a
  gitignored folder. It reads factory's `repos/` clones, the GitHub API and
  `scripts/standard-check.py --json`. Clouds come from topics, dependencies from
  the pins of `workflows`, `appkit` and `dev-containers` plus a short hand-kept
  file. No `catalog-info.yaml` is added to the other repos.
- **The portal can start two workflows and nothing else**: `new-repo.yml` and
  `start-held-run.yml`, both in `developer-portal`. Its token is fine-grained,
  with actions write on that repo alone, in the gitignored `.env`. Each
  workflow first prints what it will do, then waits in a main-only environment
  for the user's approval.
- **Two GitHub Apps, with keys in those environments, never in the portal.**
  *New repo* has contents and pull requests write on github-repos only. *Start
  runs* has actions write and issues read on the deployable repos only.
- **`start-held-run.yml` works from a fixed list**: listed repos,
  `cd-terraform.yml` or `cd-publish.yml`, on `main`. It refuses when no matching
  issue is open, and always starts a new run, never a re-run.
- **No button for github-repos, azure-landingzone or gcp-landingzone**, whose
  identities are privileged, nor for the paused market-agent and
  terraform-root-aks.
- **Claude never presses these buttons or approves these runs.**

## Open questions

- Does Backstage run comfortably on the laptop? Its guide asks for at least
  6 GB of memory. The laptop has 7.4 GB and WSL already gets 5 GB of it, so
  there is no room to raise that. Step 2 measures it before a repo is created.
- Scorecards: the community Tech Insights plugin, or a small card of our own
  that lists the findings? Settled in step 5, by which is less to maintain.
- After the pause: host it, keep it local, or drop it? The user decides.

## Steps

Pause after step 5 for a week or two of use: steps 6 and 7 add write access.

| # | Repo | Change | Criteria it delivers | PR | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | factory | This plan | | #193, then this PR | done |
| 2 | (laptop) | Start a throwaway Backstage app within WSL's 5 GB and measure it | | | next |
| 3 | github-repos, factory | `var.repos` entry, held for the user's yes; the deck's estate map names the repo | | | |
| 4 | developer-portal | The app and the catalogue script, with tests | 1, 5 | | |
| 5 | factory, developer-portal | `--json` on `scripts/standard-check.py`, then scorecards from it | 2 | | |
| 6 | developer-portal | New-repo form and workflow; the user creates its token and GitHub App | 3 | | |
| 7 | developer-portal | Held-run button and workflow; the user creates its GitHub App | 4 | | |
| 8 | factory | delivery.md, greenfield.md and CLAUDE.md's hard rules | | | |

## Risks and rollback

- **Too little memory.** Step 2 finds out first. If it doesn't fit, stop and
  choose again with the user.
- **Upkeep.** Backstage is many npm packages that release often. Renovate
  groups them, and a build and a start-up check in CI guard each update.
- **A stale catalogue.** Each page shows when it was last refreshed, and
  `make run` refreshes it.
- **Someone using the laptop** could fill in a form, but can't approve the
  GitHub run without the user's GitHub login.
- **Undo:** delete the token and the GitHub Apps, and archive the repo (the
  user's step).
