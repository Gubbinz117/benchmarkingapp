# 13. Children's social work statistics

Studied 2026-12-21. **Verdict: worth building for CHN09 and the context. CHN22 and CHN23 aren't published by council.**

## Where
Two yearly publications on gov.scot, each with publication tables and additional tables (0.1 to 3.4 MB):
- [Looked after children 2024-25](https://www.gov.scot/publications/childrens-social-work-statistics-looked-after-children-2024-25/), April.
- [Child protection 2024-25](https://www.gov.scot/publications/childrens-social-work-statistics-child-protection-2024-25/), March.
  It has already been corrected once (Table 1.4a).

The year runs 1 August to 31 July: 2024-25 counts children on 31 July 2025, and is the LGBF's `2024-25`.

## Proof
| Indicator | From | Match |
|---|---|---|
| CHN09 looked after in the community | Additional tables `Table 24`: at home, with friends or relatives, both kinds of foster carers, other community ÷ total | 31 of 32 in 2024-25. East Lothian 82.7% here, 82.3% in the LGBF, probably a later revision |
| CHN22 child protection re-registrations within 18 months | Not published by council | No public source to check against |
| CHN23 more than one placement in the year | Placements by council aren't published (only by age, `Table 1`) | No public source to check against |

- `Table 24` is one year per file, so the series needs every year's workbook.

## What it adds
Looked after children by placement type, continuing care and aftercare by council; child protection registrations,
rates per 1,000, deprivation quintiles, referral discussions and meetings by council. Unaccompanied asylum-seeking
children by council from 2024-25.

## Watch out for
- `Aberdeen City ` has a trailing space. Some sheet names do too (`Table 1 `).
- Small numbers may be suppressed in future editions. Treat any symbol as "no figure".
- The child protection workbook includes NRS population on its own sheet (mid-2024), used for its rates.

## Bronze and silver
- Bronze: four workbooks a year, about 5 MB.
- Silver: `LookedAfter` (council, year, placement type, children), `ChildProtection` (council, year, measure, value).

## Size and effort
5 MB a year. Effort: small for CHN09; the rest is context.

## Open questions
- None for the user. (CHN22 and CHN23 could be asked for from childrens.statistics@gov.scot, if ever wanted.)

## As built (2026-12-22, pack `csw` 1, engine 11, not released)
- Files: `csw_looked_after_<year>`, `csw_protection_<year>` (additional tables) and `csw_protection_main_<year>`
  (publication tables), keyed by the year the split year starts (2024 = 2024-25). `EachYear(split=True)` finds each year's
  page's documents list from 2023-24 (looked after) and 2024-25 (child protection); earlier years' pages and titles
  differ and are listed by hand. 2022-23 to 2024-25 are saved; a new year needs a new pack (its files are named in it).
- Seven tables: `placements` (Table 24, 3.3 before 2024-25), `characteristics` (23 / 3.2), `destinations` (26 / 3.5),
  `continuing_care` and `continuing_care_leavers` (14 and 13, years across from the newest release), `register`
  (child protection Table 1.2a: 2014 to 2025, number and rate) and `register_ages` (1.2b, newest year only).
- **CHN09** = placements at home, with friends or relatives, with foster carers or in other community ÷ all: 32 of 32 in
  2022-23, 31 of 32 in 2024-25 (East Lothian), 7 of 27 in 2023-24 (`to-review.md`).
- **Not read yet:** years before 2022-23 (each year's tables are numbered and laid out differently, to 2012-13);
  starting and ceasing (Table 22) and movement on and off the register (1.9), whose column names carry their dates, so
  the same words mean different years in different files (needs an engine rule for dated names); the other child
  protection council tables (IRDs and planning meetings, deprivation, concerns, CARM); continuing care before 2021.

