# The LGBF itself: making it robust for any install

Reviewed 2026-12-18, after planning the [LFR](02-lfr.md) and [rule packs](rule-packs.md). **Agreed by the user the same day, not built.**

**Today a new install works with no help:** every column in all six files is matched by a known name, with no guesses,
repeats or unreadable values. The four indicator files list the same 109 codes, and the council names agree.
The gaps are about what happens when the files **next** change.

## Year labels that aren't the source's own years
The user's point (2026-12-21): **the LGBF writes every year as a split year, even where the figures are for a calendar
year or a single month.** So an LGBF year never says which period a source covers. Found in the studies:

| Indicator | The LGBF's `2024-25` is | Source |
|---|---|---|
| ENV06 | calendar year 2024 | SEPA household waste |
| CLIM01, CLIM02 | calendar year 2024 | DESNZ emissions |
| ECON12a, ECON12b | March 2025 | Nomis claimants |
| ECON07 | the April 2025 survey | ASHE low pay |
| ECON08 | July 2025 data, but the month and rule change between years | Ofcom |
| C&L05, CHN10, ENV07 | survey years 2022 to 2024 pooled | Scottish Household Survey |
| SW08 | April 2024 to March 2025 (a real financial year) | PHS delayed discharges, proved 2026-12-21 |

The source tables keep each source's own period, and link it to an LGBF year only by the rule its study proved
(`tidy.lgbf_year`).

