# 11. School statistics (Scottish Government)

Studied 2026-12-21. **Verdict: worth building. 15 of 17 indicators rebuild exactly from public workbooks.** The tariff
scores (CHN12a to f) aren't published. The workbooks are the clearest case yet for
[unannounced changes](rule-packs.md#unannounced-changes): reissued files with new names, and labels that change case.

## Where
Five yearly publications on gov.scot, each with a supplementary tables workbook (0.5 to 4 MB, Open Government Licence).
Each publication's `/documents/` page lists the workbook; the file address carries a random folder and a free-text name.

| Publication | Out | Indicators | Table | Match |
|---|---|---|---|---|
| [Attainment and initial leaver destinations](https://www.gov.scot/publications/summary-statistics-for-attainment-and-initial-leaver-destinations-no-8-2026-edition/) | February | CHN04, CHN05 | `S2.2a` counts, SIMD `Total`, 5+ at level 5 or 6 ÷ leavers (also `Table_8`) | 32 of 32, 2016-17 to 2024-25 |
| | | CHN06, CHN07 | `S2.2a`, SIMD `0-20% (Most Deprived)` | All the LGBF has (26 to 29), 2016-17 to 2024-25 |
| | | CHN11 | `L2.1`, `Positive Destination` | All the LGBF has, 2011-12 to 2024-25 |
| [Curriculum for Excellence levels](https://www.gov.scot/publications/achievement-of-curriculum-for-excellence-cfe-levels-2025-26/) | December | CHN13a, CHN13b | `Table 10`, `P1, P4 and P7 combined`, Literacy or Numeracy | 32 of 32, every year 2018-19 to 2025-26 |
| | | CHN14a, CHN14b | `Table 11`: quintile 5 − quintile 1, percentage points | All the LGBF has (28 to 29), every year |
| [Attendance and absence](https://www.gov.scot/publications/school-attendance-and-absence-statistics/) | December | CHN19a | `Table 2.4a`, all sectors | 32 of 32, 2010-11 to 2025-26 |
| [Exclusions](https://www.gov.scot/publications/school-exclusion-statistics/) | December | CHN20a | `Table 2.1b`, rate per 1,000 pupils | 32 of 32 in 2024-25; older years rounded by the LGBF |
| [Education outcomes for looked after children](https://www.gov.scot/publications/education-outcomes-for-looked-after-children-2024-25/) | June | CHN19b | `Table 22`, Total | 32 of 32, 2024-25 |
| | | CHN20b | `Table 23`, case rate | All 28, rounded to a whole number by the LGBF |

- **Years:** the school or leaver year is the LGBF year (leavers of 2024-25 are `2024-25`).
- **CHN04 to CHN07 before 2016-17** came from the older National Qualifications measure, which isn't the same. Keep the
  LGBF's own figures for those years and mark the break.
- **CHN12a to f (tariff scores) aren't public.** They come from the Insight tool, which only schools and councils can
  use. No check is possible; the LGBF's figures stand.
- Exclusions were every two years until 2024-25, and are yearly from 2025-26. The looked-after tables give one year per
  file, so the series needs every year's file.
- Pupil numbers for CHN01 and CHN02 (cost per pupil) come from the pupil census in *Summary statistics for schools*.
  Check them when LFR is built.

## Changes seen in these files alone
Useful test cases for the rule packs:
- **Reissued with new names, mid-year:** `corrected_tables_for_publication_march.xlsx`, `...Corrected 16th December 2026.xlsx`,
  `School exclusions 2022-23 - Corrected 14 April 2025.xlsx`. Each workbook starts with a correction notice sheet.
- **Labels change within one table:** `P1 (Early Level)` and `P1 (Early level)` both appear in ACEL `Table 11`.
- **Several tables on one sheet:** stacked (`Table 2.1a` above `2.1b`) or side by side (`S2.2a` beside `S2.2b`). Rules
  must find each table's own header, not the sheet's first.
- **Notes in headers:** `2019-20 [Note 2]`, `Year [note 9]`. Symbols in cells: `[c]` suppressed, `[w]` not collected (2019-20,
  COVID), `[z]` not applicable, `[low]`, `low`. All mean "no figure", never zero.
- Council names: `Dumfries & Galloway`, `Na h-Eileanan Siar`, `Edinburgh City`, plus `Grant Aided` and `Scotland` rows.
  LA codes such as 390 for Stirling are the old Scottish Government codes, not `S12`.

## What it adds
Attainment by stage, sex, ethnicity, additional support needs and deprivation for each council; every destination type;
persistent absence; exclusion reasons; looked-after children's attainment and destinations. School-level attendance too.

## Bronze and silver
- Bronze: five workbooks a year, about 11 MB, plus each corrected reissue.
- Silver: `Leavers` (council, year, SIMD quintile, measure, count, leavers), `CurriculumLevels` (council, year, stage,
  organiser, SIMD, percent), `Attendance` (council, year, sector, percent), `Exclusions` (council, year, cases, rate),
  `LookedAfterEducation` (council, year, measure, value).
- Check (rebuild and compare) the 15 indicators after each load. Percentages from counts where the counts are given. Mismatches become notes; the LGBF's figures are never changed.

## Size and effort
About 11 MB a year. Effort: medium: five publications and messy layouts, but every number checks out.

## Open questions
- None for the user.
