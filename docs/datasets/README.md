# Dataset strategies

One file for each public source in [DATA_SOURCES.md](../DATA_SOURCES.md), in its priority order.
Each is based on downloading the real files and, where possible, rebuilding the LGBF's own figures
from them. If they match, we know exactly which rows and which rule the LGBF uses.

**All 19 studied (2026-12-21).** For a new source, follow "How each is studied", write its file and add a row.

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
| 10 | [Child poverty (DWP)](10-child-poverty.md) | CHN24 | **Done** | Exact from 2023-24; no key needed |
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

## What the studies found, in short
- **Rebuilt exactly from public files** (every council the LGBF has): PHS, population (NRS), claimants, low pay, emissions,
  broadband (with the LGBF's own rule changes), child poverty from 2023-24, 15 school indicators, participation, looked
  after in the community, readmissions, Welfare Fund and DHP spending, planning times, library, museum, sport and school
  satisfaction, council climate reports (sampled), most cost indicators (LFR), housing, household waste.
- **Close, not exact** (rounding or later revisions; mismatch notes): free personal care since 2021-22,
  Welfare Fund processing times, Council Tax collection.
- **Not published, so no check is possible:** tariff scores (CHN12), child protection re-registrations (CHN22), placements
  (CHN23), parks, refuse and street cleaning satisfaction, CORP04's dwellings, CORP08 invoices, CHN18 and SW07 rebuilt.

## What the engine must handle
Gathered from the real files, for [building blocks](../TRANSFORMS.md) and [rule packs](rule-packs.md):
- **Formats:** Excel, **ODS** (planning, child poverty, household survey), CSV, zip, JSON APIs (CKAN, Nomis).
- **Finding things:** headers below notes (row 5 to 15), several tables on one sheet (stacked or side by side), years as
  column headings or as rows above them, wide tables with councils as columns, long tidy tables.
- **Names:** footnote letters and notes in names and headings (`Angus (c-n)`, `[note 9]`), trailing spaces, line breaks,
  changing case, `&` for `and`, `Orkney`, `Edinburgh`, `Western Isles`, old council codes (390), health boards and national
  parks beside councils, one partnership for two councils.
- **No-figure symbols:** `[c]`, `[w]`, `[z]`, `[u]`, `[low]`, `low`, `*`, `-`, `na`, `#N/A`. Never zero.
- **Calculations:** ratios from counts, sums of chosen lines, three-year averages of rounded shares, sums over four
  quarterly files, one year per file versus whole series per file, calendar and financial years mixed in one series.
- **Finding files:** pages whose file names change with every release (`corrected_tables_for_publication_march.xlsx`), one
  file per council (climate reports), GOV.UK's content API, CKAN.
- **Series breaks** to mark: CHN04 to 07 in 2016-17, child poverty in 2023-24, care hours in 2025-26, broadband's rule.

## How each is studied
1. Find the real download addresses, the licence, how often it changes and whether history is reissued.
2. Download to the scratchpad and profile every column: values, gaps, codes, ages of the series.
3. Rebuild the LGBF figure for every council and year, and compare it with `silver_indicatorvalue`
   (`price_basis='cash'`, `owner_id is null`). Note every mismatch.
4. Write: what it holds, proof, bronze, silver, links to indicators, what people could make, risks,
   size, open questions.

## Decisions that apply to all of them
**Every source is read whole** (user's decision, 2026-12-21): all of each dataset, not only the parts behind LGBF indicators.
The other sources hold much the LGBF doesn't, so the app will become a home for all of them with the LGBF as one part, and its
layout will change to match. The app is for **exploring data and comparing councils**: sources are joined wherever
they share a dimension (council, year, service, age, ward, a school or landlord). The user also wants an **accessible data map**:
one diagram of every source, its tables and how they join, for people to explore (with a list view for screen readers).
Three layout options and the data map were drawn up on 2026-12-21. **The user chose "council first"**, with changes:
- Keep the app's sidebar for everything else (My datasets, Reports, Sources, Connect and so on), as today.
- Years are a range (from, to) shown as time series, never a single-year drop-down.
- Compare with Scotland, the LGBF family groups, chosen councils, and **groups people define themselves** (My groups). For the LFR this means every return, not only the eight
behind the LGBF's costs.
**The LGBF's own figures are never overridden** (user's rule, 2026-12-21). The indicators always show what the LGBF
published. Source data is kept as the detail **behind** the indicators: breakdowns, wards, counts, context. Figures
rebuilt from sources are only checks: where one differs from the LGBF's, the app records a **mismatch note** (indicator,
council, year, both values, the likely reason) and shows it beside the LGBF figure. It never swaps the values.

Proposed, not yet agreed with the user:
- **Bronze** keeps every original, gzipped, and parsed rows only for the latest version (see the
  storage estimate in DATA_SOURCES.md).
- **Silver** tables are tidy: one row per council, period and breakdown, with the council's LGBF
  name and `S12` code, the source's own period, and the LGBF year it belongs to.
- **A check for each source** rebuilds its LGBF indicator after every update and records mismatch
  notes, so a silent change at the publisher (or a correction the LGBF hasn't caught up with) shows up.
