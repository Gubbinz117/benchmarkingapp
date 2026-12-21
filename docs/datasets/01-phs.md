# 1. Public Health Scotland open data

Studied 2026-12-18. **Verdict: build first.** Clean, small, stable files that match the LGBF.

Two datasets on `www.opendata.nhs.scot`, a CKAN site like the Spatial Hub. Open Government Licence,
no key. Both can be found by resource id, which stays the same when a file is replaced.

## A. Child development reviews at 27-30 months (CHN17)
[Dataset](https://www.opendata.nhs.scot/dataset/27-30-month-review-statistics). Yearly, in April;
the whole history is reissued each time. 2013/14 to 2024/25.

| File | Resource id | Rows | Use |
|---|---|---|---|
| Council totals | `018ba0e1-6562-43bb-82c5-97b6c6cc22d8` | 396 | Reviews, concerns, and 8 developmental areas |
| By sex | `147938f4-9f1a-4222-91d1-d52c11905ac5` | 792 | Same columns, girls and boys |
| By SIMD fifth | `2e3b17f3-410e-4b4b-89ba-dd2911ef2f37` | 1,860 | Deprivation gap. Fifths of Scotland, not of the council |
| By age at review | `c43f3073-296d-498f-88cd-6de3719a7e3e` | 1,956 | Eligible and reviewed only |

Scotland-only files also exist (ethnicity, looked-after, language). Leave them out at first.

**Proof:** `(NoConcerns + NoConcernsNotAllValid) / NumberOfReviews` gives the LGBF figure for
**all 384** council-years.

**What it adds:** why a council's figure moved. Each area (speech, problem solving, fine motor and
so on) has no concern, new concern, previous concern and not valid; the council's uptake
(`NumberOfReviews / NumberOfEligibleChildren`); and gaps by deprivation and sex.

**Watch out for**
- Problem solving wasn't assessed in the early years. Its `QF` columns say `z` (not applicable)
  and the number is `0`. Turn these into blanks, or it looks like no child passed.
- SIMD versions change (2012, 2016, 2020), so gaps over time aren't like for like.
  Fifth `0` with flag `:` means unknown.
- Small councils have tiny groups by SIMD. Show the count next to any percentage.

## B. Delayed discharges (SW08)
[Dataset](https://www.opendata.nhs.scot/dataset/delayed-discharges-in-nhsscotland). Monthly, early in
the month, about 5 weeks after the month ends. The current file is reissued whole from July 2016.

| File | Resource id | Rows | Use |
|---|---|---|---|
| Bed days by council | `513d2d71-cf73-458e-8b44-4fa9bccbf50a` | 63,240 | July 2016 on |
| Bed days by council, old | `2a07d2e2-fa0b-4bf7-8a49-36db4ca5f35e` | 15,606 | April 2012 to June 2016, frozen |
| Census count by council | `0924cb38-25e6-431f-b144-7e30ab4a1a0b` | 63,240 | People waiting on one day a month |

**Proof:** the 12 months from April, `AgeGroup = 75plus` and `ReasonForDelay = All Delay Reasons`,
give the LGBF **numerator in 413 of 414** council-years, using both files. The exception is Eilean
Siar 2023-24 (PHS 4,871, LGBF 4,760), which looks like a later PHS revision. The denominator is the
75+ population, from NRS estimates (source 6), and the LGBF already publishes it.

**What it adds:** this is the most timely data of any source. The LGBF is yearly; this runs to
October 2026. It also shows the reason for the delay and the 18-74 age group.

**Watch out for**
- `18plus` and `All Delay Reasons` are totals. Adding everything up counts each bed day four times.
  Store the parts, and a flag on the totals.
- The four reasons add up to the total in every case, so a simple check can catch a broken file.
- The reasons changed in July 2016: the old file has only Standard and Code 9. Code 9 AWI plus
  Non-AWI is the nearest match to the old Code 9.
- Council is where the person **lives**; the health board file is where they're in hospital. Use council.

## Bronze
Reuse the Spatial Hub reader: same `package_show` call, resource ids and CSV. It needs a host on
each source (now one constant, `HOST`), and per-source timing. The file names contain the month, so
find them by id, never by address.

## Silver
- `ChildDevelopment`: council, year, sex, SIMD fifth, area (`all` or one of 8), eligible, reviews,
  no concern, new concern, previous concern, not valid. The wide source columns become rows.
- `DelayedDischarge`: council, month, LGBF year, age group, reason, is_total, bed days, census count.
  Join the bed day and census files on council, month, age and reason.

## As built (2026-12-21): `packs/phs/1.json`
The first source read by the shared table engine (`docs/datasets/README.md`, "How the other sources are read").
- Six tables: child development (councils, by sex, by deprivation, by age at review) and delayed discharges (bed days,
  old and new files together, and the census count). About 300,000 values.
- Every column is read. The 8 developmental areas become a `domain` breakdown, so `no_concern` for speech and for vision
  is one measure. `z` (not assessed) is kept as a flag with no figure, never 0.
- Rows with no council (`RA2704`, or blank with flag `:`) and Scotland's are kept, under their own area type.
- Months keep their own period (`2026-10`); their LGBF year is April to March, which SW08 proves.
- **Rebuilt:** CHN17 for all 384 council-years, SW08's numerator for 413 of 414 (Eilean Siar 2023-24, as found before,
  logged in `to-review.md`).

## What people could make
- Monthly delayed discharge chart with the latest LGBF year marked.
- Which developmental area drives a council's CHN17, against its family group.
- Deprivation gap in development over time, with a warning at each SIMD version change.

## Size and effort
About 85 KB to 160 KB a file for A, and 3.5 MB (360 KB gzipped) a month for B. Keeping every
original costs about 8 MB a year. Effort: small. It's the right one for proving the shared parts.

## Open questions
- Does the LGBF revise old years when PHS does? Eilean Siar suggests not always.
