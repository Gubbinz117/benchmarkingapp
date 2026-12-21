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

**For our own series, pick one rule and keep it:** all premises, data from July at the end of the financial year
(2025-26 is July 2026). Show the LGBF's own figures beside ours where they differ, and say why.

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
- Rebuild ECON08 under our rule, and report where the LGBF differs.

## Size and effort
32 MB a year whole, under 1 MB if trimmed. Effort: small.

## Open questions
- For the user: may bronze keep only the parts of a large zip that are used? (Same question as old versions.)
