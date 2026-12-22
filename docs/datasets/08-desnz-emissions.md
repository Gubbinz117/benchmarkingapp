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

## As built (2026-12-22, DESNZ pack 1, engine 11, not released)
- `public.GovUk` finds the newest year's page (`...-2005-to-<year>`) through GOV.UK's content API and its Excel file by
  title, on GOV.UK's file host only. The single key `desnz_emissions` gets each June's workbook as a new version, so
  earlier releases are kept. GOV.UK answers "not modified", so the daily check costs three small requests.
- Five tables from sheets 1_1 to 1_4 and 2_1, Scotland's 32 councils and Scotland ("Scotland Total", which has no code)
  only, every year since 2005: 140,000 figures, 13 s and 353 MB to build. Each column is a `sector` value ("Industry:
  gas", "All sectors" the total); population, per person, area and per km² are measures of their own.
- Other countries' councils and table 5.1 (operators) stay in the saved workbook, unread. Reading every UK council would
  be 1.5 million figures: a table per country would be needed (memory).
- Checks: CLIM01 (carbon dioxide per person) and CLIM02 (within influence per person) match 32 of 32 in every year from
  2010-11 to 2024-25.
- DESNZ tables have no family groups (those are the LGBF's, per indicator), so their cards compare with Scotland's median
  and chosen councils and groups.