**Corrected in silver (user's decision, 2026-12-21; built the same day, in LGBF pack 2):** every LGBF figure and average
carries `period` (what it really covers), `period_kind` and `period_basis`, set during enrichment by `silver/periods.py`
from the pack's `periods`. The LGBF's own `year` stays beside it, as it lines indicators up for ranks and averages, and
traces a figure to the published file. The figures never change. Pages show the period, with the LGBF's label where it
differs. Each rule says how it's known: **proved** against the source's figures, **stated** by the LGBF's metadata or by
publication dates (CHN18's 2025-26 can only be 31 December 2025), or **unknown** outside the years it lists (broadband).
An indicator with no rule follows its metadata (financial or academic year, stated). What's left unconfirmed keeps the
LGBF's label and says so: ECON11 (no study yet), broadband before 2023-24, and the household survey's years around the
COVID gap (2018-19 to 2023-24). These are in `to-review.md`. A change to any rule is a new LGBF pack number.

## Gaps, most important first
1. **Contents aren't checked before they replace the old data.** `build()` checks that the key columns exist, then swaps.
   A file cut short, percentages published as 95 instead of 0.95, or swapped columns would go live.
2. **Council, year and code spellings aren't checked.** If `Edinburgh City` became `City of Edinburgh`, its old rows
   would count as withdrawn, and saved datasets and reports that use the name would break.
3. **A guessed column is used straight away,** flagged for someone to check. On an install nobody watches, a wrong
   guess for a figure would stay.
4. **What we learn doesn't reach other installs.** Choices on the mapping page stay in that install's database. Known names
   and the Spatial Hub file ids are in the code, so others need an app update. A file republished under a new id
   stops updating for everyone.
5. **A new install has no history.** Amendments come from comparing versions saved since it was installed, as the
   Spatial Hub offers only the current files. Two installs can therefore show different amendments.

## Plan
### A. Checks before swapping (fixes 1, 2, 3). **Built 2026-12-21**
In `silver/checks.py`, run by `build.py` before the swap. Tested on the real December 2026 files (nothing flagged)
and on damaged copies of them: cut short, renamed council, ×100 unit, swapped numerator and denominator, a blanked
year, `2023/24`. Every one was held back. Differences from the plan below:
- Real against cash and codes missing from the indicator information are **warnings**, not problems: the files are
  built one after another, so one may briefly be a version ahead.
- More rows than last time is fine (a new year adds about 7%); only fewer than 95% is held.
- A change of unit means most of an indicator's past figures moved by one factor outside 0.5 to 2, so a real-terms
  rebase (a few percent) is only a warning.
- The expected councils for a first install are `checks.COUNCILS`, until the rule pack holds them.
- Held versions show on the Data page with their problems, and administrators get one ntfy notice. "Accept and load
  it" records an `Acceptance` for that version and column mapping only. A notice also says when a new year is in.
- Each file is built inside its own guard: an unexpected error keeps that file's current figures and the others carry on.

Build the new tables beside the current ones and swap only if these pass. Otherwise keep the last good data and notify:
- All 32 councils present, years written as `2024-25`, no council, year or indicator lost, rows within 5% of last time.
- Real and cash hold the same codes, councils and years. Every code is in the indicator information.
- The value is close to numerator divided by denominator times the known scale, for indicators where it was before.
- For years already held, most figures are unchanged. If most of an indicator's history moves by the same factor,
  it's a change of unit. Many different changes are real amendments: allow them, but say so.
- On a first install there's nothing to compare with, so use the pack's expected counts.
- **Never use a guessed number column by itself** unless the data proves it (identical to the old column's values; see
  [unannounced changes](rule-packs.md#unannounced-changes)). Otherwise hold it for an administrator or a new pack. Guesses for text may stay.
- An administrator can look at what failed and accept it, because a council or indicator may really change.

### B. An LGBF rule pack (fixes 2 and 4). **Built 2026-12-21**
`packs/lgbf/1.json`, read by `silver/packs.py`. It holds each file's Spatial Hub id with its title and file name as a
fallback, the column names, words to leave out, the 32 councils with other spellings (read as the LGBF's own), and
expected counts. Expected indicators is only a warning, and low (50): the user says the count has been under 100 before.
Code renames and splits aren't in pack 1: none are known yet, and they need deciding how saved flows follow them.

- Holds file ids with a fallback by file name, known column names, council names with every known spelling, the list of
  codes with any renamed or split, and the expected counts. `mappings.py` is already plain lists, so it converts directly.
- Order: the install's own choice, the pack, the known names in the image, then a guess.
- **Show a choice made on one install as text to send to Claude**, so it can become a rule for everyone.

### C. Shared history (fixes 5), optional
- Publish the amendments found by the longest-running install with the pack: public figures only, with the dates of the
  versions compared. Shown as "found before this install", and kept apart from its own evidence.

## For someone else's install
- Packs come from this repo by default. A setting names another repo, for people who keep their own, or turns updates off.
- Each install sets up its own notifications. Nothing is reported back here.
- Test the whole path from an empty database, and replay damaged files: cut short, renamed council, changed unit, swapped
  columns, new file id.

## Order
Do A and B before the LFR. The LGBF pack is small and its answers are known, so it proves the engine that LFR needs.

## Why our Scotland and family figures differ from the LGBF's (checked 2026-12-21)
The app compares with **calculated medians** (user's choice, as in their LGBF report repo, `_ref/LGBF`, which charted
`Value_FG_Median`). Measured against every published figure (cash, all indicators and years):
- **Family groups:** the LGBF's figure is the plain **mean of the councils' values**: 5,732 of 5,784 match exactly, and
  52 more match total numerator over total denominator. So our median differs whenever the group's values are skewed.
  Its family numerator and denominator are means too, not totals: C&L01 2010-11, Urban: the eight councils' numerators
  total 69,159 and the LGBF's family numerator is 8,644.875 (69,159 ÷ 8); its family figure 3.4775 is the mean of the
  eight values, while total numerator over total denominator gives 3.93. All 5,784 family figures are the mean of values.
- **Scotland:** a national figure, not an average of councils: mostly total numerator over total denominator (519 of 1,445
  exactly once each indicator's own factor is applied, 122 more within 1%);
  only 81 are the mean or median; 292 more are within 2% of one of them; 399 match nothing. Those come from the source's
  own national figure (surveys, national totals, emissions), or from years where some councils have no figure
  (C&L03 has 26 to 28 councils, but the Scotland figure covers everyone).
- Rebuilding from numerators and denominators can't be exact: the published ones are often rounded into thousands. The
  report repo's README says the same ("These truncations do not provide valid data to create averages or to verify that
  the value is equal to the numerator divided by the denominator").
- The report repo also kept the LGBF's own Scotland rows apart ("Scottish Values"), and worked out its own averages.
The indicator page still shows the LGBF's figure as "Published average", beside our mean and median.
