# repo-agent on AWS Lambda

**Status:** in place; the first good scan on AWS is still to be seen (next: 2027-01-03)
**Owner of decisions:** the user.

## Why

repo-agent runs on the old Azure subscription, which goes at the end of
December 2026 ([leave-azure-subscription.md](leave-azure-subscription.md)). The
user wants to learn AWS, and repo-agent suits it: a weekly Go job that serves
no web pages. It covers identities, Terraform, secrets, scheduling, storage
and logs.

## Outcome

- Given the weekly schedule, when it fires, then Lambda runs the scan and
  emails the digest.
- Given the state copied from Azure, when the first run finishes, then known
  findings aren't reported as new and suppressions still hold.
- Given a failed or timed-out run, then the user is emailed. It is not
  retried, as a retry could send the digest twice.
- Given a month with only this running, when the bill arrives, then it is
  cents at most, and a $1 budget would have emailed otherwise.
- Given the AWS setup, when someone looks for a stored access key in GitHub, a
  repo or on a laptop, then there is none.
- Given the move is finished, when repo-agent and github-repos are searched,
  then neither has any Azure left for repo-agent.

## Out of scope

- Moving any web app.
- A shadow run beside Azure. There is no time for one before the subscription
  goes, and a missed weekly email does no harm.
- AWS in obsview or gcp-observability. The failure email and Lambda's logs
  cover one weekly job.

## Decisions

- AWS for repo-agent, free tier first, otherwise the cheapest option (user).
- A paid-plan account. The free plan closes the account after six months. The
  paid plan has no hard spending cap, only the budget's email.
- Region `eu-west-2` (London).
- The AWS provider is pinned to 6.74.0, released 23 November 2026, before
  HashiCorp's breach on 5 December. The freeze holds it there
  ([delivery.md](../delivery.md)).
- A new `aws-landingzone` repo holds the foundations, like the Azure and Google
  ones. It is applied by hand only, so no pipeline can change its own access.
- Deploy roles trust one full GitHub subject each, in the immutable form with
  owner and repo IDs, not a wildcard.
- A zip of the Go binary, not a container image: no ECR to pay for.
- DynamoDB for state (always free) rather than S3. One item holds the document.
- Parameter Store standard `SecureString` for secrets rather than Secrets
  Manager, which charges per secret. The user sets them; Terraform never sees
  the values.
- Terraform state in S3 with its own lock file, not a DynamoDB lock table.
- The Azure code and Terraform are replaced, not kept beside AWS.
- The user signs in with `aws login`, which gives short-lived credentials from
  the console session, so no access key is created.

## Open questions

None.

## Steps

| # | Repo | Change | Criteria it delivers | PR | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | none (the user) | Open the account on the paid plan, with MFA on root, and an admin user with MFA for daily use | no stored keys | | done |
| 2 | github-repos | Add the `aws-landingzone` repo. The user applies. Then add it to the [architecture](../architecture.md) map | | github-repos#207 | done |
| 3 | aws-landingzone | State bucket, GitHub OIDC provider, repo-agent's deploy role, the $1 budget. The user applies by hand | budget, no stored keys | aws-landingzone#2 | done |
| 4 | workflows | `cloud: aws` in `terraform-deploy.yml` and `terraform-unlock.yml` | no stored keys | workflows#140, #141 | done |
| 5 | github-repos | repo-agent's `dev` environment gets its AWS role and region. The user applies | no stored keys | github-repos#209 | done 2026-12-17 |
| 6 | repo-agent | Parameter Store and DynamoDB in place of Key Vault and Blob, a Lambda entry point, a failed state save fails the run; Terraform for the function, 15-minute timeout, schedule, table and failure email; a zip deploy in `cd-publish`; docs. Replaces repo-agent#240 | scheduled run, failure email | repo-agent#241 | done 2026-12-17 |
| 7 | none (the user) | Run `cd-terraform`, set the secrets, load the saved state, run `cd-publish`, then one test run | scheduled run, known findings | | done 2026-12-28. The secrets were missed at first, so the 2026-12-27 scan failed |
| 8 | github-repos, observability, factory | Retire repo-agent's Azure identity and its obsview entry; update [delivery.md](../delivery.md), [greenfield.md](../greenfield.md) and [repo-standard.md](../repo-standard.md) for AWS | no Azure left | github-repos#216, observability#241, factory#155 | done 2026-12-28 |

## Risks and rollback

- **15-minute limit.** The Azure job already stops at 15 minutes
  (`replica_timeout_in_seconds = 900`), so the scan fits today. If it grows past
  that, split it or move it to another host.
- **A state write fails** (DynamoDB's 400 KB item limit, or IAM). Today that is
  only a warning; step 6 makes the run fail. A retry would send the digest
  twice, so a failed save after a sent email must not be retried.
- **A surprise bill.** The budget emails; destroying repo-agent's Terraform
  removes everything that runs.
- **Rollback.** Until the old subscription goes, the Azure job keeps running its
  deployed image. After that there is nothing to roll back to: the weekly email
  stops until Lambda works.
