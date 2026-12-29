# Sign in with Google or Microsoft

**Status:** in progress
**Owner of decisions:** the user. Open questions below need their answer.

## Why

Every app asks for one shared passcode. It can't say who signed in, it can't
be taken from one person without changing it for everyone, and anyone who
learns it is in. Google or Microsoft can check the person instead, with their
own second factor, and each app only keeps a list of who is allowed.

The apps on Google Cloud (health, finances, gcp-observability) use Google. The
ones on Azure (career, observability) use Microsoft. Below, "Google" in the
outcomes means whichever the app uses.

## Outcome

- Given an app with Google sign-in set up, when someone on its allowed list
  chooses "Sign in with Google", then they reach the app's first page and
  stay signed in for as long as the passcode would have kept them in.
- Given a Google account that isn't on the list, or whose email Google hasn't
  verified, when it signs in, then it is refused and told so.
- Given a person taken off the list, when the app next starts with the new
  list, then their existing session no longer works.
- Given an app with no Google sign-in set up, when the sign-in page opens,
  then it shows only the passcode, as today.
- Given Google sign-in is broken or misconfigured, when someone uses the
  passcode, then it still works, until step 9 removes it.
- Given a claude.ai connector, when it calls `/mcp`, then its bearer token
  works as before, and a Google session doesn't open `/mcp`.

## Out of scope

- market-agent (paused).
- `/mcp`, which keeps its own bearer token.
- Different rights for different people: everyone on the list sees everything.
- How the apps reach storage, secrets and databases.

## Decisions

- **Each app uses its own cloud's sign-in** (the user's choice, 2026-12-28, after
  first choosing Google everywhere). This replaces the decision against Entra
  sign-in, which was made because people without a Microsoft account must get
  in: on the Azure apps they can be invited to the tenant as guests.
- **In the app, not in front of it.** IAP and Easy Auth would stand before the
  passcode rather than beside it, and before `/mcp`. Cloudflare Access needs
  proxied DNS, which the managed certificates can't validate through.
- **The passcode stays as a fallback first** (the user's choice), and goes in
  its own step once every app has been signed in to the new way.
- **gcp-observability goes first** (the user's choice): one user, no personal
  records.
- **One Google OAuth client for its three apps**, with one redirect URI each. A client per
  app would contain a leaked secret better, but is three sets of hand-made
  credentials to rotate.
- **Sessions are signed with the client secret as well as the app's own key.** A
  key made from the passcode alone could be guessed offline from one cookie, and
  the client secret alone would let one app's leak forge sessions in all of them.
- **The OAuth client lives in `jaywithers-platform`**, as every app shares it.
- **One secret per app, `GOOGLE-SIGN-IN`**, holding the client ID, the client
  secret and the allowed emails as JSON. No version means the button is
  hidden, as `MCP-TOKEN` does for `/mcp`. Emails are personal, so they never
  go in a repo, a log or Terraform.
- **The Google app stays in Testing.** Publishing needs a home page and a privacy
  policy, so everyone allowed is also listed as a test user.
- **One Entra app registration per Azure app, with no client secret.** Each trusts
  only its app's managed identity, through a federated credential, so nothing
  expires or can leak. They are single-tenant, and made by hand: no pipeline
  identity has Microsoft Graph rights.
- **Microsoft accounts are matched by object ID, within the one tenant**, never by
  email or user name, which Microsoft says can change hands. The list starts from
  the operator IDs Terraform already has.
- **Microsoft sessions are signed with a random key from Terraform** as well as the
  app's own, as there is no client secret to mix in.
- **Only `openid email` is asked for**, and only `openid profile` of Microsoft,
  which `oid` needs. No name, no picture, no access to
  anything in the account, and no Google token is kept.

## Open questions

None.

## Steps

| # | Repo | Change | Criteria it delivers | PR | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | appkit | The Google flow and a session that names its person, beside the passcode gate | All, for the Python apps | [appkit#47](https://github.com/jay-withers/appkit/pull/47) | done, v0.11.0 |
| 2 | gcp-observability | The button, the routes, the secret's container and `make secrets` | All, here | [gcp-observability#32](https://github.com/jay-withers/gcp-observability/pull/32) | done, live |
| 3 | (by hand) | The user makes the OAuth client and stores the first secret, then signs in | First, second | | done, signed in 2026-12-28 |
| 4 | health, finances | The same as step 2 | All, there | [health#457](https://github.com/jay-withers/health/pull/457), [finances#386](https://github.com/jay-withers/finances/pull/386) | done, live |
| 5 | appkit | The Microsoft flow, beside the Google one | All, for career | [appkit#50](https://github.com/jay-withers/appkit/pull/50) | done |
| 6 | career | The Microsoft button, routes and settings | All, there | [career#360](https://github.com/jay-withers/career/pull/360) | done, live |
| 7 | observability | The Microsoft flow in .NET | All, there | [observability#249](https://github.com/jay-withers/observability/pull/249) | done, live |
| 8 | (by hand) | The user stores the secret for health and finances, creates the two app registrations, and signs in to each | First | | done, signed in to all five by 2026-12-29 |
| 9 | every app but health | Remove the passcode. appkit keeps its gate, which health still uses | Replaces the fifth | | |

Step 9 waits for the user's yes. health keeps its passcode, for when Google is down
([health-failover.md](health-failover.md)).

## Risks and rollback

- **Locked out:** the passcode still works until step 9. After it, correcting the
  app's `GOOGLE-SIGN-IN` secret, or its Microsoft settings, and restarting or
  redeploying it is the way back in.
- **A leaked client secret:** make a new one in the Google console, store it
  in each app, then delete the old one.
- **Undoing a step:** destroy the secret's versions and restart the app, which
  hides the button. Disabling them hides it too, but every read then fails and
  logs a warning. For Microsoft, clear the client ID and deploy. Steps 1, 2 and
  4 to 7 can also be reverted as ordinary PRs,
  since the passcode's cookie doesn't change.
