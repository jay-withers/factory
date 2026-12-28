# Shared AI

**Status:** in progress
**Owner of decisions:** the user.

## Why

Each app that uses a model has its own code, key and provider. DeepSeek, which
career and repo-agent use, stores personal data in China and may train on it.
One shared, private way to call a model means changing it once, seeing the
spend in one place, and no API keys.

## Outcome

- Given health, career or repo-agent, when it calls a model, then the call goes
  to Gemini's EU endpoint in the `jaywithers-ai` Google project.
- Given one of those apps, when its identity is used in the ai project,
  then it can call models and do nothing else.
- Given a Python app, when its model or provider changes, then the change is in
  appkit.
- Given the work is finished, when the live apps' secrets are searched, then
  none of the three has a DeepSeek key.

## Out of scope

- market-agent: paused, and stays on DeepSeek.
- A proxy or gateway service between the apps and Google.

## Decisions

- **Its own project, `jaywithers-ai`, holding no data** (user, 2026-12-28). The
  platform project was chosen first, then turned down: a model call can name a
  file in its own project, and Google may read it as itself, so an app could
  have reached every app's Terraform state.
- **Gemini 3.5 Flash-Lite.** Google lists Gemma for US processing only, so
  open weights lost to EU processing.
- **Keyless.** Google trusts each app's own identity: a service account on
  Google, an IAM role on AWS, a managed identity on Azure.
- **repo-agent keeps its own small client**, because appkit is Python and it is
  Go.

## Open questions

- Which claims career's managed identity token carries, and whether it needs an
  Entra app registration. Google documents only the app registration route.
  Settled in step 5, before step 6.

## Steps

| # | Repo | Change | Criteria it delivers | PR | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | gcp-landingzone | The ai project, its caller role and the AWS pool; the user applies bootstrap | Calls models and nothing else | [#36](https://github.com/jay-withers/gcp-landingzone/pull/36) | merged, waiting for the apply |
| 2 | appkit | `appkit.ai`, from health's client | Change is in appkit | [#49](https://github.com/jay-withers/appkit/pull/49) | merged |
| 3 | health | Use `appkit.ai` and the ai project | health | | |
| 4 | repo-agent | Gemini through the AWS pool, off DeepSeek | repo-agent | | |
| 5 | gcp-landingzone | Azure pool for career; the user applies bootstrap | Calls models and nothing else | | |
| 6 | career | Use `appkit.ai`, off DeepSeek | career | | |
| 7 | health, career, repo-agent, gcp-landingzone | Remove the DeepSeek keys, and health's grant in its own project | No DeepSeek key | | |

## Risks and rollback

- **Google may refuse a federated identity on Vertex AI.** Its docs don't say
  either way. Step 4 finds out; the fallback is a service account the AWS role
  may impersonate.
- **A fault in the ai project stops AI in every app.** Everything else in
  each app keeps working.
- **Rollback:** until step 7, reverting an app's PR puts it back on what it used
  before.
