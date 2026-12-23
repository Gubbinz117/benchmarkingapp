# Rule packs: each source's transform rules, released separately

The user's idea, 2026-12-18. **Built for the LGBF 2026-12-21** (`silver/packs.py`, `packs/lgbf/`); the LFR's comes
2026-12-21 too (`silver/lfr.py`, `packs/lfr/`, below). **The watcher was built 2026-12-21** (see [as built](#the-watcher-as-built)). Not built yet: editions with
fingerprints, and steps such as pick and add, which the LFR needs. How it works now:
- A new install uses the newest pack in the image. The scheduler tries any newer one in the image every minute, and
  looks for releases tagged `pack-lgbf-N` in `PACKS_REPO` once a day, before the ingest.
- A pack is refused if it isn't exactly the allowed shape, its checksum (the release asset's digest) is wrong, it
  needs a newer app (`engine`), or it can't read every saved version. One that would change figures already loaded,
  or drop rows, waits for an administrator on the Data page. Otherwise it's used at once. Old packs can be used again.
- Each new pack still goes through the checks of `lgbf.md` when the data is rebuilt.
- `manage.py check_packs` checks every pack in `packs/` against the saved versions; the smoke test runs it.
- Merging a pack into `main` publishes it: `.github/workflows/release-packs.yml` makes the release, never as
  "latest", and fails if an already published pack's file was edited.
- The mapping page shows an administrator's choices as text to send Claude, so they can become the next pack.

A **rule pack** is a data file saying how to read one source: for each edition of each file, which line and service holds
what, its lasting identity, the reason for each change, breaks in the series, and the checks to pass. The app
holds the engine that follows it. A new year, or a reissued file, then needs a new pack, not a new app version or a redeploy.

## Rules, never code
- Packs are JSON, checked against a strict schema. **Never download or run code, formulas, templates or SQL**: anyone who
  could change a pack could then run programs on the user's server.
- **The engine is the building-block engine of [TRANSFORMS.md](../TRANSFORMS.md)**, so packs and people's flows share it.
- A pack may only use steps the engine knows: pick, rename, add, subtract, group, mark a break. A new kind of step needs
  an app release. Expect that for big redesigns, rarely for a normal year.

## Identified by number, not by year
The user's point, 2026-12-21: **a file can be revised within a year, and the revision can change the rules** (LFR
workbooks are reissued, the Housing Regulator corrects returns, Nomis and NRS revise recent figures). So:
- **Each pack has a plain running number per source**: 1, 2, 3 and so on. The highest number is the newest. The number
  says nothing about years, and several packs may cover the same year.
- **Each pack is complete**: every rule for every year the source has, not just the changes. The newest pack alone is
  enough, and going back means choosing an older number.
- **Rules belong to an edition of a file, not to a year.** An edition is recognised by a fingerprint: the publication it
  came from, its published or modified date, and the layout (sheet names, headers, line codes). Never by checksum alone,
  since a corrected figure must not need new rules. A year can have several editions: first release, revised,
  corrected. A later edition with the same layout uses the same rules, and its changed figures become amendments.
