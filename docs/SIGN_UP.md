# Asking for an account: design

The user's decision, 2026-12-18: people create their own accounts, and an administrator approves them.
**Built 2026-12-21** (in 0.5.0): `accounts/views.py` (`ask`, `decide`), `AccountRequest` and `Switches`.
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

## The demo link (built 2026-12-22, 0.9.8)
An administrator turns it on under **People → Demo link** (off by default; turning it off ends every visit). Then
`/demo/` shows a page with one **Look around** button, and the sign-in page offers it too. A button, not the link itself,
starts a visit, so link previews and crawlers never do.
- Each visitor gets a temporary ordinary account (`demo-<random>`, no password, `User.demo_until`), so what they change
  is theirs alone and never what everyone shares. Every link to a person deletes with them.
- It lasts 2 hours (`demo.HOURS`). Then `DemoVisitor` signs them out, and the scheduler removes the account and all it
  made (`demo.remove_expired`, every minute).
- At most 20 at once and 40 new ones an hour (`AT_ONCE`, `AN_HOUR`), so the link can't fill the database.
- Not open to visitors (`demo.NOT_IN_DEMO`): their account, email and two-step pages, API tokens, picture uploads,
  data checks and To settle. Everything shared already needs an administrator. They're never asked to set up two-step
  sign-in or give an email address, and aren't listed on People (a count shows instead).
- Flows and PDF exports work, and wait their turn with everyone's.
