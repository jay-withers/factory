# Sign in with Google

**Status:** in progress
**Owner of decisions:** the user. Open questions below need their answer.

## Why

Every app asks for one shared passcode. It can't say who signed in, it can't
be taken from one person without changing it for everyone, and anyone who
learns it is in. Google can check the person instead, with their own second
factor, and each app only keeps a list of who is allowed.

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
  passcode, then it still works, until step 7 removes it.
- Given a claude.ai connector, when it calls `/mcp`, then its bearer token
  works as before, and a Google session doesn't open `/mcp`.

## Out of scope

- market-agent (paused).
- `/mcp`, which keeps its own bearer token.
- Different rights for different people: everyone on the list sees everything.
- How the apps reach storage, secrets and databases.

## Decisions

- **Google, not Entra** (the user's choice, 2026-12-28). People without a
  Microsoft account must get in, which is why Entra was tried and reverted.
  That decision stands.
- **In the app, not in front of it.** IAP and Easy Auth would be a different
  login on each cloud, and Cloudflare Access needs proxied DNS, which the
  managed certificates can't validate through.
- **The passcode stays as a fallback first** (the user's choice), and goes in
  its own step once every app has been signed in to with Google.
- **gcp-observability goes first** (the user's choice): one user, no personal
  records.
- **One OAuth client for every app**, with one redirect URI each. A client per
  app would contain a leaked secret better, but is five sets of hand-made
  credentials to rotate.
- **Sessions are signed with the client secret as well as the app's own key.** A
  key made from the passcode alone could be guessed offline from one cookie, and
  the client secret alone would let one app's leak forge sessions in all of them.
- **The OAuth client lives in `jaywithers-platform`**, as every app shares it.
- **One secret per app, `GOOGLE-SIGN-IN`**, holding the client ID, the client
  secret and the allowed emails as JSON. No version means the button is
  hidden, as `MCP-TOKEN` does for `/mcp`. Emails are personal, so they never
  go in a repo, a log or Terraform.
- **Only `openid email` is asked for.** No name, no picture, no access to
  anything in the account, and no Google token is kept.

## Open questions

None.

## Steps

| # | Repo | Change | Criteria it delivers | PR | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | appkit | The Google flow and a session that names its person, beside the passcode gate | All, for the Python apps | [appkit#47](https://github.com/jay-withers/appkit/pull/47) | done, v0.11.0 |
| 2 | gcp-observability | The button, the routes, the secret's container and `make secrets` | All, here | [gcp-observability#32](https://github.com/jay-withers/gcp-observability/pull/32) | merged |
| 3 | (by hand) | The user makes the OAuth client and stores the first secret, then signs in | First, second | | next |
| 4 | health, finances, career | The same as step 2 | All, there | | |
| 5 | observability | The same flow in .NET | All, there | | |
| 6 | (by hand) | The user stores each app's secret and signs in to each | First | | |
| 7 | appkit, then every app | Remove the passcode | Replaces the fifth | | |

Step 7 waits for the user's yes.

## Risks and rollback

- **Locked out:** the passcode still works until step 7. After it, storing a
  corrected `GOOGLE-SIGN-IN` and restarting the app is the way back in.
- **A leaked client secret:** make a new one in the Google console, store it
  in each app, then delete the old one.
- **Undoing a step:** destroy the secret's versions and restart the app, which
  hides the button. Disabling them hides it too, but every read then fails and
  logs a warning. Steps 1, 2, 4 and 5 can also be reverted as ordinary PRs,
  since the passcode's cookie doesn't change.
