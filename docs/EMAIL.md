# Email addresses and password resets: design

The user's decision, 2026-12-21: every account has an email address, and the app sends emails for password resets.
**Built 2026-12-21** (not released yet): `accounts/emails.py`, `accounts/outbox.py`, the reset pages in `config/urls.py`.
Emails and ntfy notices wait in `Outbox` and the job runner sends them, retrying for up to a day. Addresses are
stored only once confirmed, so every stored address is verified; people can sign in with it. Without email
settings, people who have no address are not asked for one. Not built: emailing notices to administrators for
anything but account requests. Goes with account requests ([SIGN_UP.md](SIGN_UP.md)) in the LGBF release.

## Accounts
- One confirmed email address per account, unique. People still sign in with their username, or with their email.
- **Asking for an account** needs an email. It must be confirmed by a link before the request reaches an administrator.
  That alone stops most junk. The "approved" and "declined" emails then tell them the outcome.
- **Existing accounts** are asked for an email at their next sign-in, and confirm it by link.
- **Changing it** needs the password and confirming the new address, and tells the old one.
- Administrators see emails on People. An administrator can still reset a password by hand.

## Emails it sends
Confirm your address, Reset your password, Your request was approved or declined, Your email or password changed.
Plain text, short, the app's name, and no figures.
Optionally, notifications for administrators by email as well as ntfy.

## Done with allauth
- allauth already handles confirmation and reset: one-time links that expire, limits on how often, and the same answer
  whether or not an address is known, so nobody can find out who has an account.
- Expose only those pages in `config/urls.py`, with templates in our style. Still never include `allauth.urls`.
- Links use a fixed `APP_URL` setting, never the address the request came from, so a forged request can't send a
  reset link pointing elsewhere.
- Changing a password, or resetting it, ends all other sessions.

## Sending
- Any SMTP mail service, set by environment variables: `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`
  (a secret, in Portainer only), `EMAIL_FROM`, `APP_URL`. No extra container.
- Free options, to choose when building: a mail service's free plan (a few hundred emails a day), or an existing mail account's
  app password. Either is enough for a small group.
- Sent by the job runner, retried, and never stopping a page. A "Send a test email" button for administrators.
- **Without email settings** the app works as now: no reset link, administrators reset passwords, account requests
  don't need confirming. Say so on People.

## Personal data
Email addresses are personal data. They're kept only on the account, removed with it, left out of the API and logs,
and never sent to a notification service.
