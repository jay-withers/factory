# Learning AWS: repo-agent on Lambda

**Status:** proposed
**Owner of decisions:** the user. Open questions below need their answer.

## Why

The user wants to learn AWS and to see what fits its free tier. repo-agent is
a good first workload: a weekly Go job that serves no web pages, so Lambda
runs it without an adapter. It covers identities, Terraform, secrets,
scheduling, storage and logs.

## Outcome

- Given the AWS account, when a month passes with only this running, then the
  bill is cents at most and a $1 budget alert would say otherwise.
- Given the weekly schedule, when it fires, then Lambda runs the same scan as
  the Azure job and sends no email.
- Given a shadow run, when its saved state is compared with the Azure job's
  for the same week, then both hold the same findings.
- Given a failed or timed-out run, when it happens, then the user is emailed.
- Given the AWS setup, when someone looks for a stored access key in GitHub or
  a repo, then there is none.

## Out of scope

- Moving the web apps.
- Switching repo-agent over, or retiring anything on Azure. That is decided
  after the shadow run and gets its own steps.
- Observability for AWS beyond the failure email and Lambda's own logs.
- AWS rules in [repo-standard.md](../repo-standard.md), until something stays
  there.

## Decisions

- Learn on a real workload, repo-agent, not a toy (user).
- Free tier first, otherwise the cheapest option (user).
- A paid-plan account with a $1 budget alert. The free plan closes the account
  after six months. The paid plan has no hard spending cap.
- Region `eu-west-2` (London), not the apps' current regions.
- A new `aws-landingzone` repo holds the foundations, like the Azure and
  Google ones, rather than putting them in repo-agent.
- A zip of the Go binary, not a container image: no ECR to pay for.
- DynamoDB for state (always free) rather than S3. One item holds the whole
  document.
- Parameter Store standard `SecureString` for secrets rather than Secrets
  Manager, which charges per secret.
- Applied and deployed by hand during the shadow run. `cloud: aws` in the
  shared workflows is built only if it stays.
- No DeepSeek key on AWS, so the shadow run costs nothing at DeepSeek.

## Open questions

1. **The HashiCorp freeze.** The AWS provider is HashiCorp's, and its build
   credentials were among those reported stolen. Wait for the freeze to lift
   (proposed), or pin a release from before 5 December 2026 and check its
   hashes by hand? Steps 3 and 5 depend on this; 1, 2 and 4 don't.

## Steps

| # | Repo | Change | Criteria it delivers | PR | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | none (the user) | Open the account, paid plan, MFA on root, $1 budget alert | budget | | |
| 2 | github-repos, factory | Add `aws-landingzone`; put it on the [architecture](../architecture.md) map. The user applies | | | |
| 3 | aws-landingzone | State bucket, GitHub OIDC provider, a read-only plan role in Terraform, and import step 1's budget. Applied by hand | budget, no stored keys | | |
| 4 | repo-agent | Parameter Store and DynamoDB beside Key Vault and Blob, a Lambda entry point, an option to save state without sending, and a failed save fails the Lambda run | same scan | | |
| 5 | repo-agent | `terraform/aws/`: function, 15-minute timeout, schedule, table, role and failure alarm; `make` targets to build and apply. The user applies and sets the secrets | scheduled run, failure email | | |
| 6 | none | Four weekly shadow runs, comparing state | same findings | | |
| 7 | factory | Record what was learned and cost; the user decides: switch over, keep as practice, or remove | | | |

## Risks and rollback

- **15-minute limit.** Check real run times in the Azure job's logs before
  step 5. If they're close, Lambda is the wrong home.
- **Second copy of the GitHub App key.** The user sets it in Parameter Store.
  Removing the AWS stack means deleting it there too.
- **A state write fails** (DynamoDB's 400 KB item limit, or IAM). repo-agent
  only warns today, so step 4 makes the Lambda run fail and the alarm email.
  Past the limit, move to S3, at pennies.
- **A surprise bill.** The budget alert is the notice; destroying
  `terraform/aws/` removes everything that runs.
- **Rollback.** Azure keeps running unchanged throughout. Each step is undone
  by reverting its PR, after the user destroys what it applied.
