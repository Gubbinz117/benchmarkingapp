# Demo link: design

Asked for by the user on 2026-12-18: an optional link that opens a temporary session without signing in, removed when
the visitor leaves. **Considered, not built.**

## What the visitor gets
A "Try the demo" button on the sign-in page, only when an administrator has turned it on. It opens the real app, with
a "Demo: nothing is kept" bar and a "Leave demo" button.

- **Can:** browse indicators and charts, choose a council, change indicator settings for themselves, and look at
  a ready-made notebook, its datasets and the ready-made report, with a PDF made beforehand.
- **Can't:** write or run Python, edit report code or designs, upload images, make PDFs, create API tokens, see People,
  mapping, account or raw file pages, or change anything shared.

Running Python is the main line not to cross. The sandbox is strong, but a stranger shouldn't get to test it, and one
long run would block everyone, as jobs run one at a time.

## How it works
1. The button sends a POST with the usual CSRF check, so a link, crawler or preview can't start demos. If someone is
   already signed in, it does nothing.
2. The app makes a temporary account: `is_demo`, an expiry time, no usable password, never an administrator. It can't be
   signed in to again. Everything a person owns is already removed with their account (`CASCADE`).
3. **Pages are refused unless listed.** Middleware holds the short list of allowed page names and methods, so a page added
   later is closed to demos until someone opens it. Test every address in `config/urls.py` against the list.
4. The sample notebook, datasets and report come from a fixed sample built from the shared figures.
   **Never copy or show a real person's work.**
5. Demo accounts skip two-step sign-in, as there's nothing to protect, and are hidden from People.

## Removing it
Browsers don't reliably say when someone leaves, and moving between pages looks the same as leaving. So use several:

| Trigger | Removed |
|---|---|
| "Leave demo" | At once |
| Page closed or left (`pagehide` sends a beacon) | After 2 minutes, unless another page is opened first |
| No activity | After 15 minutes. Open, visible pages send a quiet signal every minute |
| Always | 2 hours after starting |
| Demo turned off, or app restarted | All at once |

Removal deletes the account, everything it owns and its server session. Access is refused from the moment it expires, even
if the clean-up hasn't run. The cookie also ends with the browser. A backup taken during a demo may hold its temporary
settings, but no personal details, as none are asked for.

## Limits
- 20 demos at once, 5 starts an hour from one address, and a cap on saved changes. Beyond that: "The demo is busy".
- Address limits rely on the real visitor address, already checked for the public address.
- `HTTPS_ONLY` and the content policy apply as usual. Ask search engines not to list demo pages.

## The switch
On People, administrators only: off, on for 1 day, 7 days, 30 days, or until turned off. **Off by default.** It shows how many
demos are open, with "End all now". Turning it on says plainly that anyone with the address can look around.

## Watch out for
- Care Inspectorate data will hold names and contact details. Keep it out of demos.
- Any new page, API or source must decide whether demos may see it. The default is no.

## Effort
Medium. **To be built after all the other datasets** (user's decision, 2026-12-18). Review the security before release.
