# 10. Child poverty (DWP)

Studied 2026-12-21. **Verdict: easy and exact from 2023-24, with no Stat-Xplore key.** Earlier years come from a
different, unofficial method: they can't be checked, so note the break.

## Where
- DWP's [Children in low income families: local area statistics](https://www.gov.uk/government/collections/children-in-low-income-families-local-area-statistics),
  each March (latest 26 March 2026, next spring 2027). One ODS file, about 3 MB:
  [2022 to 2025](https://www.gov.uk/government/statistics/children-in-low-income-families-local-area-statistics-2022-to-2025).
  Find it through GOV.UK's content API, as for DESNZ ([08](08-desnz-emissions.md)): the page name carries the year range.
- **No key needed.** Stat-Xplore has the same counts plus ages 16 to 19 and absolute low income; the key is only for
  those extras.

## Proof
| Indicator | From | Match |
|---|---|---|
| CHN24 children in poverty after housing costs | `2_AHC_Relative_LA`, percentage columns, FYE 2024 and FYE 2025 | 32 of 32 in 2023-24 and 2024-25 |

- **Financial year ending 2025 is the LGBF's `2024-25`.** Councils have `S12` codes.
- **Break in 2023-24:** these are the first official after-housing-costs figures for councils, and only two years exist.
  Up to 2022-23 the LGBF used End Child Poverty's estimates (Loughborough University), which run much higher (Stirling
  20.8% in 2022-23, 11.2% in 2023-24 here). Mark the break; never draw the two as one trend.
- Before-housing-costs figures run back further (`7_BHC_Relative_LA`), for anyone wanting a longer official trend.

## What it adds
Relative and absolute low income, before and after housing costs, by council, Westminster constituency and **ward**.

## Watch out for
- ODS again, with percentages as fractions. Each new file may drop its oldest year, so keep every file.
- Values for a year are revised in the next release; record them as amendments.

## Bronze and silver
- Bronze: the ODS each March, about 3 MB.
- Silver: `LowIncomeChildren`: area code, area type (council, ward, constituency), year, measure (relative or absolute,
  before or after housing costs), children, percent.

## Size and effort
3 MB a year. Effort: small.

## Open questions
- None. The Stat-Xplore key is now optional.

## As built (2026-12-22, DWP pack 1, engine 11, not released)
- `public.GovUkLatest` reads the GOV.UK collection's "Latest release" group, so the newest release is found whatever its
  page is named (the March 2026 one is "2022 to 2025", the one before "2014 to 2024"). `dwp_children` keeps each
  March's file as a new version. `dwp_children_2015_2024` (`GovUkFile`) is the March 2025 release, kept because the
  newest starts again at FYE 2022.
- Five tables, Scotland's 32 councils (UK files): `after_housing_costs` (FYE 2024 and 2025), `before_housing_costs`
  and `before_housing_costs_absolute` (FYE 2022 to 2025), and `relative_2015_2024` and `absolute_2015_2024` (FYE 2015
  to 2024, the earlier release). Each has the share (published as a fraction: unit `fraction`, shown as %) and the
  count. 1,920 figures.
- Engine 11 reads "Number of children FYE 2024" and "Percentage of children FYE 2024 (%)" as two measures' years.
- **CHN24** matches 32 of 32 in 2023-24 and 2024-25. Earlier years were End Child Poverty's estimates: not checked.
- Not read yet: wards and Westminster constituencies (no council to show them under yet), regions.

