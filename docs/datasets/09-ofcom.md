# 9. Ofcom Connected Nations: broadband

Studied 2026-12-21. **Verdict: worth building, small. The data is clean; the LGBF's own choices aren't consistent.**

## Where
- Ofcom's yearly data downloads, e.g. [Connected Nations 2026](https://www.ofcom.org.uk/phones-and-broadband/coverage-and-speeds/connected-nations-2026/data-downloads-2026).
  Zip files: fixed coverage, fixed performance, mobile coverage. Each page and zip name carries the year and month of
  the data (`202607` is July 2026), and the layout and naming change each year.
- Inside the coverage zip: council (`laua`) files for all premises and for homes only (`_res_`), about 70 KB each, plus very
  large output area and postcode files (25 to 27 MB each) that aren't needed.
- Councils carry `S12` codes. Match on those.

## Proof
ECON08, "properties receiving superfast broadband", is **1 − (premises unable to receive 30 Mbit/s ÷ all premises)**.
Using counts, not the rounded percentage columns. That matches all 32 councils, but from a different file each year:

| LGBF year | Matches 32 of 32 with |
|---|---|
| 2025-26 | July 2026 data, all premises |
| 2024-25 | July 2025 data, homes only |
| 2023-24 | July 2025 data, all premises |

The July 2024 release matches no year. So the LGBF has switched both the release and the kind of premises between years.
The published `SFBB availability` percentage column doesn't match: it excludes some technologies the LGBF counts.

**The indicator keeps the LGBF's own figures.** For the check, try the rules above in turn (the release and premises
type each year used) and note which one matched; where none does, record a mismatch note.

## What it adds
- Gigabit, full fibre and 100 Mbit/s coverage, premises that can't get decent broadband, speed bands, and full fibre take-up.
- Mobile coverage and broadband performance.
- Constituency, output area and postcode level, for anyone who wants detail within a council.

## Watch out for
- File names and columns change each year (`r01`, `r1`, older years split differently). Needs a rule pack.
- Old releases stay up, but they aren't revised: each year is a fresh snapshot.
- Percent columns are rounded to one decimal. Use the counts.

## Bronze and silver
- Bronze: the coverage zip each year (about 32 MB). Keeping only the council and nation files would cut that to under 1 MB,
  but bronze keeps originals whole. **Decide with the bronze-versions question** whether large originals may be trimmed.
- Silver: `Broadband`: council code, data month, premises type, measure, premises count, all premises.
- Check ECON08 after each load and record mismatch notes.

## Size and effort
32 MB a year whole, under 1 MB if trimmed. Effort: small.

## Open questions
- For the user: may bronze keep only the parts of a large zip that are used? (Same question as old versions.)

## As built (2026-12-22, Ofcom pack 1, engine 11, not released)
- Ofcom's site has five releases: September 2022 (on the general data page), September 2023, and July 2024, 2025 and
  2026 (each on its own `data-downloads-<year>` page). Older ones aren't linked anywhere. `public.EachYear` saves each
  year's zip as `ofcom_<family>_<year>` (coverage, performance, mobile) from its year's page from 2025, and from the
  pages and titles in `earlier` for 2022 to 2024; `ofcom_mobile_5g_2023` is 2023's second mobile file. Each release is a
  snapshot, never revised, so each is its own file.
- **Zips are kept whole** (the user's rule): 2025 and 2026's coverage zips are 32 to 35 MB each, with the output area and
  postcode files inside; only the council (`laua`) files are read.
- Seven tables, Scotland's 32 councils only (UK files): `coverage` and `coverage_homes` (each service as premises and %,
  38 columns), `full_fibre_takeup` (in the performance file in 2023 and 2024, its own file since 2025),
  `performance_until_2023` and `performance` (Ofcom measured differently from 2024: separate tables), `mobile`
  (service × place × number of networks, %, and counts) and `mobile_5g_2023` (none, at least one, every network).
  About 37,000 figures, 3 s to build. Periods are the data's month (`2025-07`); the LGBF year is left empty.
- "Below the USO" became "unable to receive decent broadband from fixed or FWA" in 2026: Ofcom's definition of the
  USO, so one measure with both names.
- **ECON08** (`rebuilds.BROADBAND`), all 32 councils, by counts: 2021-22 = September 2022 all premises, 2022-23 =
  September 2023 all, 2023-24 = July 2025 all, 2024-25 = July 2025 homes (the LGBF rounds to three decimals),
  2025-26 = July 2026 all. July 2024 matches no year. Later years are checked against July of the year the financial year
  ends, all premises, so a change of rule shows as differences. Years before 2021-22 can't be checked.

