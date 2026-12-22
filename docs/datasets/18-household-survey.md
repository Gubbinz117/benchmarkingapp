# 18. Scottish Household Survey: satisfaction with services

Studied 2026-12-21. **Verdict: worth building for the four published services. Refuse, street cleaning and parks aren't in
the published tables.**

## Where
Since 2024 the survey's council results come in separate topic publications on gov.scot, each with a workbook (Excel or ODS):
- [Cultural services 2024](https://www.gov.scot/publications/satisfaction-with-local-authority-cultural-services-in-scotland-2024/): libraries, museums, theatres (`9_1` all adults, `9_14` service users).
- [Schools 2024](https://www.gov.scot/publications/scottish-household-survey-satisfaction-with-schools-2024/) (`Table 1`).
- [Health services and sport and leisure 2024](https://www.gov.scot/publications/scottish-household-survey-2024-local-health-services-and-local-authority-sport-and-leisure-facilities/) (sheet `1`).
- [Perceptions of local councils 2024](https://www.gov.scot/publications/scottish-household-survey-perceptions-of-local-councils-2024/): statements about the council.
- The old data.gov.scot dataset stops at 2019. Don't use it.

## The rule
**For each survey year: satisfied ÷ (everyone − "no opinion"), rounded to a whole percent; then the average of the three
latest survey years.** Survey year 2024 (with 2023 and 2022) is the LGBF's `2024-25`. There was no council-level survey for
2020 and 2021, so the three years skip them.

| Indicator | From | Match, 2024-25 | Earlier |
|---|---|---|---|
| C&L05a libraries | `9_1`, `Libraries - Very/fairly satisfied` and `No opinion` | 32 of 32 | 31 to 32 for 2014-15 to 2017-18 |
| C&L05c museums and galleries | `9_1`, same for museums | 32 of 32 | 30 to 32 for 2014-15 to 2017-18 |
| C&L05d sport and leisure | Sport sheet `1` | 28 of 32 | 27 to 29 |
| CHN10 schools | Schools `Table 1` (already excludes no opinion) | 29 of 32 | Unrounded averages matched 24 a year before 2018 |
| C&L05b parks, ENV07a refuse, ENV07b street cleaning | **Not in any published table.** A 2025 FOI answer said these were supplied separately | No public source to check against |

- 2018-19 and 2019-20 don't fit the rule (1 or 2 councils): the LGBF probably shifted its windows around the COVID gap.
  Keep its figures for those two years.
- The LGBF's 2025-26 figures use the 2025 survey, which isn't published by council yet.
- The figures are survey estimates with wide margins for small councils. Show that wherever they're used.

## Watch out for
- Every topic has its own workbook, format, sheet names and labels (`Very/fairly satisfied`, `Satisfied`, `Agree`); labels
  sometimes contain line breaks. Year headings mix `2007/2008` with `2014.0`.
- `[u]` means too few responses; `-` means none. Both mean "no figure".
- Publication dates move: September to December the year after the survey.

## What it adds
Satisfaction by council and year back to 2007, split by sex, age, deprivation, disability and more; views of the council
(high-quality services, good at listening, can influence decisions); health services.

## Bronze and silver
- Bronze: four or five workbooks a year, under 5 MB.
- Silver: `SurveyResult`: council, survey year, topic, question, answer, group, share, base. The three-year averages are
  calculated, not stored.

## Size and effort
Under 5 MB a year. Effort: medium, because each topic has its own layout.

## As built (2026-12-22)
- Pack `shs` 1: 110 tables, every council-level sheet of the 2023 to 2025 topic releases, and the 2025 cultural
  engagement tables (where cultural services' satisfaction moved). Engine 11 `answers` reads them all.
- The rule above holds for 2014-15 to 2017-18 and from 2024-25; other years are noted in `to-review.md`.
- Left out: 2023's Scotland-only "every answer" sheets of views of the council (percentages, and repeated answers).

## Open questions
- None for the user. Parks, refuse and street cleaning could be asked for, as the FOI shows.
