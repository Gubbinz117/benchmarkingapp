# 7. Claimants (Nomis) and low pay (ASHE)

Studied 2026-12-21. **Verdict: both easy, both exact. Build early.** Claimant numerators match every council in every year
to 2024-25, and the living wage percentages match every council the LGBF has a figure for.

## Claimants: ECON12a, ECON12b
- **Source:** ONS claimant count on the [Nomis API](https://www.nomisweb.co.uk/api/v01/dataset/NM_162_1.def.sdmx.json),
  dataset `NM_162_1` ("Claimant count by sex and age"). Monthly, Open Government Licence, no key needed for
  queries this size. Last updated 15 December 2026.
- **Query:** `geography=2092957701TYPE432` (Scotland's 32 councils, with `S12` codes), `gender=0`, `measures=20100`,
  `age=0` (16 and over) or `2` (16 to 24), one `date` per month, `.data.csv`.
- **Rule: March of the financial year's end.** 2024-25 is March 2025.

| Indicator | Numerator | Match |
|---|---|---|
| ECON12a | All claimants 16+, March | 32 of 32, every year 2012-13 to 2024-25 |
| ECON12b | Claimants 16 to 24, March | 32 of 32, every year 2012-13 to 2024-25 |

- **2025-26 differs (1 and 9 of 32): Nomis revises the latest months.** Stirling's March 2026 count was 1,440 when the LGBF
  took it, and 1,435 now. So keep each month's first figure and its revisions, as amendments.
- The denominators are NRS population ([06](06-statistics-gov-scot.md)): 16 to 64, and 16 to 24.
- Counts are rounded to 5. Claimants aged 65+ are under 1% and the LGBF doesn't take them away.

## Low pay: ECON07
- **Not on Nomis in this form.** The figure is in the Scottish Government's
  [Annual Survey of Hours and Earnings](https://www.gov.scot/publications/annual-survey-of-hours-and-earnings-2025/) supporting tables:
  `Table_5_7_1`, employees 18+ below the real living wage by council, 2012 onwards. Two tables on one sheet: thousands, then percent.
- **Rule: the survey year the financial year ends in.** 2024-25 is the April 2025 survey.
- **Matches exactly** for every council with a figure, every year 2012-13 to 2024-25 (19 to 29 councils a year).
- Small councils are suppressed (`[c]`), and the LGBF has the same gaps. Show them as "no reliable figure", never zero.
- The latest year is provisional (`[p]`) and the year before revised (`[r]`). The 2026 survey is published as a report only
  so far; its tables come later. The workbook's address carries its date, so find it from the page's documents.
- Workplace-based: where people work, not where they live.

## What it adds
- Claimants by month, sex, age band and **ward**, a year before the LGBF publishes.
- Earnings by council: median pay, hours, gender pay gap, from the other ASHE tables.

## Bronze and silver
- Bronze: the Nomis CSV for each month, saved as fetched, so revisions show. The ASHE workbook each autumn.
- Silver: `Claimants`: council code, month, sex, age band, count. `LowPay`: council, survey year, employees below, percent,
  status (provisional, revised, suppressed).
- Check (rebuild and compare) ECON12a, ECON12b and ECON07 after each load. Mismatches become notes; the LGBF's figures are never changed.

## Size and effort
Tiny: under 1 MB a year. Effort: small. Nomis is the simplest source yet: a fixed address and a CSV.

## Open questions
- None for the user.
