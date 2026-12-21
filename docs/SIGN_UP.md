# Asking for an account: design

The user's decision, 2026-12-18: people create their own accounts, and an administrator approves them.
**Built 2026-12-21** (not released yet): `accounts/views.py` (`ask`, `decide`), `AccountRequest` and `Switches`.
Bots: a hidden field, a signed start time (3 seconds at least), 3 requests an hour from one address, 50 waiting.
Invite links were offered and not chosen.
**Goes in the LGBF release** (user's decision). Accounts get email addresses: see [EMAIL.md](EMAIL.md), which changes
the "Without email" section below.

**Today** only administrators create accounts, on People. Accounts have a username and password and **no email address**
(Django's unused `email` field is always blank). A forgotten password is reset by an administrator.

## For the person
1. "Ask for an account" on the sign-in page: username, password, and a short note saying who they are.
2. They see "An administrator needs to approve this". No session starts and nothing else opens.
3. Signing in with the right password while waiting says it's still waiting. A wrong password gives the usual
   message, so strangers can't find out who has asked.
4. Once approved they sign in as normal, and set up two-step sign-in where it's required.

## For administrators
- People shows requests first: username, note, when. **Approve** or **Decline**, one click each. Approving never makes an
  administrator: that stays a separate step.
- The menu shows a count, and ntfy says "Someone has asked for an account", with no name or note.
- A switch on People turns requests on or off. **Off by default**, so other installs stay closed until they choose.

## Keeping it safe
- Waiting accounts are separate requests, not users, so no page or API can mistake one for an account. The password
  is stored hashed, as for users. The account is made on approval.
- The username is checked again on approval, as someone else may have taken it.
- Limits: 3 requests an hour from one address, 50 waiting at once, the note at most 300 characters and always shown as
  plain text. One notification for several requests in an hour.
- A hidden field and a minimum time catch simple bots. No outside CAPTCHA: it would share visitors with another company
  and need the content policy loosened.
- Declined requests are deleted straight away, and unanswered ones after 30 days.
- "That username is taken" reveals that an account exists. Accept it, as limits make it slow to use, or let the
  administrator settle clashes.
- allauth's own sign-up pages stay closed. Never include `allauth.urls`.

## Without email
Nobody's identity is proved: the administrator goes by the note, so should check with the person another way. Email would
allow confirmed addresses, "you're approved" messages and password resets, but needs a mail account and its
password on the server, and stores more personal data. Could be added later as an option.
