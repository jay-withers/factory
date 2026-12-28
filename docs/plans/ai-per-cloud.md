# AI on each app's own cloud

**Status:** in progress
**Owner of decisions:** the user.

## Why

career and repo-agent call DeepSeek, which stores personal data in China and may
train on it, and each needs an API key. Each app's own cloud offers models it
can call privately, as itself, with no key.

## Outcome

- Given health, when it calls a model, then it calls Gemini at Google's EU
  endpoint, in its own project.
- Given career, when it calls a model, then it calls one in its own Azure
  subscription, as its managed identity, with processing kept in the EU.
- Given repo-agent, when it calls a model, then it calls one on Amazon Bedrock,
  as its Lambda role, in London or the EU.
- Given the work is finished, when the three live apps' secrets are searched,
  then none has a DeepSeek key.

## Out of scope

- market-agent: paused, and stays on DeepSeek.
- One model or one project for every app.

## Decisions

- **Each app uses its own cloud's AI** (user, 2026-12-28). A shared Google
  project, `jaywithers-ai`, was built and turned down before it was applied:
  health gained nothing from it, and the others would have needed cross-cloud
  sign-in.
- **health: Gemini 3.5 Flash-Lite.** Google lists Gemma for US processing only.

## Open questions

- **career's model.** Which small models Azure offers from North or West Europe
  with EU-only processing, and their price. Microsoft's region table wasn't
  readable. Settled in step 3.
- **repo-agent's model.** Nova Micro and Nova Lite run in London itself.
  Claude Haiku 5.5 does too, but is billed through AWS Marketplace. Settled in
  step 5 by trying them on a sample digest.

## Steps

| # | Repo | Change | Criteria it delivers | PR | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | health, gcp-landingzone | Gemini in health's own project | health | [health#454](https://github.com/jay-withers/health/pull/454), [gcp-landingzone#34](https://github.com/jay-withers/gcp-landingzone/pull/34) | done |
| 2 | gcp-landingzone | Remove the unused shared project's code | | [gcp-landingzone#37](https://github.com/jay-withers/gcp-landingzone/pull/37) | done |
| 3 | career | An Azure AI resource, and the app calling it as itself | career | | |
| 4 | aws-landingzone | Let repo-agent's role call the chosen models | repo-agent | | |
| 5 | repo-agent | Bedrock instead of DeepSeek | repo-agent | | |
| 6 | health, career, repo-agent | Remove the DeepSeek keys | No DeepSeek key | | |

`appkit.ai` (appkit v0.12.0) came from the shared design. It takes the project
as an argument, so health can adopt it. With health its only user, whether to
keep it is decided in step 3, when career's client is written.

## Risks and rollback

- **A different model writes differently.** Each app's output is compared on
  sample data before it switches.
- **Rollback:** until step 6, reverting an app's PR puts it back on DeepSeek.
