# New names: the page, and its link to the collector

When a publisher renames or adds something, an administrator says what it is on **Data > New names**. Nothing is guessed.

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
3. Open **Data > New names**. That links them, and from then on the log hides the key.

**The key** is the collector's own (the user's decision: whoever runs the process makes the secret, and Claude never sees it).
`deploy/collector-key.py` makes it once and keeps it in `app-key` beside its data on the HDD, so it survives redeploys. It isn't in the
database copies. If it's lost or shared, put any new word in the collector's `NEW_KEY`: it makes another, to copy again. Never
ask the user to paste the collector's log before the link is made.

**What the link allows.** Requests are signed (`collector_api.py`): the key is never sent, and each works once, for two minutes. The
only things it can do are read the drafts and answer their questions. The process that listens never gets `GH_TOKEN`. Until the
app first connects, the collector works as if there were no link: LGBF drafts become pull requests straight away. The answers aren't
encrypted, so keep the port inside the home network.

## How good the suggestions are
Replaying past years, the right answer is among the three shown for 175 of 180 renames. "Fill in the best matches" pairs the surest
first and gets 152 of 180 right, 8 wrong and leaves 20 blank. It also fills in 36 of 125 new names wrongly, so about one in five
is wrong and the page says so. With the right answers, 19 of 24 workbooks load with no faults; the others need Claude.
