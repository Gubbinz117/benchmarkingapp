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

## Size and effort
17 MB a year. Effort: small to medium (four files a year for processing times).

## Open questions
- None for the user.
