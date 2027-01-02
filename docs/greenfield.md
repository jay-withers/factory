# Greenfield: rebuilding the estate in a new tenant

How to stand the whole Azure estate up from nothing in a new tenant or
subscription, in dependency order. Written 2026-10-31 from the repos as they
are. Nobody has run it end to end yet, so check each step against that repo's
README as you go, and fix this page when it's wrong.

**GitHub stays as it is.** Repos, environments, rulesets and the OIDC owner
and repo IDs don't move with Azure. What changes is every Azure resource,
every identity, and the handful of literals listed under
[Values tied to the old tenant](#values-tied-to-the-old-tenant).

Every apply here is the user's, run locally with `make apply` as an Owner of
the new subscription, until step 6. cd-terraform can't work before then: the
`AZURE_*` variables on every GitHub environment still point at the old
tenant until github-repos is applied in the new one.

## Before you leave the old tenant

None of this comes back from Terraform. Copy it out first:

- **App data in storage accounts:** career's and market-agent's
  accounts. Each one carries `prevent_destroy`. Market-agent's DuckDB
  database is a blob too. Use `azcopy` or download every blob in each
  account. There is no database server to dump: observability's obsview
  keeps no state.
- **Key Vault secret values** for every app (`make secrets` lists the names
  per repo). The new vaults start empty.
- **health's and finances' data is on Google Cloud** (`gymlog.json` and
  `chat.json` in `jaywithers-health-dev-log`, `finances.json` in
  `jaywithers-finances-dev-state`, secrets in Secret Manager). An Azure rebuild
  doesn't touch it.
- **Anything in `.env` files** you only have on the old machine.

**Two states must be copied**, because the things they manage don't live in
Azure and start fresh would try to create them again:

- **github-repos:** every repository, ruleset and environment. Download its
  blob from `sttfsharedjw` (container `github-repos`, `terraform.tfstate`).
- **cloudflare:** the DNS records, the backup bucket and health's failover Worker. Download its blob
  (container `cloudflare`, `dev.terraform.tfstate`).

Every other root manages only Azure resources, so it starts fresh. The Google
roots keep their state in Google's bucket, which an Azure move doesn't touch.

If the old tenant is already gone, career's documents
(and finances' and health's) are still in Cloudflare R2 (`jw-app-backups`, see delivery.md's Backups), at
most a day old and encrypted to the owner's offline age key. Each app's README
("Backups") says how to restore one.

## Order

```text
0  prerequisites
1  azure-landingzone bootstrap (local state)
2  github-repos: shared state account (script)
3  azure-landingzone management → governance → connectivity → landingzones
4  github-repos, pass 1: azure-container-apps' state container only
5  azure-container-apps
6  github-repos, full apply   ◄── cd-terraform works for every repo after this
7  cloudflare
8  apps: health, finances, career, security-testing, market-agent
9  observability
10 terraform-root-aks (only when you want the cluster)
```

### 0. Prerequisites

- An Owner on the new subscription, signed in: `az login --tenant <tenant>`
  and `az account set -s <subscription>`. Also `gh auth login` and
  PowerShell 7 (for step 2). toolchain's `setup.sh` installs all of
  this.
- Decide whether the old subscription will still exist. Storage account
  names are global, so while `sttfsharedjw` exists anywhere you can't reuse
  the name (see step 2). If it does, pick the new name now and check it with
  `az storage account check-name`.
- Get the operator's new Entra object ID and UPN:
  `az ad signed-in-user show --query '{id:id,upn:userPrincipalName}'`.
- Find a region the new subscription accepts. A new subscription can be
  refused storage accounts in a region (`RequestDisallowedByAzure:
  locationineligible`, which happened in `westeurope` in December 2026). Try
  a throwaway storage account in `northeurope`, `uksouth`, `swedencentral`
  and `germanywestcentral` and use one that works. Bootstrap's `location`
  is the first place it shows; the other components' follow at their step.

### 1. azure-landingzone `bootstrap`

Its state is local and gitignored. **Move the old `terraform.tfstate` out of
`terraform/bootstrap/` first**, or the plan tries to manage the old tenant's
resources.

1. In `terraform/bootstrap/terraform.tfvars`, set both `blob_contributors`
   object IDs to the new operator. Leave `pipeline_identity.subject` alone:
   it names GitHub IDs, not Azure ones.
2. `make apply C=bootstrap`. It creates both state accounts (names seeded
   from the subscription ID, so they're new) and the landing zone's apply
   identity. Its provider block also registers the resource providers the
   platform needs (`Microsoft.App` and the monitoring ones). career's
   `Microsoft.CognitiveServices` comes from azurerm v4's default list, so add
   it there before that repo moves to v5, whose default registers nothing.
3. Put the new account names in the backend literals: the four
   `terraform/<component>/backend.tf` files (the platform account), and
   terraform-root-aks' `terraform/backends/dev.hcl` (the landing zone
   account). Open a PR in each repo for this. You'll apply from the
   azure-landingzone branch in step 3, and merge the PR afterwards.

### 2. github-repos: the shared state account

`make bootstrap` (`scripts/bootstrap-state.ps1`) creates `rg-tfstate-shared`,
the shared state account (`sttfsharedjw2`), github-repos' own container and
apply identity, and the operator's blob grant.

**Then put github-repos' old state in that container**, before anything runs
in github-repos. Take the copy saved before you left, and remove everything
Azure from it, since those resources are in the old subscription and the new
apply creates them again. Keep the `github_*` ones:

```bash
# In the github-repos checkout, with the saved copy beside it.
jq '.resources |= map(select(.type | startswith("azurerm_") | not))
    | .outputs |= del(.state_backend_config, .state_github_secrets)' \
  github-repos.tfstate > prepared.tfstate
make init                                     # the new backend
terraform -chdir=terraform state push "$PWD/prepared.tfstate"
terraform -chdir=terraform state list | grep -c '^github_'
```

`make plan` can't run until step 6: it looks up what step 5 creates. Delete
both copies after step 6, since the old one holds storage keys.

While the old account exists its name can't be reused, so choose a new one and
change it in one sweep before running the script. It appears in:

- github-repos: `scripts/bootstrap-state.ps1`, `terraform/versions.tf`, and
  the `storage_account_name` default in `terraform/variables.tf`.
- `terraform/backends/*.hcl` in azure-container-apps, cloudflare, market-agent,
  career, developer-portal, security-testing and observability.

### 3. azure-landingzone components

From the step 1 branch, in order:

```bash
make apply C=management
make apply C=governance     # needs management's workspace
make apply C=connectivity
make apply C=landingzones   # needs the hub and the private DNS zones
```

landingzones creates AKS's resource group, identity and state container. Check
the alert email lists in the management and governance tfvars, and
`budget_start_date`: Azure refuses a new budget that starts before the current
month. Then merge the step 1 PR.

### 4. github-repos, pass 1

github-repos looks up `rg-platform-dev`, `cae-platform-dev` and the events
rule, and those come from azure-container-apps. But azure-container-apps
keeps its state in a container that github-repos creates. Break the cycle by
creating only that container first.

1. Set the `TF_VAR_OPERATOR` secret on github-repos' `apply` environment by
   hand, with the new object ID and UPN (its `terraform/README.md` has the JSON
   shape). Export the same value
   locally.
2. Apply only the container:

   ```bash
   make init
   terraform -chdir=terraform apply \
     -target='azurerm_storage_container.consumer["azure-container-apps"]'
   ```

Don't create the container with `az storage container create`, as
azure-container-apps' README says. github-repos would then fail to create it
and need an `import`.

### 5. azure-container-apps

Export the operator values that step 6 will later set as secrets on its `dev`
environment: `TF_VAR_alert_email_address`. Set `budget_start_date` to the
current month, then run `make apply ENV=dev`. It creates `rg-platform-dev`,
the environment, Log Analytics and the events rule. You'll need its default
domain and verification ID below:

```bash
az containerapp env show -n cae-platform-dev -g rg-platform-dev \
  --query "{domain:properties.defaultDomain, verification:properties.customDomainConfiguration.customDomainVerificationId}"
```

### 6. github-repos, full apply

Step 2's script made the `github-repos` container, so import it first:

```bash
terraform -chdir=terraform import azurerm_storage_container.self \
  "/subscriptions/<subscription>/resourceGroups/rg-tfstate-shared/providers/Microsoft.Storage/storageAccounts/sttfsharedjw2/blobServices/default/containers/github-repos"
```

Then `make plan`. Environment variables plan as updates, since they carry the
new identities. Stop if it creates or destroys a `github_repository`, ruleset
or environment. Check `echo "$TF_VAR_operator" | jq .` too: its email and
object ID are copied to every repo.

Then `make apply`, locally, as yourself. This one apply:

- creates every Azure app's resource group, identity, state container and
  grants;
- points every repo's `AZURE_CLIENT_ID`, `AZURE_TENANT_ID` and
  `AZURE_SUBSCRIPTION_ID` at the new tenant;
- sets the operator `TF_VAR_*` secrets and the events variables;
- sets the `apply` environments for itself, azure-landingzone, cloudflare, developer-portal and AKS.

Now push cloudflare's old state into the container this apply just made
(`make init` in cloudflare, then `terraform -chdir=terraform state push` with
the copy saved before you left). Nothing in it is Azure, so it needs no
editing. Skip this and step 7 tries to create every record and the backup
bucket again.

From here, every repo applies through cd-terraform as usual, most of them on
merge. To check, run `schedule-drift` in github-repos and azure-landingzone:
both should log in and plan with no changes.

### 7. cloudflare

Nothing in Azure, but two copied values change: `container_apps_default_domain`
and `custom_domain_verification_id` in `terraform/environments/dev.tfvars`,
from step 5's outputs. PR, merge, and run cd-terraform if the plan was held. The two
`CLOUDFLARE_API_TOKEN` secrets (`apply` edits, `dev` reads) are Cloudflare's, so they
don't change. This has to land before any app
binds its custom domain.

### 8. Apps

For each of career, security-testing and market-agent (the order doesn't
matter between them):

1. The first apply. Run it locally (`make apply`) for security-testing
   (Reader on the subscription) and career (its certificate is in the
   platform's resource group): cd-terraform gets a 403 on anything outside the
   app's own group. The others can use cd-terraform. It creates the app and
   jobs on the placeholder image. An app with a custom domain needs step 7
   applied first, or Azure refuses the hostname.
2. `make secrets`, and set the values saved before the move. For
   career that includes the R2 token's two halves, and a **new**
   drill key generated straight into the vault (`make secrets` prints the
   command); the old drill key isn't needed, since the owner's key decrypts
   every copy. career's errors go to Sentry once its Sentry project's DSN is in
   `SENTRY-DSN`.
3. Restore data: career's blobs into its new storage
   account (from the copies taken before the move, or from R2), and
   market-agent's database into its new server.
4. Run `cd-publish` with the latest release tag to replace the placeholder.
   The smoke test proves it.
5. For a custom domain, run `make bind-domain` once cloudflare is applied. If
   Azure refuses because the name is still bound in the old environment,
   delete that app there first.

### 9. observability

Follow its README's "First-time setup": local `make apply` (the workspace
grant is outside its group), deploy, `make bind-domain`.

### 10. terraform-root-aks

Only when you want the cluster: it costs by the hour. It needs the landing
zone (step 3), its backend literal from step 1, and its `dev` environment
from step 6. Then run cd-terraform. The nightly session check reports a
running cluster; tag it `session-until=YYYY-MM-DD` if it is meant to stay.

### Google Cloud

GCP is a separate tenant: the jaywithers.uk Cloud Identity organization, not
the Azure subscription. Rebuilding one doesn't need the other. Follow
gcp-landingzone's README "Manual steps", in order:

1. Cloud Identity Free and domain verification.
2. Roles for the person applying.
3. The platform project and quota project, made with gcloud.
4. Google's default org policies, adopted.
5. Bootstrap's first apply, by hand, on local state (the bucket doesn't
   exist yet), then `terraform init -migrate-state` into the bucket it made.
   Then switch on the billing export into `billing_export` in the console.
6. `foundation`: run gcp-landingzone's cd-terraform. It needs github-repos'
   `apply` environment for gcp-landingzone (Azure step 6).

Apps on GCP (health, finances, gcp-observability) need bootstrap first, for their
project, deploy identity and state prefix, and foundation before their first
apply, for the ghcr.io proxy. Then follow each one's README "First-time
setup". Domain mappings are made by hand, and gcp-observability's security and
delivery feeds need its GitHub App. Each app's errors go to Sentry once its
Sentry project's DSN is in its `SENTRY-DSN`, and nowhere without one. GitHub's failures and releases need
`SENTRY_GITHUB_DSN` and `SENTRY_RELEASE_TOKEN` on gcp-observability's `dev`
environment; the Sentry organization and its EU address are literals in
`src/observability/feeds/sentry.py`. After health's and gcp-observability's first
apply, apply bootstrap again: its grants to their runtime accounts fail until
those accounts exist. health's Azure standby (`terraform/standby`) needs Azure steps
5 and 6 first, and then health's Google runtime account, whose numeric ID it trusts.

### AWS

A separate account again. Follow aws-landingzone's README "First apply", by
hand. Then github-repos sets the role it outputs on repo-agent's `dev`
environment, and repo-agent's README covers the rest.

## Values tied to the old tenant

| Value | Where | Changes when |
| --- | --- | --- |
| Region `northeurope` | azure-landingzone `*/terraform.tfvars` and `variables.tf` defaults, github-repos `variables.tf` and `scripts/bootstrap-state.ps1` (market-agent's default is already `northeurope`) | New subscription refused the region (`bootstrap` moved to `northeurope`, 2026-12-15) |
| Operator object ID (`eef251e7-…`) | azure-landingzone `bootstrap/terraform.tfvars` (×2) | New tenant |
| `TF_VAR_OPERATOR` (object ID, UPN, email) | github-repos `apply` environment secret, set by hand | New tenant |
| `microsoft_client_id` (once set up) | career and observability `environments/dev.tfvars`, health `terraform/standby/terraform.tfvars` | New tenant: run `make microsoft-sign-in` again, and set `TF_VAR_MICROSOFT_GUEST_OBJECT_IDS` for any guests |
| `sttfstatedevcbe0`, `stlzstatedevcbe0` | azure-landingzone `*/backend.tf` (×4), terraform-root-aks `backends/dev.hcl` | New subscription (names derived from its ID) |
| `google_runtime_account_id` | health `terraform/standby/terraform.tfvars` | health's Google runtime service account is recreated |
| `replica` (the standby's container URL, tenant ID and client ID) | health `terraform/environments/dev.tfvars` | New tenant, or the standby is rebuilt |
| `sttfsharedjw2` | See step 2, and health `terraform/standby/versions.tf` | Only if the old account still exists, which it does when the old subscription isn't deleted first |
| `container_apps_default_domain`, `custom_domain_verification_id` | cloudflare `environments/dev.tfvars`, and the domain in health `docs/failover-runbook.md` | New Container Apps environment |
| `health_failover.google_origin` (health's `run.app` address) | cloudflare `environments/dev.tfvars`, health `docs/failover-runbook.md` | health's Google project or service is recreated |
| Organization ID `668995077740`, billing account `01B172-6360A2-5D15E2` | gcp-landingzone `bootstrap/terraform.tfvars` | New Google organization or billing account |
| Platform project number `729113118420` (in the Workload Identity provider's name) | github-repos `terraform.tfvars` (`pipeline_environments`' `gcp` blocks) | New platform project |
| `jaywithers-platform`, `jaywithers-health-dev`, `jaywithers-finances-dev`, `jaywithers-observability-dev`, `jaywithers-tfstate` | gcp-landingzone `bootstrap/terraform.tfvars` and `foundation/terraform.tfvars`, the bucket also in `bootstrap/versions.tf`'s and `foundation/versions.tf`'s backend blocks (and the gcloud steps in its README); the platform project's, health's, finances' and observability's service accounts, and the events project, also in github-repos `terraform.tfvars` (`pipeline_environments`) | Never reusable once deleted: a new organization needs new IDs |
| AWS account `346899848944` | aws-landingzone `environments/dev.tfvars` | New AWS account |
| S3 bucket `jaywithers-tfstate` (globally unique) | aws-landingzone `environments/dev.tfvars`, `versions.tf` and `Makefile`, repo-agent `backends/dev.hcl` | New AWS account, while the old bucket exists |
| `monthly_budget = 10` | azure-landingzone `governance/terraform.tfvars`; observability's obsview `BUDGET` setting (default 10), kept equal | A subscription without the Visual Studio credit: set what you'd pay, since nothing stops spend there |

These don't change:

- The GitHub OIDC subjects (`repo:jay-withers@288264678/<repo>@<id>:…`).
  They name GitHub's owner and repo IDs.
- The built-in role and policy definition IDs in governance and github-repos'
  `locals.tf`. They're the same in every tenant.
- Alert email addresses, the Cloudflare zone and token, and GitHub PATs.
- The backup bucket and its endpoint
  (`https://4984ee9d….eu.r2.cloudflarestorage.com`, the Cloudflare account ID)
  and the owner's age public key, in health's, finances' and career's
  `environments/dev.tfvars`. They belong to the Cloudflare account and to the
  owner, not to the tenant.

Keep this table current: a new literal that names a tenant, subscription,
object ID, globally unique Azure or GCP name belongs here, or better, behind a
variable or a data source.
