# AI on each app's own cloud

**Status:** in progress
**Owner of decisions:** the user.

## Why

The apps called DeepSeek, which stores personal data in China and may
train on it, and each needed an API key. Each app's own cloud offers models it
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
- **career: `gpt-5.4-nano` in North Europe**, on the EU-only `DataZoneStandard`
  type. Azure refused the account in West Europe (not accepting new customers),
  the only other region the location policy allows, so newer small models such
  as `gpt-6-luna` are out of reach. Microsoft's MAI-Thinking-1 is listed at a
  higher price, with no EU-only option. Azure retires `gpt-5.4-nano` on
  2027-09-21.
- **repo-agent: `gpt-oss-120b` in London**, OpenAI's open-weight model. On a
  sample digest Nova Micro and Nova Lite couldn't rank the findings, and the
  smaller `gpt-oss-20b` sent invalid JSON one time in eight. A run costs about
  $0.002.
- **`appkit.ai` goes.** career's client speaks another API, so health would be
  its only user, and health has its own.

## Steps

| # | Repo | Change | Criteria it delivers | PR | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | health, gcp-landingzone | Gemini in health's own project | health | [health#454](https://github.com/jay-withers/health/pull/454), [gcp-landingzone#34](https://github.com/jay-withers/gcp-landingzone/pull/34) | done |
| 2 | gcp-landingzone | Remove the unused shared project's code | | [gcp-landingzone#37](https://github.com/jay-withers/gcp-landingzone/pull/37) | done |
| 3 | career | An Azure AI resource, and the app calling it as itself | career | [career#351](https://github.com/jay-withers/career/pull/351), [career#356](https://github.com/jay-withers/career/pull/356), [career#357](https://github.com/jay-withers/career/pull/357) | done |
| 4 | aws-landingzone | Let repo-agent's role call the chosen models | repo-agent | [aws-landingzone#4](https://github.com/jay-withers/aws-landingzone/pull/4) | done |
| 5 | repo-agent | Bedrock instead of DeepSeek | repo-agent | [repo-agent#255](https://github.com/jay-withers/repo-agent/pull/255) | done, live as v0.33.0 |
| 6 | health, career, repo-agent | Remove the DeepSeek keys | No DeepSeek key | [health#463](https://github.com/jay-withers/health/pull/463) | health and repo-agent done; career's waits for the user to delete it from its Key Vault |
| 7 | appkit | Remove the unused `appkit.ai` | | [appkit#53](https://github.com/jay-withers/appkit/pull/53) | done |

## Risks and rollback

- **A different model writes differently.** Each app's output is compared on
  sample data before it switches. career's wasn't: only the app may call its
  model, so the first refresh after release is the test.
- **Rollback:** since step 6, going back to DeepSeek means reverting an app's PR
  and setting a new key.
