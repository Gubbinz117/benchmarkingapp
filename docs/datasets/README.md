# Dataset strategies

One file for each public source in [DATA_SOURCES.md](../DATA_SOURCES.md), in its priority order.
Each is based on downloading the real files and, where possible, rebuilding the LGBF's own figures
from them. If they match, we know exactly which rows and which rule the LGBF uses.

**Picking this up again:** take the first source below that isn't done, follow "How each is
studied", write its file, update this table, and commit. One source at a time.

| # | Source | Indicators | Status | Result |
|---|---|---|---|---|
| 0 | [Shared lookups](00-lookups.md) | all | Growing as sources are studied | |
| 1 | [PHS open data](01-phs.md) | CHN17, SW08 | **Done** | Matches the LGBF. Small and easy |
| 2 | [LFR spending returns](02-lfr.md) | 21 cost indicators | **Done** | 19 of 21 rebuilt. **Build first of these.** Official rules found; plan for yearly changes |
| 3 | [Care Inspectorate](03-care-inspectorate.md) | CHN18, SW07 | **Done** | Doesn't rebuild either, but lists every service. Holds personal details |
| 4 | [Scottish Housing Regulator](04-housing-regulator.md) | HSN01b-05a | **Done** | 4 of 5 match. Shows corrections the LGBF lacks |
| 5 | [SEPA household waste](05-sepa-waste.md) | ENV06 | **Done** | Matches exactly in most years. Three years lack a file |
| 6 | [statistics.gov.scot](06-statistics-gov-scot.md) | context | **Done** | Retired. Population from NRS matches exactly |
| 7 | [Nomis and ASHE](07-nomis.md) | ECON12a/b, ECON07 | **Done** | All three match exactly |
| 8 | [DESNZ emissions](08-desnz-emissions.md) | CLIM01, CLIM02 | **Done** | Both match exactly, every year |
| 9 | [Ofcom Connected Nations](09-ofcom.md) | ECON08 | **Done** | Matches, but the LGBF changes its rule between years |
| 10 | DWP Stat-Xplore | CHN24 | Waiting for a key | |
| 11 | [School statistics](11-school-statistics.md) | CHN04-07, 11-14, 19-20 | **Done** | 15 of 17 exact; tariff scores aren't public |
| 12 | [SDS participation](12-sds-participation.md) | CHN21 | **Done** | Exact, every year |
| 13 | [Children's social work](13-childrens-social-work.md) | CHN09, 22, 23 | **Done** | CHN09 matches; CHN22 and CHN23 aren't published by council |
| 14 | [Free personal care](14-free-personal-care.md) | SW03a | **Done** | Exact to 2020-21; published counts rounded since |
| 15 | [PHS integration indicators](15-phs-integration.md) | SW06 | **Done** | Exact, every year |
| 16 | [Welfare Fund and DHP](16-welfare-fund-dhp.md) | CORP09-12 | **Done** | Spending exact; processing times close |
| 17 | [Planning and Council Tax](17-planning-council-tax.md) | ECON03, CORP07 | **Done** | Planning exact; collection close (revised since) |
| 18 | [Household survey](18-household-survey.md) | C&L05, CHN10, ENV07 | **Done** | 4 of 7 match; refuse, cleaning and parks aren't published |
| 19 | [Councils' climate reports](19-climate-reports.md) | CLIM03-05 | **Done** | Exact for 6 sampled councils; 32 files a year |

**Order (user's decisions, latest 2026-12-21):** finish every strategy, then [building blocks](../TRANSFORMS.md), then the
[LGBF checks and rule pack](lgbf.md), then the LFR, then the other sources, then the demo.

The LGBF files need the same care: see [the LGBF itself](lgbf.md), the first rule pack.
Sources whose files change each year get their rules from [rule packs](rule-packs.md), released separately from the app.

## How each is studied
1. Find the real download addresses, the licence, how often it changes and whether history is reissued.
2. Download to the scratchpad and profile every column: values, gaps, codes, ages of the series.
3. Rebuild the LGBF figure for every council and year, and compare it with `silver_indicatorvalue`
   (`price_basis='cash'`, `owner_id is null`). Note every mismatch.
4. Write: what it holds, proof, bronze, silver, links to indicators, what people could make, risks,
   size, open questions.

## Decisions that apply to all of them
Proposed, not yet agreed with the user:
- **Bronze** keeps every original, gzipped, and parsed rows only for the latest version (see the
  storage estimate in DATA_SOURCES.md).
- **Silver** tables are tidy: one row per council, period and breakdown, with the council's LGBF
  name and `S12` code, the source's own period, and the LGBF year it belongs to.
- **A check for each source** rebuilds its LGBF indicator after every update and reports
  differences, so a silent change at the publisher shows up.
