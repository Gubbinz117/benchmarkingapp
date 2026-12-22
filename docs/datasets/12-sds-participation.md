# 12. Skills Development Scotland: Annual Participation Measure

Studied 2026-12-21. **Verdict: easy and exact. Build early.** CHN21 matches every council in every year from one file.

## Where
- [Annual Participation Measure](https://www.skillsdevelopmentscotland.co.uk/publications-statistics/statistics/annual-participation-measure),
  once a year (the 2026 release was 3 November 2026, after a delay from August). Supplementary tables workbook, about 2 MB.
- The file address carries a random folder (`/media/zs1ltt2z/...`), so find it from the page. Older years are PDFs only,
  but **each workbook has the whole series from 2016**.
- SDS has corrected tables after release before (Table 1.9 in 2026), so expect reissues.

## Proof
| Indicator | Table | Match |
|---|---|---|
| CHN21 participation, 16 to 19 | `Table 1.7a`, `Participating (16-19)` percent | 32 of 32, every year 2015-16 to 2025-26 |

- **The measure's year is the LGBF year it ends:** the 2026 measure is `2025-26`.
- Each new workbook repeats the earlier years, so compare them each time for revisions.
- Councils carry `S12` codes (`Council Area 2019 Code`).

## What it adds
Participation by age (16, 17, 18, 19), by status (education, employment, other, unemployed seeking or not), by SIMD,
sex, ethnicity, disability and care experience, and by ward (`Table 1.15`). Counts are given (`Table 1.7`), so percentages
can be rebuilt.

## Watch out for
- Row 1 of each sheet is a banner, not a title. The header row starts with `Year`.
- Suppressed cells are `*`.

## Bronze and silver
- Bronze: the workbook each November, about 2 MB.
- Silver: `Participation`: council code, year, age, group, status, count, cohort.

## Size and effort
2 MB a year. Effort: small.

## As built (2026-12-22, SDS pack 1, engine 11, not released)
- `sds_participation`: `Linked(..., years=2)` finds "Annual Participation Measure {year} (Supplementary Tables)" for
  this year or the two before, on SDS's page. Each release is kept as a new version (revisions).
- Eight tables, 32 councils, 2016 to 2026 (the source's own year; LGBF year = the year it ends): `age` and `age_counts`
  (Tables 1.7a and 1.7), `sex` and `sex_counts` (1.8a, 1.8), `ethnicity` (1.9), `disability` (1.10), `deprivation` and
  `deprivation_counts` (1.11a, 1.11). Breakdowns: the group (age, sex...) and the status. About 70,600 figures.
  The groups come from the line above the header, so the pack names each column by its name and repeat (`occurrence`).
- **CHN21** = `age`, 16 to 19, Participating, ÷ 100: 352 of 352, every year 2015-16 to 2025-26.
- Not read yet: the Scotland-wide tables (1.1 to 1.6, 1.12) and wards, intermediate zones, constituencies and health
  boards (1.13 to 1.16).

