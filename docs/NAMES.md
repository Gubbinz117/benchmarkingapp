# New names: the page, and its link to the collector

When a publisher renames or adds something, an administrator says what it is on **Data > New names**. Nothing is guessed.
Built 2026-12-21, **not released, and not finished**: see "Left to do".

- **In the app** (`silver/name_views.py`, `review.py`): choices are `NameChoice` rows, added to the published LFR rules by
  `spending.current_pack()`. The scheduler completes them from the files (`lfr_names.settle`), then loads the workbook.
  Published rules replace a choice that they cover.
- **With a collector** (the user's design): the app shows the collector's drafts too, and sends it the choices. The collector has no login.
  It answers only requests signed with `COLLECTOR_KEY` (`collector_api.py`), and the listening process never gets `GH_TOKEN`.
  Every draft, LGBF ones too, waits for a person (`RuleDraft`, `drafts.py`). The collector's loop then tests it and opens the pull request.
- **Other installs** leave `COLLECTOR_URL` and `COLLECTOR_KEY` empty and get finished rules from GitHub.
- Settings: `COLLECTOR_URL` and `COLLECTOR_KEY` in the app; `COLLECTOR_KEY` and `COLLECTOR_PORT` (8889) in the collector.

Measured by replaying past years: the right answer is in the first three for 175 of 180 renames. With the right answers, 19 of 24
workbooks load with no faults. The rest need "Hand over to Claude".

## Left to do
1. Try the app and collector as two real processes over the network, with `deploy/collector.sh` and a key set.
2. Look at the page in a browser, wide and narrow. It has only been tested without one.
3. Add the linked collector to `deploy/smoke-test.sh`, then run the image check.
4. Update `docs/COLLECTOR.md` (it says the collector listens on no port), CLAUDE.md and the CHANGELOG.
