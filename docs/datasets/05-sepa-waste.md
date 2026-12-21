# 5. SEPA: household waste

Studied 2026-12-21. **Verdict: worth building, small.** ENV06 is recycled tonnes divided by generated tonnes, and matches exactly
in most years. Adds tonnes by route, material and carbon. Files are one Excel workbook a year.

## Where
- SEPA's site moved to `sepa.org.uk/data/...`, and the old waste pages now give "page not found". The list is at
  [Household waste official statistics](https://www.sepa.org.uk/data/waste-data-reporting/household-waste-official-statistics/):
  one workbook per calendar year, 2011 to 2025, 27 KB to 150 KB each. **2020, 2023 and 2024 have no workbook** there.
- Interactive reports on [data.gov.scot](https://shiny.data.gov.scot/sepa/waste/household.html) (2024) and its archive
  (2023), with the figures only inside the charts' code. Usable for those years only as a last resort.
- Open Government Licence (stated on the interactive report). Calendar years: **2024 is the LGBF's 2024-25.**

## Layout
- 2011 to 2013: one sheet, one row per council.
- 2014 on: `Table 1` (2025: `Table 1A`), then tables by material, route and carbon. Council name, generated,
  recycled and their percentage, other diversion, landfill, carbon. Column names change slightly each year
  (`Recycled  (tonnes)` with two spaces in 2021). 2025 adds last year's rate beside this year's.

## Proof
Recycled ÷ generated, against the LGBF for every council:

| Year | Match |
|---|---|
| 2012 | 32 of 32 |
| 2017 | 31 of 32 (South Ayrshire 55.2% here, 52.5% in the LGBF) |
| 2019 | 32 of 32 |
| 2021 | 20 of 32: tonnes are rounded to whole numbers, and some differ by over a point (Aberdeen 45.4% against 46.8%) |
| 2024 | 32 of 32 (from the interactive report) |
| 2025 | 32 of 32 |

2014 changed the definition of recycling, which the LGBF notes as a break. Mark it as one.
**Unexplained:** South Ayrshire 2017 and 2021. SEPA may have revised them later; ask, or compare with a newer
file if one appears.

## What it adds
- Tonnes per person and per home, landfill, other diversion, carbon impact.
- Waste by material and how it was managed, for each council.
- Context for ENV01a and ENV02a (collection and disposal costs): cost per tonne, with the LFR.

## Watch out for
- Files are found from the page's links, which have random folders (`/media/bojd55sd/...`).
- **The missing years** need the interactive reports or a request to SEPA. 2020's data was hit by SEPA's cyber attack.
- Councils are written in full (`Na h-Eileanan Siar`, `City of Edinburgh`), some with notes or footnote marks.
- Rows for Scotland and notes sit below the councils.

## Bronze and silver
- Bronze: each workbook as published, checked weekly. New years come out around October.
- Silver: `HouseholdWaste`: council, calendar year, LGBF year, measure (generated, recycled, other diversion, landfilled,
  carbon), tonnes. `WasteByMaterial` from the later tables once a rule pack covers them.
- Check (rebuild and compare) ENV06 after each load. Mismatches become notes; the LGBF's figures are never changed.

## Size and effort
Under 2 MB for all years. Effort: small, but each year's tables need a rule pack entry.

## Open questions
- Should the missing years come from the charts' embedded figures, or from SEPA on request?
