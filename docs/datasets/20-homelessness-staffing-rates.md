# 20. Homelessness, council staff and non-domestic rates

Studied and built 2026-12-23 (packs `hl` 1, `pse` 1 and `ndr` 1, engine 13, not released). Chosen from the review of
what every council publishes alike (2026-12-23): councils' own open data portals are too patchy to compare (14 of 32
have one, on three platforms), so the national collections are the way in. These three came first. None is behind an
LGBF indicator, so they have no rebuilds: they sit beside the LGBF's figures on the council page.
All three are the Scottish Government's, under the Open Government Licence, and shared with the rest (`share`).

## Homelessness in Scotland (`hl`, Housing Services)
- **Where:** the [full statistical time series](https://www.gov.scot/publications/homelessness-in-scotland-full-statistical-time-series/)
  (`hl_series`, about 8 MB, replaced each year, its link titled "... full statistical time series up to 2025-26"), and
  each year's own [main tables](https://www.gov.scot/publications/homelessness-in-scotland-2025-26/) (`hl_tables_<year>`,
  from 2022-23; earlier years' pages aren't at the same address). Yearly in the autumn, plus half-yearly updates (not read).
- **Read from the time series (years across, from 2002-03 where it goes back):** applications, rough sleeping the night
  before and in the last three months, live cases and households, children and households with children in temporary
  accommodation on 31 March (the year that ends then), assessed as homeless, people, adults and children in those
  households, re-assessed within a year, with a support need, days to assessment, days in temporary accommodation and
  closed cases there (from 2017-18), offers refused (from 2018-19), closed cases, days to closure and referrals: 22 tables.
- **Read from each year's own tables (breakdowns for that year only, so a year a file):** assessment decisions, rates
  per 10,000 households, local connection, temporary accommodation by type (households, with children, children), entering
  and leaving it, placements, placements per closed case, time spent (closed and open cases, all, with and without
  children), days by household type and by type of accommodation, outcomes and housing support: 21 tables.
- **Table numbers change every year** (Table 27 in 2022-23 is Table 28 now), so each table is found by its heading's
  words, `Table {n}: <words>` (engine 13), never its number or sheet.
- Not read: tables for Scotland only (reasons, property types, support needs by type, household types, outcomes over
  time), the shares that only divide figures read here (the b tables), the quarterly tables 47 and 48 (unsuitable
  accommodation breaches and households not offered accommodation, from April 2023; not every council, and their
  quarters are written "2023-24 Apr-Jun"), the equalities, refugee and Ukrainian tables.
- Counts in the tables marked so are rounded to the nearest 5; "<4" in a few household tables is a mark, not a figure.

## Public sector employment by organisation (`pse`, Corporate Services)
- **Where:** [the by-organisation collection](https://www.gov.scot/collections/public-sector-employment-by-organisation-statistics/),
  a release a quarter since 2026 ("... employment by organisation for 2nd Quarter 2026"), saved as `pse_<YYYYMM>` by
  `Quarterly` from March 2026. Each repeats every quarter since 2019 Q1, so only the newest is read. An earlier one-off
  release (2019 Q1 to 2025 Q3) isn't needed. The main quarterly publication has no council figures any more.
- **Read:** headcount and full-time equivalent for every devolved public body, a quarter at a time. Councils join the
  rest; valuation boards, transport partnerships, COSLA, colleges, health boards and the other bodies are kept as their
  own areas. Rounded to 5; "[low]" (under 5), "[c]" and "[x]" are marks.
- Joint Staffing Watch (staff by service) was the hope; by organisation is what is published as data. Staff by service
  would need the joint staffing watch's own returns, not published as tables.

## Non-domestic rates income (`ndr`, Economic Development)
- **Where:** [Non-domestic rates income statistics](https://www.gov.scot/publications/non-domestic-rates-income-statistics/),
  one workbook replaced with each update (link title "Non-domestic rates income: excel table"), twice a year.
- **Read:** Table 2, each council's outturn from 2009-10 (gross amount payable, mandatory and discretionary reliefs, other
  deductions, prior year adjustments, income before retentions, retentions, contributable amount, local reliefs), and
  Table 4, every relief by council (43 columns, from small business bonus to green freeports). Both found by their
  headings: tables were renumbered in December 2025.
- Years marked "[n]" ("2025-2026 [n]") are provisional, from notified returns: the figures carry `n` (engine 13).
  "[a]" a relief not available that year, "[b]" to "[e]" other gaps, kept as marks.
- Not read: Table 1 (Scotland's estimates through the year), Table 3 (reliefs for Scotland) and Table 5 (the rates).
- Whole pounds in the hundreds of millions: the council page shows them in £ millions.

## Checks
`check_packs` on the saved files: 0 faults, no unknown names, for all 46 tables. Spot checks against the workbooks:
Scotland's households in temporary accommodation on 31 March 2026, 19,004 (19,005 by type, rounded); Fife's staff in
2026 Q2, 18,570 headcount and 15,705 full-time equivalent; Fife's gross rates payable in 2025-26, £225,668,759.

## Size
Homelessness about 30 MB a year (four yearly files and the series), staffing 60 KB a quarter, rates 0.3 MB an update.
