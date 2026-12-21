# 15. Public Health Scotland: core suite of integration indicators

Studied 2026-12-21. **Verdict: easy and exact. Build with dataset 1 (PHS).** SW06 matches every council in every year.

## Where
- [Core suite of integration indicators](https://publichealthscotland.scot/publications/core-suite-of-integration-indicators),
  each July (latest 7 July 2026). One workbook, about 1 MB: `/media/<number>/core_suite_integration_indicators_july2026.xlsx`.
  Not on the PHS open data portal, so find it from the release page; the media number and file name change each year.
- The `Data` sheet is long and tidy: `Year`, `Partnership`, `Indicator` (`NI1` to `NI20`), `Numerator`, `Denominator`, `Rate`.

## Proof
| Indicator | From | Match |
|---|---|---|
| SW06 readmissions within 28 days per 1,000 discharges | `Data`, `NI14`, `Rate` | 32 of 32, every year 2020-21 to 2025-26 |

- **Years:** financial years `2020/21` to `2024/25`, then the latest is a **calendar year** (`2025`), which the LGBF files as
  `2025-26`. When the next release turns `2025` into `2025/26`, the figure will change: record it as an amendment.
- **Clackmannanshire and Stirling is one partnership.** The file gives the joint figure under `Clackmannanshire`,
  `Stirling` and `Clackmannanshire and Stirling`, and the LGBF uses the joint figure for both councils. Say so on their pages.
- `Western Isles` and `Edinburgh` are its names for Na h-Eileanan Siar and City of Edinburgh.

## What it adds
All 20 national integration indicators by partnership: emergency admissions and bed days, falls, last six months of life
at home or in the community, delayed discharge bed days, and the survey indicators.

## Watch out for
- The `Lookup` column joins year, indicator and area (`2025NI14Stirling`). Ignore it; use the separate columns.
- `#N/A` appears in the summary sheets. Read only `Data` and `DATA_NI20`.

## Bronze and silver
- Bronze: the workbook each July.
- Silver: `IntegrationIndicator`: partnership, councils covered, period, period type (financial or calendar), indicator,
  numerator, denominator, rate.

## Size and effort
1 MB a year. Effort: small.