- **A file that matches no edition goes through [unannounced changes](#unannounced-changes)**, below. It is never
  loaded on a guess.

## Frequent re-releases
The LGBF can be reissued monthly, and other sources revise often. Most reissues change figures, not layout, so:
- **A reissue in a known layout needs no new pack and nobody's time.** The daily check loads it, runs the checks, swaps
  if they pass, and records changed figures as amendments. No notification; the Data page lists each reissue and what
  changed.
- **Only a new layout needs a new pack.** For the LGBF that's rare: renamed or moved columns, a new file. New indicator
  codes or councils are data, not layout, and come through without a new pack.
- Waiting for an administrator is only for a **new pack** that would change figures already loaded, or a reissue whose
  changes fail the checks (a figure 100 times bigger, a council gone, most of a year blank). Then the last good
  figures stay and one notice is sent.
- A file identical to one already saved (same checksum) is not stored again. How long older copies are kept is the open
  bronze-versions question.

## Unannounced changes
The user's point, 2026-12-21: **sources change names, columns and sheets whenever they like, without notice.** The
published guidance and the blank forms help with the yearly changes, but the app can't depend on them. So the app
copes by itself first, and needs us only when it truly can't.

**1. Notice every change, whenever it comes.** The daily check looks at every source for a new file (ETag, date or
checksum), not only when one is expected. Each new file's layout is compared with the editions the pack knows.

**2. Rules that bend with small changes.** Rules find things by what they are, not where they are:
- Headers are searched for, not fixed to a row. Sheets are found by name pattern or by their contents.
- Columns are found by name, with letter case, spaces, punctuation and notes like `[r]` or `[Note 29]` ignored, plus
  any other names the pack lists for them. Their order doesn't matter.
- LFR lines are found by line code before label, Ofcom and DESNZ councils by `S12` code before name.
- Extra columns, sheets or rows are allowed and noted. Only something the rules **need** going missing stops a load.
- These cover most real changes seen in the studies: moved headers, reordered and added columns, `r01` becoming `r1`.

**3. Prove renames from the data itself.** Reissues overlap with what was loaded before: the same councils and years.
When a needed column is missing, the app compares each unknown new column with the missing one's previous values:
- Identical values on almost every overlapping row (or matching the LGBF's own figures) is proof: "`SFBB %` is now
  `Superfast availability`: 31 of 32 councils identical". The app uses it, records it with the evidence, and tells the
  administrator what it did. One click undoes it.
- Close but not identical (a revision plus a rename), or several candidates: the app **asks**, showing both columns
  side by side. Nothing loads until an administrator chooses.
- No candidate at all (a column split in two, a new method, a new file): the year keeps its last good figures, the
  file waits in bronze, and the administrator is told what is missing and the exact words to send Claude.

**4. Local fixes don't wait for us.** An administrator's choice works straight away on their install, stored like the
mapping page's choices today. When a newer pack covers the same edition, the pack is used and any difference shown.
An install with no internet can still be fixed.

**5. Always checked before swapping.** Whatever route a figure took, the checks (plan A in [lgbf.md](lgbf.md)) still run:
council count, blanks, size of change against the last version. A wrong guess that slips through step 3 is caught here.

**6. Test it on purpose.** Keep a small real file from each source as a test case, and test the rules against altered
copies: renamed, reordered and dropped columns, moved headers, renamed sheets, an extra blank row. Each should be
handled, proved or asked about, never loaded wrongly.

The `automap.py` guesses used straight away today become step 3: used only when proved, otherwise asked.

## What a pack says
- Source, pack number, the date it was made, and why (for example "LFR 2025-26 reissued 3 March: two lines merged").
- Each edition it knows, with its fingerprint, the years it covers and its state: *ready* (checked against real figures)
  or *prepared* (made from the blank form).
- The lowest engine version it needs. An app too old for it keeps its current pack and says an app update is needed.

## Every layout change gets a new pack
The user's rule, 2026-12-21: **each time a change to a source's layout, column names or anything else the rules read is
detected, a new pack is released for it**, and parsing must never fail.

**The watcher runs on the user's server** (the user's choice, 2026-12-21: not GitHub), as the collector stack
([COLLECTOR.md](../COLLECTOR.md)), so the dev environment needn't keep running.
1. Fetch each source's newest files, keep them in the collector's own data, and compare their layout with every
   edition the latest pack knows.
2. Same layout: nothing to do. Different in any way the rules read (a header, a column name, a sheet, a line code,
   a file name), even if the app could cope by itself: **draft a new pack**.
3. The draft adds the new edition, with the steps of [unannounced changes](#unannounced-changes) already applied:
   renames proved from the data, and the evidence attached.
4. Test it: replay every saved edition, the new file included, and rebuild the LGBF figures. A draft that can't read
   every file, or misses a check, is marked as failing and says why.
5. Push it to its own branch (`pack/<source>-<number>`, never `main` or `release`), open a pull request, and send the
   ntfy notice: "LFR 2025-26 layout changed. Pack 13 is ready to review" or "... needs Claude: column split in two".
   The ntfy topic is kept in the collector stack's settings, never in the repo.
6. **The user merges it in the GitHub app** (one tap), which releases `pack-<source>-<number>`. A change needing real
   work is done by Claude in the same pull request.

If the collector is off or deleted, the watcher stops, but each install still notices changes itself (step 1 of
unannounced changes) and tells its administrator: "LFR's layout changed and no pack covers it yet". The watcher also
sends a weekly "still watching" notice, so silence never hides a stopped watcher.

Installs pick the new pack up the next day. The watcher reports nothing about anyone's install.

**Parsing never fails the app.** Between the change and the pack, and if anything ever goes wrong:
- Every source loads on its own, inside a guard. An error in one file stops only that file: the app, the other
  sources and the last good figures carry on.
- A file is never partly loaded: all of it or none.
- The new file is kept in bronze, so once the pack arrives it loads without waiting for the next release.
- A pack is released only after it has read every saved edition of its source. An install refuses a pack that fails
  on its own files, keeps the one before and says so.
- The install's own steps (bend, prove, ask) cover the gap of a day or so. Anything they can't prove waits for the pack.

Build note: the watcher may only push `pack/...` branches and open pull requests. It never merges, tags, publishes a
pack or touches `release`.

### The LFR's pack, as built (2026-12-21)
- **Lasting ids for services and lines**, each with every name it has had. No editions or fingerprints: names cover
  eight years of forms, and a name only counts under its own headings ("roads > maintenance > other").
- `sum_of` adds up parts in years the whole wasn't asked for, `total_of` is what it must equal, `adjustments` are the
  government's own sums that make older years comparable, and `breaks` say where years can't be compared, and why.
- A figure under a name the pack doesn't know is left out and reported, never guessed. A line typed in by a council with
  only zeros beside it is ignored.
- `manage.py check_packs` reads every saved workbook with the newest pack and lists unknown names and sums that don't add up.
- LFR pack 2 needs engine 3 (app after 0.6.0). An older app refuses it, and tries again once updated.
- Other packs need engine 2. The collector doesn't watch the LFR yet (`packs.WATCHED`).
- Engine 7 (2026-12-21) adds `each_row` (a list kept line by line); engine 8 adds `period_of_file`, `header_lines`,
  `periods_across` and a measure's `occurrence`, and names sheets by whole words ("Table 1" is not "Table 15").
  Housing Regulator pack 2 needs engine 7, SEPA pack 1 engine 8. Engine 9 reads years from 1800 (NRS pack 1).
  Engine 10 (2026-12-22) adds `section` (`from` and optional `to`: the words lines begin with, for two tables one under the
  other), `area.scotland` (the area column's words for Scotland, such as "All") and notes on year columns ("2025 [p]" is
  2025, flagged p). Nomis pack 1 and ASHE pack 1 need it. `check_packs --source <name>` checks one source.
  Engine 11 (2026-12-22) adds `area.only: "scotland"` (a UK-wide table's rows without a Scottish code are left out) and
  finds `area.scotland`'s words in the `flag` column where the area is blank (DESNZ's "Scotland Total" has no code).
  Workbooks are read only for the sheets a table names. DESNZ pack 1 needs it. Also in engine 11: `member` may be a
  list of up to five plain names (a file renamed between years; still exactly one file must match), and a breakdown's
  `first` is the value a council card shows first where there's no total (Ofcom's 4G). Ofcom pack 1 needs them.
  And: `periods_across.measures` gives each measure's words before its year columns ("Number of children FYE 2024",
  "Percentage of children FYE 2024 (%)"); financial years may be written "FYE 2024" (ending 2024: 2023-24); the unit
  `fraction` is a share written 0 to 1, kept as published and shown as a percentage. DWP pack 1 needs them.
  And: an `ignore` name ending `#2` ignores only that repeat of a column (SDS's cohort, again beside the shares).
  A breakdown with a `first` is never added up on the council page: its values overlap or hold a total.
  And: `periods_across.measures` words may follow the period ("2025 Rate per 1,000") and may be a list of spellings;
  a `section` may have only `to` (a table above its notes). Children's social work pack 1 needs them.
  And: a breakdown's `files` gives its value by file, with no column (each age group's own workbook). Free personal
  care pack 1 needs it.
  And: a breakdown's `parts` gives its value by where each table lies, a `sheet` and/or `from`/`to` headings (one
  table per school sector, on its own sheet or stacked); `area.unnamed` finds a council column with no heading by its
  councils' names, never its position; a line repeated word for word counts once (two that differ are still refused).
  School statistics pack 1 needs them.
  And: `period.also` gives a second kind of period read from the same column, with its own `lgbf_year` rule (PHS's
  latest calendar year among financial years); of sheets that fit equally, the one whose whole name the rules give is
  read. PHS pack 2 needs them.
  And: `areas_across` reads councils as columns, found by the line naming the most councils (a `label` column, or
  with `unnamed_label` a blank-headed one found by what it holds, names each line's measure; `until_blank` and
  `ends_at` end the table); `family` reads every saved file of a family (`swf_202603`) in a range (`each`, each
  file's period from its key, `period_of_file` with only `kind`) or only the newest (`newest`); `earlier` gives older
  files of a family their own layout, up to a period (`to`); periods `quarter` ("Apr-Jun 2025", "2025 Q1") and months
  written "Apr 2021". Welfare Fund pack 1 needs them.
  And: `blocks` reads years side by side, each a block of the same columns (`years`, `measures` and `groups`: lines
  from the area column's name; a repeated name is told apart with `occurrence`), with each year's label inside its
  own block and `spellings` for a year the publisher mistyped; `area.drop_notes` leaves bracketed notes, stars and a
  footnote number out of names; years as columns count when finding the header. Planning pack 1 and Council Tax
  pack 1 need them.
  And: `answers` reads a table with an answer a line, the label column (any of `label`'s names) naming each line's
  measure and refusing a label it doesn't know unless `skip` names it, with the years (`across: "period"`, `kind`)
  or a breakdown's groups (`across: "<breakdown>"`, which has no names) as the other columns; calendar periods may
  be two years pooled ("2007/2008"). Household survey pack 1 needs them.
  And: `area.files` names the council of a file that is one council's own (by the file's key or its family's,
  `ccr_stirling` for `ccr_stirling_2024`), with no area column; a breakdown's `skip` passes over a form's unfilled
  lines ("Please select from drop down") and `needed` passes over a line naming none of the needed breakdowns (a
  total); `ends_at_column` ends the table at a column (notes typed beside it are not columns); `section` headings may
  run on into the next cells ("3b" | "Breakdown of ..."); `period.blank` names a form's unfilled year ("0"), whose line
  is left out. Climate reports pack 1 needs them.
- Engine 12 (2026-12-22): an `ignore` name may hold `{year}`, for columns renamed as the years roll on
  (`Complaints_upheld_{year}` is Complaints_upheld_2627, _2526...; `Dec{year}_Annual_Return_Submitted`); a `family`'s
  `months` reads only those months of a monthly family (`[3]`: each March's file); and `period_of_file` takes the
  newest file's month from its key too (`ci_datastore_202611` is 2026-11). Care Inspectorate pack 1 needs them.
- Engine 13 (2026-12-23): a `section` heading may hold `{n}`, any table number ("Table {n}: Homelessness applications"
  is Table 1a one year and Table 2 the next), and `{year}`, any year after the words (telling "... at 31 March: 2003
  to 2026" from "... at 31 March as a proportion"); a cell that is only a short note in brackets ("[a]") or "<4" is a
  mark, never words; a period cell's note ("2025-2026 [n]") is each figure's flag on that line; quarters may be
  written "2019 Quarter 1". Homelessness, public sector employment and non-domestic rates pack 1 need them.
  The marks and period notes apply only to packs that need engine 13: older packs read "[d]" or "[NR]" as words, as
  they always did (ASHE, free personal care), so their saved figures don't change. A newer pack number brings them in.

### Finding the table, as built (2026-12-21)
- `bronze/parse.py` looks at the first 50 lines of every sheet for the line with the most known column names: the
  pack's, the app's, the last version's and an administrator's choices. The sheet's name doesn't matter.
- It refuses the file if two sheets fit equally, no sheet fits, or line 1 looks like a title and no header is known.
  Nothing is saved, so it's tried again daily and loads once a new pack knows the names.
- Excel or CSV is decided by the content, not the name. Old `.xls` files are refused.
- Tried on the real files: title lines, an extra sheet, Excel in place of CSV, reversed columns and markers all loaded
  the same figures. Cut-short, empty, wrong, broken and web-page files, and one without Fife, left the figures as they were.
  A new install with a damaged first download works on every page and puts itself right with the next download.

### The watcher, as built
- `silver/watch.py` compares and drafts, `silver/propose.py` makes the branch and pull request through
  GitHub's API, and `manage.py watch_sources` runs both. The collector runs that daily. Without `--propose` it only says what it found.
- **Settled alone**: a new id, title or file name; a file replaced by one with the same figures; a renamed column or
  council whose values are at least 95% the same in the rows both versions have, with one candidate only; and new
  columns, which the draft leaves out.
- **Left for a person**: anything else, including two columns with the same values. The pull request is then a GitHub
  *draft*, which can't be merged by accident, and says to ask Claude.
- Column order isn't a change. Neither are bad figures in a known layout: each install's own checks hold those back.
- Each draft is tested on every saved version and with the checks an install runs. The same draft is offered once, even if
  it's closed. A later change adds a commit to the same branch, unless someone else has committed there.
- Notices need `NTFY_URL` in the collector stack. **GitHub doesn't notify the user of these pull requests**, because
  they're opened with the user's own token. So until ntfy is set up, look for them (`gh pr list`) at the start of a chat.
- Names in the files are untrusted: `watch.plain` cleans them before they reach a pack, a commit or a pull request.

## Publishing
- Packs live in this repo under `packs/lfr/`, tested by replaying every year and rebuilding the LGBF figures.
- Each is a GitHub release with its own tag, `pack-<source>-<number>`, such as `pack-lfr-12`. It must never match the
  app's `v*` tags or be marked as the latest release. The number only goes up; it is never reused.
- **Published only when the user says so**: merging the pack's pull request is that say-so (see below). Never change
  one once published: release a new number.

## In the app
1. The image includes the newest pack at build time, so a new install, or one without internet, still works.
2. The daily check looks for a pack with a higher number for each source. The repo is public, so no token is needed, and nothing about the
   user is sent.
3. Check the checksum, schema, source and engine version. Refuse the pack if any is wrong.
4. Rebuild silver **beside** the current tables and run the checks. Only swap if they pass, otherwise keep the last good data.
5. If figures for years already loaded would change, show an administrator the differences and wait. A pack that
   only adds a year applies by itself.
6. Keep old packs, so an administrator can go back with one click.

The Data page shows for each source: "Rules no. 12 (3 March 2027), covers 2017-18 to 2025-26", which edition each
year was read from, and "2026-27 is out, waiting for rules" or "2025-26 reissued, waiting for rules" when a file matches
no edition. Those files are kept in bronze and left out of silver.

Choices made by the user on the mapping page still win over a pack. Show where they differ.

## Telling the user there's work to do
Asked for by the user on 2026-12-18. The daily check sends **one** notification when something needs doing:

| When | Message |
|---|---|
| A new blank form or guidance is out (LFR: about July) | "The 2026-27 form is out. Ask Claude to prepare its rules." |
| The form or guidance is reissued | The same, saying it changed |
| A published file is reissued with a layout no rule knows | "2025-26 was reissued with a new layout. Ask Claude to update its rules." |
| Still no rules a month before the figures are expected (LFR: early January) | Reminder |
| New figures don't fit the rules, or fail the checks | "2026-27 needs a look. Your current figures haven't changed." |
| New figures loaded | "2026-27 is in." |
| A source's page can't be read for 7 days | "Can't check for new files." Otherwise silence looks like no news |

- Always shown on the home page for administrators, with the exact words to send Claude. That needs no set-up.
- **Phone: ntfy** (agreed by the user on 2026-12-18). Free app, no account, one web request from the app, so no extra container.
  Set by the administrator in the app, with a "Send a test" button. Off until set.
- The ntfy topic works like a password: make a long random one, store it as a secret, and never log it. Messages go through
  someone else's server, so they name only the source and year: no people, councils, figures or address.
- Record each notice so it's sent once, retry if sending fails, and never let a failure stop the daily check.
- The same route could later report failed backups.

## Which sources
Worth it where layouts change: LFR, the Care Inspectorate and probably the school workbooks. Not for stable
APIs such as PHS. Decide for each as it's studied.
