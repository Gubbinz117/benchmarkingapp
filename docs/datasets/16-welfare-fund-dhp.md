# 16. Scottish Welfare Fund and Discretionary Housing Payments

Studied 2026-12-21. **Verdict: worth building. Spending indicators exact; processing times close.**

## Where
- [Scottish Welfare Fund statistics](https://www.gov.scot/publications/scottish-welfare-fund-statistics-update-to-31-march-2026/),
  **quarterly** (pages named `...-update-to-30-june-2025`, `-30-september-2025`, `-31-december-2025`, `-31-march-2026`).
  One workbook each, about 4 MB, 70-plus tables, councils as columns.
- [Discretionary Housing Payments in Scotland](https://www.gov.scot/publications/discretionary-housing-payments-in-scotland-1-april-2025-to-31-march-2026/),
  yearly in May, plus part-year updates. One workbook, small.

## Proof
| Indicator | From | Match |
|---|---|---|
| CORP11 Welfare Fund budget spent | `T40` budgets: `Spent` ÷ `Allocated + underspend` | All 32, every year 2013-14 to 2025-26 |
| CORP12 DHP funding spent | DHP `Table 4`: `Total award value spent` ÷ `Total estimated funding` | 32 of 32, 2025-26 |
| CORP09 crisis grants decided within one working day | `T18`, same day + one working day ÷ all, **added up over the four quarterly files** | 29 of 32 to two decimals |
| CORP10 community care grants within 15 days | `T15`, up to 15 days ÷ all, four quarters added | 23 of 32 to two decimals |

- The council processing tables cover **only the latest quarter**, so a year needs all four files. Counts are rounded to 5,
  and councils revise earlier quarters, so our sums differ a little from the LGBF's (Stirling's crisis grants: 3,875 of
  3,950 here, 3,895 of 3,965 in the LGBF). Record mismatch notes; the LGBF's figure stays.
- DHP and `T40` hold one year (DHP) or the whole series (`T40`).

## Watch out for
- `Orkney` (not Orkney Islands) in the Welfare Fund tables; `Argyll & Bute`, `Dumfries & Galloway`.
- Headers carry notes inside the cell (`Scotland\n[note 1]`). Find councils by name across the header row.
- Many tables have a "latest quarter" version and a time series; rules must pick the series where it exists.

## What it adds
Applications, awards, reasons, repeat applications, reviews and spending by council and quarter (monthly for spending);
DHP awards by reason (bedroom tax, benefit cap, other).

## Bronze and silver
- Bronze: four Welfare Fund workbooks and one DHP workbook a year, about 17 MB.
- Silver: `WelfareFund`: council, period (month, quarter or year), measure, value. `HousingPayments`: council, year, measure, value.

## As built (2026-12-22, pack `swf` 1, engine 11, not released)
- `swf` and `dhp`: `Quarterly` reads the social security statistics collection page, takes each release by its link
  title ("update to 30 June 2025", "annual update 2023-24", "1 April 2025 to 31 March 2026") and saves its one
  spreadsheet titled with "tables" (or "data", 2017-18's housing payments) as `swf_<YYYYMM>`, the month the quarter
  ends: 34 Welfare Fund releases from March 2018, nine housing payments years from 2017-18. Old quarters' pages are
  opened again only for the newest four.
- From the newest release (`family: newest`): applications, awards, the share awarded, monthly spending, repeat
  applications and awards (each from April 2022, where the newest release starts), and budgets since 2013-14.
- From each quarter's own release (`family: each`): Community Care Grant and Crisis Grant decision times (from 2018;
  `earlier` reads the councils-as-rows layout to December 2021) and applications by reason (from 2022 or 2024).
- Housing payments: Table 2 (applications to average award) and Table 4 (funding and spending), each year from its
  own release; councils as rows to 2021-22, as columns since.
- **CORP11 = budgets spent ÷ allocated + underspend**: 383 of 416 match; the other 33 match the release the LGBF used.
- **CORP12 = spent ÷ total estimated funding**: 256 of 288; 2021-22 differs slightly for every council.
- **CORP09, CORP10**: four quarters added up; 196 of 249 and 209 of 252 match, all years to 2020-21.
- Not read yet: the Scotland-only tables (items, payment methods, SIMD, household types, rejections, the quarterly
  reasons and times), the summary and review tables by council (two or four sub-tables per sheet, numbered
  differently in each edition), the series before April 2022 (older releases, other layouts), the yearly totals
  (sums of the quarters), and housing payments' Tables 1 (funding streams change yearly), 3 (cumulative monthly
  spending) and 5 (management information, two-line headings).

## Size and effort
17 MB a year. Effort: small to medium (four files a year for processing times).

## Open questions
- None for the user.
