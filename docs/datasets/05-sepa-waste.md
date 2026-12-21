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

## As built (2026-12-21, pack 1, engine 8, not released)
- **Files.** `bronze/public.py`'s `Yearly` finds each "Household Waste data tables <year>" link on SEPA's page and saves
  each year as its own file, `sepa_waste_<year>`: a new year is saved as soon as it appears, and read once a new pack
  lists it (its columns change name every year: "2025 Recycled (%)"). Twelve years: 2011 to 2019, 2021, 2022, 2025.
  Also `sepa_materials`: SEPA's open data CSV on data.gov.scot (fixed address, named `household-waste.csv` as the
  address ends in `/download`).
- **Tables** (19, 5,478 values from the workbooks and 29,524 from the CSV):
  - `sepa.household`: Table 1 of every year: generated, recycled, other diversion, landfilled, carbon (2017 to 2022), and
    2014's old-method figures. The year comes from the file's title (`period_of_file`).
  - `sepa.rate_a_year_later`: last year's rate as the next tables give it. Until 2019 it's a second column with the same
    name as this year's (`occurrence: 2`); from 2021 it's named by its year. **The only council figures for 2024.**
  - `sepa.per_person` (2017 on), `sepa.revisions` (2017 and 2020 as first published and revised, two-line headers:
    **2020's only council figures**), `sepa.carbon_revisions`, `sepa.method_change` (2022, new and old method).
  - `sepa.materials`: every council's waste by category and route, 2011 to 2021: SEPA stopped updating it.
  - `sepa.scotland_*`: Scotland's series from the latest tables, 2011 to 2025 with every year (years as columns:
    `periods_across`), and carbon to 2022 from the 2022 tables.
- **ENV06 rebuild:** recycled over generated, calendar year 2025 = LGBF 2025-26. **The newest SEPA figure wins** (the rate
  a year later, then revised, then the year's own tables, then as first published): 442 of 448 council-years match. Of the
  other six, four are explained by `older_match`: for 2020 the LGBF kept SEPA's first published rate (Angus 57.9%, not
  the revised 57.95%). Two are unexplained (`to-review.md`).
- **Not read:** the commentary and quality reports (Word and PDF). 2023 has no council figures anywhere public that we can
  fetch.

## The Discover data tool (looked at 2026-12-21)
SEPA's "Household Waste Discover Data" tool (`informatics.sepa.org.uk/HouseholdWaste/`, linked from environment.gov.scot)
is a TIBCO Spotfire dashboard. It's updated each October (October 2025: data to 2024) and has council figures the
workbooks lack (2023, and by material after 2021). Its Excel export is a button inside a live Spotfire session: there's no
file with an address, and no public interface. Driving it with a browser would break whenever the dashboard changes, and
wouldn't fit the rule that a file is found by its title or address, never guessed. Options: a person exports it and adds
the file by hand, or ask SEPA for the data or an interface.
