# Terraform modules: off the registry's floating ranges

**Status:** done (2026-12-09), apart from the follow-ups below
**Owner of decisions:** the user. Open questions below need their answer.

## Why

Everything else in the estate is pinned to content: Actions and pre-commit
hooks by commit SHA, images by digest, appkit by the commit in `uv.lock`,
downloads by checksum. Terraform modules are the exception. 60 module calls
take `version = "~> 0.x"` from the Terraform Registry, and
`.terraform.lock.hcl` locks providers, never modules, so a new module release
arrives unchecked on the next `init`. Every repo skips checkov's `CKV_TF_1`
to allow it. Since the December 2026 HashiCorp breach (see
[delivery.md](../delivery.md)) the registry itself is in question.

38 of the 60 are `Azure/naming/azurerm`, which is archived upstream. It only
joins a slug and a suffix into a name, so plain locals replace it with no
registry download at all. What's left, azure-landingzone's 7 Azure Verified
Module calls, are pinned to a commit SHA instead.

## Outcome

- Given any active Terraform root, when it inits, then no `Azure/naming`
  module is downloaded: names come from local expressions.
- Given the deployed dev resources, when the PR's plan runs, then no Azure
  resource is created, updated, replaced or destroyed. The naming module's
  `random_string` resources are either moved (where `name_unique` is used, so
  the suffix is kept) or destroyed (pure state, nothing in Azure).
- Given a Terraform module call in an active repo, when checkov runs, then
  `CKV_TF_1` passes: the source is a git URL pinned to a 40-character commit
  SHA with the tag as a trailing comment, and no file skips the check.
- Given a new upstream tag of a SHA-pinned module, when Renovate runs, then
  it opens a PR moving both the SHA and the tag comment.
- Given a clone, when `make standard-check` runs, then a registry module
  source, an unpinned git module source or a `CKV_TF_1` skip is reported.

## Out of scope

- terraform-root-aks and market-agent, both parked: their module calls stay as
  they are until they come back (repo-standard's "parked" notes say so).
- Modules nested inside the AVM modules: each pulls
  `Azure/avm-utl-interfaces/azure` from the registry under its own range. A
  SHA pin on the outer call doesn't reach it. The user chose to accept that
  rather than replace the AVM modules with plain resources (2026-12-08).
- Providers: already locked with hashes in `.terraform.lock.hcl`.
- git-demo's tag-pinned hooks: the deliberate exception to the standard.

## Decisions

- Replace `Azure/naming` with per-repo locals, not with
  `Azure/avm-utl-naming/azure`: that is another registry module, and the
  names it builds aren't guaranteed identical.
- SHA-pin azure-landingzone's AVM calls on the outer source only (the user's
  call, 2026-12-08). Turned down: plain `azurerm` resources (bigger diff, but
  no registry at all), exact versions only (still the registry).
- Renovate moves the pins through a regex custom manager in the `renovate`
  presets: its Terraform manager reads a `?ref=` as a tag and has no digest
  support, so on its own it would never move a SHA. While the HashiCorp freeze
  is on, these updates don't auto-merge either.
- Exact registry versions (`= 0.5.0`) are the fallback only if the custom
  manager can't be made to work.

## Open questions

None.

## Steps

| # | Repo | Change | Criteria it delivers | PR | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | factory | This plan | - | factory#111 | merged |
| 2 | observability | Pilot: local names replace `Azure/naming` | 1, 2 | observability#190 | merged |
| 3 | career, health, finances, security-testing, repo-agent, azure-container-apps, github-repos, template-repo-terraform-root, azure-landingzone | Same, one PR each | 1, 2 | career#267, health#355, finances#301, security-testing#150, repo-agent#219, azure-container-apps#118, github-repos#185, template-repo-terraform-root#121, azure-landingzone#125 | merged |
| 4 | renovate | Custom manager for SHA-pinned Terraform git modules | 4 | renovate#111 | merged |
| 5 | azure-landingzone | AVM calls pinned by SHA, `CKV_TF_1` back on | 3 | azure-landingzone#130 | merged |
| 6 | factory | repo-standard rules and `standard-check.py`: `tf-module-pin` (registry source, git source not in the custom manager's form, `version` on a git source, `CKV_TF_1` skip), plus `action-pin` and `docker-pin` so every other reference stays content-pinned too | 5 | this PR | |

Every Terraform PR's plan has to show criterion 2 before it merges. Each
merge opens a `terraform-pending` issue (the destroyed `random_string`s
count as changes) for the user to apply; azure-landingzone's `bootstrap` is
`make apply` by hand.

## Risks and rollback

- **A name comes out different**, which replaces the resource (a storage
  account or key vault loses its data). The PR's plan shows it as a replace:
  don't merge until it shows none. Rollback is reverting the PR before apply.
- **A `moved` block misses a `random_string`**, so `name_unique` gets a new
  suffix and the resource is replaced. Same guard: the plan.
- **Renovate never sees the pins**: the dependency dashboard in
  azure-landingzone shows whether it does after step 4. If not, fall back to
  exact registry versions.

## Follow-ups

- Apply the `terraform-pending` plans (state-only `random_string` destroys) and
  run `make apply` in azure-landingzone's `bootstrap`.
- After those applies, drop the now-unused `random` provider from observability,
  health, repo-agent, azure-container-apps, github-repos and azure-landingzone.
- terraform-root-aks and market-agent (parked) still call registry modules.
