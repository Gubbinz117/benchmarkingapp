# 8. DESNZ: local greenhouse gas emissions

Studied 2026-12-21. **Verdict: easy and exact. Build early.** Both climate indicators match every council in every year.

## Where
- Department for Energy Security and Net Zero, on GOV.UK, once a year in late June:
  [2005 to 2024](https://www.gov.uk/government/statistics/uk-local-authority-and-regional-greenhouse-gas-emissions-statistics-2005-to-2024)
  (published 25 June 2026). Open Government Licence.
- Each year is a new page, so find it through GOV.UK's content API (`/api/content/government/statistics/<page>`), which
  lists the files with their sizes. File addresses carry a random id.
- Files: an Excel workbook (26 MB, all tables), a long CSV of the same (87 MB), technical report and summaries.

## Proof
| Indicator | Table and column | Match |
|---|---|---|
| CLIM01 per person, area wide | `1_2` (territorial CO2), `Per Capita Emissions (t CO2e)` | 32 of 32, every year 2010 to 2024 |
| CLIM02 per person, within the council's influence | `2_1` (within the scope of local authorities), same column | 32 of 32, every year 2010 to 2024 |

- **Calendar year 2024 is the LGBF's 2024-25.**
- **Each release revises every year back to 2005**, and the LGBF takes the whole series again from the latest release.
  So reload the source series each June and record the changes as amendments. The LGBF's figures stay as published; differences become mismatch notes.
- Per person uses DESNZ's own population column, in the same table. Don't divide by ours.
- The area-wide figure includes land use and forestry, which can be negative. That's why CLIM02 can be higher than CLIM01.

## What it adds
- Emissions by sector: industry, commercial, public sector, homes, transport, agriculture, waste, land use. Each in kt.
- All greenhouse gases (`1_1`) as well as CO2, emissions per km², and methane and nitrous oxide (`1_3`, `1_4`).
- Every UK council, for comparison beyond Scotland.

## Watch out for
- **Table `5_1` names farms and their operators**, some of them people. Leave it out of silver; it isn't needed. Under the
  user's rule for public data, the file can be kept whole in bronze.
- Headers are on row 5. Councils carry `S12` codes: match on those.
- The CSV is long and large. The workbook's three tables are enough.

## Bronze and silver
- Bronze: the workbook each June, about 26 MB a year. 
- Silver: `Emissions`: council code, calendar year, LGBF year, scope (territorial, within influence), gas, sector, kt, plus the
  population and area DESNZ used. Scottish councils only at first: about 32 × 20 years × 3 tables × 50 columns, roughly
  100,000 rows.
- Check (rebuild and compare) CLIM01 and CLIM02 after each load. Mismatches become notes; the LGBF's figures are never changed.

## Size and effort
About 26 MB a year, replaced each year, so only the latest needs its rows. Effort: small.

## Open questions
- None for the user.
