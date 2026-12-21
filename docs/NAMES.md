# To settle: new names, and the link to the collector

When a publisher renames or adds something, an administrator says what it is on **Data > To settle**. Nothing is guessed.

- **In the app** (`silver/name_views.py`, `review.py`): choices are `NameChoice` rows, added to the published LFR rules by
  `spending.current_pack()`. The scheduler completes them from the files (`lfr_names.settle`): a new line gets an id and the totals
  it counts in, and the same line under another heading gets the same answer. Then the workbook loads.
  Published rules replace a choice that they cover.
- **With a collector** (the user's design): the app shows the collector's drafts too, and sends it the choices. The collector has
  no login. Every draft, LGBF ones too, waits for a person (`RuleDraft`, `drafts.py`). The collector's loop then tests it on every
  saved file and opens the pull request, or says what failed. "Hand over to Claude" opens it as a draft, as it is.
- **Other installs** leave `COLLECTOR_URL` and `COLLECTOR_KEY` empty and get finished rules from GitHub.

## Linking them
1. Update the collector's stack. Its log in Portainer shows a line that starts `COLLECTOR_KEY=`.
2. In the app's stack, add that line, and `COLLECTOR_URL` with the server's own address and port 8889, such as
   `http://192.0.2.1:8889`. Update the stack.
3. Open **Data > To settle**. That links them, and from then on the log hides the key.

**The key** is the collector's own (the user's decision: whoever runs the process makes the secret, and Claude never sees it).
`deploy/collector-key.py` makes it once and keeps it in `app-key` beside its data on the HDD, so it survives redeploys. It isn't in the
database copies. If it's lost or shared, put any new word in the collector's `NEW_KEY`: it makes another, to copy again. Never
ask the user to paste the collector's log before the link is made.

**What the link allows.** Requests are signed (`collector_api.py`): the key is never sent, and each works once, for two minutes. The
only things it can do are read the drafts and answer their questions. The process that listens never gets `GH_TOKEN`. Until the
app first connects, the collector works as if there were no link: LGBF drafts become pull requests straight away. The answers aren't
encrypted, so keep the port inside the home network.

## The evidence
Each name shows (0.9.1):
- What that year's guidance says about it, with a link to the PDF's page (`guidance.py`). The guidance names rows and columns,
  so a line is found by its place first. Replaying 2019-20 and 2021-22: 135 of 231 names got a passage, 131 of them by place.
  No guidance is saved for 2018-19 or 2020-21. PDFs come from outside, so `pdf_kernel.py` reads them in the flow sandbox.
- The likeliest matches, with last year's guidance for each, the LGBF costs they're in, and a warning when the known line is a
  total and the name may be only part of it. Those are never filled in.
- A few councils' own figures for both years, and where to find the line in the workbook.

**Settled by the collector itself** (`review.settle_from_guidance`): only if the guidance says outright what a line replaced ("previously
called", "replacing the"), exactly one known line fits, and its figures are 90% like the year before. Rare: one rename in 130 or so
is stated, though in several returns. The sentence is kept and shown. Undo gives it back to a person for good. If nothing is left
to ask, the collector tests the rules and opens the pull request, which a person still merges.
**Don't settle by similar words and figures**: replayed, that was wrong for 5 to 8 of the 16 to 21 lines it would have settled.

**Ask Claude** (`ask_claude.py`): the page writes the questions and evidence as a prompt to copy. The reply is pasted back and only fills in
the form, with its reasons. Nothing is saved until a person saves it, and only answers that were offered are taken. No key needed.

**Blank forms** (`lfr_form.py`): each year's blank return comes out months before the workbooks. The collector reads every box as if it
had a figure, and asks about names it doesn't know for returns with no workbook yet (`review.look_at_form`). A name counts only
beside a known line or service, and not if it says "check" or "last year": that leaves out the form's own boxes. Without figures,
the suggestions are by wording only. The workbook's own questions replace the form's when it arrives.
2025-26 (checked 2026-12-21): rules no. 2 know every name. With the school meals names hidden, it found exactly those.

**The same page lists everything else that waits**: files held back or unreadable, and rules waiting.

## The tests before a pull request
Every workbook is read with the new rules. Then the LGBF's costs are rebuilt (`cost_checks.Trial`) and compared with the same under the
published rules, as some years' forms never asked for a cost's parts. It needs the LGBF's figures, so a year they haven't published yet
isn't tested. Accepting 27 wrong suggestions one at a time: the file tests caught 7 and the costs 1. The other 19 left every LGBF
cost right but would have put a detail line under the wrong name. So a person's look still matters.

## How good the suggestions are
Replaying past years, the right answer is among the three shown for 175 of 180 renames. "Fill in the best matches" pairs the surest
first and gets 147 of 180 right, 7 wrong and leaves 26 blank. It also fills in 35 of 125 new names wrongly, so about one in five
is wrong and the page says so. With the right answers, 19 of 24 workbooks load with no faults; the others need Claude.
