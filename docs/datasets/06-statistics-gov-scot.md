# 6. statistics.gov.scot, now data.gov.scot, and population

Studied 2026-12-21. **Verdict: statistics.gov.scot is gone. Take population from National Records of Scotland (NRS),
which matches the LGBF exactly, and use data.gov.scot only for the odd dataset found nowhere else.**

## What changed
- **statistics.gov.scot has been retired.** Every address, the SPARQL endpoint included, redirects to the home page of
  [data.gov.scot](https://data.gov.scot/), a beta service ("data.gov.scot has replaced statistics.gov.scot").
  Anything planned around SPARQL is void, and `DATA_SOURCES.md` is out of date on this.
- data.gov.scot is **CKAN** at `https://api.data.gov.scot/api/3/action/`, the same kind of API as Spatial Hub and PHS,
  so the app's reader fits. 291 datasets, Open Government Licence, files at `https://api.data.gov.scot/resource/<id>/download`.
- **Its query API isn't reliable yet:** `datastore_search` ignored the filters given (every query returned all 637,527 rows),
  and `datastore_search_sql` is refused. Download whole files instead.
- **Much of it is old:** population stops at 2022, while the LGBF already uses 2025. Household estimates reach 2024, but in
  a 208 MB file of every small area.

## Population: NRS, checked
NRS publishes one workbook a year: [mid-2025](https://www.nrscotland.gov.uk/publications/mid-2025-population-estimates/),
[mid-2024](https://www.nrscotland.gov.uk/publications/mid-2024-population-estimates/). `Table 1` has persons, males and
females by single year of age, 0 to 89, then "90 and over", for Scotland, councils and health boards. About 150 KB.

| LGBF denominator | From | Match, 2025-26 |
|---|---|---|
| MYE population (ECON06, C&L04 and 8 more) | Mid-2025 `Table 1`, all ages | 32 of 32 |
| Working age (ECON12a) | Ages 16 to 64 | 32 of 32 |
| 16 to 24 (ECON12b) | Ages 16 to 24 | 32 of 32 |
| 75 and over (SW08) | Ages 75 to "90 and over" | No: Stirling 9,899 here, 9,641 in the LGBF |

- **Each LGBF year uses the latest estimate for that mid-year, revised ones included.** 2024-25 uses the *revised* mid-2024
  figure (Stirling 94,620), which is only in the mid-2025 workbook's `Table 2` (population at the start of the year), not the
  original mid-2024 one (94,210). So the source's own revisions replace its earlier figures in silver (old ones kept as amendments); the LGBF's figures are untouched.
- Revised totals are by council only, not by age. SW08 probably uses a revised or earlier age breakdown. Check with
  NRS's time series before relying on it.
- **Health boards share names with councils** (Highland, Fife). Match on the `S12` code or the area type, never the name.
  This tripped the first test.

## Dwellings: not this source
CORP04 divides by dwellings, but NRS household estimates match no council in any year (0 to 1 of 32). Not chargeable
dwellings either (see [17](17-planning-council-tax.md)): keep the LGBF's own figures.

## Useful on data.gov.scot
Found while looking, for later studies: `generation_and_management_of_household_waste` (might fill SEPA's missing years),
`council_tax_collection_rates` (17), `local_authority_services_and_performance___scottish_household_survey` (18),
`educational_attainment_of_school_leavers` (11), `household_estimates`, `dwellings_by_council_tax_band...`.
Check each one's last year before using it.

## Bronze and silver
- Bronze: each NRS workbook, found from its publication page (the address carries a random folder). Checked monthly; a new
  one comes each summer, with revisions to the year before.
- Silver: `Population`: council code, mid-year, sex, age, people, and which release it came from. About 32 × 3 × 91 rows a
  year. Age bands such as 16 to 64 are built from it.
- Check (rebuild and compare) the population denominators after each load. Mismatches become notes; the LGBF's figures are never changed.

## Size and effort
Under 1 MB a year. Effort: small. The engine needs one rule for "revised figures in another table".

## Open questions
- Where SW08's 75+ population comes from.

## As built (2026-12-22, NRS pack 1, engine 9, not released)
- **One file:** NRS's "Mid Year Population Estimates Time Series Data" workbook, found by its link's title on the
  [time series page](https://www.nrscotland.gov.uk/publications/population-estimates-time-series-data/). It holds every
  year since 1981 as NRS has revised it, and is reissued each summer with the new year, so the yearly workbooks aren't needed.
- **NRS refuses Python's own User-Agent** (403), so the downloader now sends a plain one of its own,
  `open-data-fetcher/1.0`, for every source. Every source's site was checked with it.
- **Tables:** `nrs.population` (Table 1: every council and Scotland by sex and single year of age, 1981 to 2025, 409,860
  values), `nrs.health_boards` (Table 2), `nrs.scotland_since_1855` (Table 4) and `nrs.scotland_by_age_band` (Table 5,
  since 1911). Table 3 repeats Tables 1 and 2's totals, so isn't read. Engine 9 reads years before 1900.
- **Checks:** the LGBF's denominators for C&L04, CLIM03, CLIM04, CLIM05, ECON05, ECON06, ENV03a, ENV05, ENV05a, ENV05b
  (all ages), ECON12a (16 to 64) and ECON12b (16 to 24): **5,096 compared, all exact.** Mid-2025 is 2025-26.
- **SW08 isn't checked:** its people aged 75 and over are no year of NRS's estimates as revised (Stirling 2024-25: 9,471,
  between mid-2023's 9,355 and mid-2024's 9,724). Probably PHS's own or earlier figures (`to-review.md`).
