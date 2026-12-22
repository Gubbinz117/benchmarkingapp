# 14. Free personal and nursing care

Studied 2026-12-21. **Verdict: build it. From 2021-22 the check differs slightly from the LGBF's SW03a, which stays as published.** The rule is
found and exact for earlier years; since 2021-22 the published counts are rounded to the nearest 10 and the LGBF uses
the unrounded ones.

## Where
- [Free Personal and Nursing Care, Scotland, 2025-26](https://www.gov.scot/publications/free-personal-and-nursing-care-scotland-2025-26/),
  Scottish Government, each October or November. Two workbooks: ages 65+ and, new for 2025-26, ages 18 to 64. About 1 MB.
- Each workbook has the whole series by council (2016-17 onwards), yearly (`a` tables) and quarterly (`b` tables).
- Councils send revised figures for past years (Moray, Perth and Kinross, West Dunbartonshire in 2024-25), so every
  new workbook may change history.

## Proof
SW03a = **people 65+ getting personal care at home ÷ (that + long-stay care home residents 65+)**:
`Table 6a` ÷ (`Table 6a` + `Table 1a`), 65+ workbook.

| Years | Match |
|---|---|
| 2017-18 to 2020-21 | 32 of 32 exactly |
| 2021-22 to 2025-26 | 19 to 26 of 32 within one percentage point, the rest a little further. Published counts are rounded to 10 |

So the check from 2021-22 is close but not identical: record mismatch notes saying the published counts are rounded.

## Watch out for
- `Table 1a` starts in 2016-17 and `Table 6a` in 2017-18: **match columns by year heading, never by position.** (The first
  test got this wrong.)
- Notes: counts rounded to 10, hours to 100, money to £1,000. Some councils can't separate personal care from all care
  at home, so their personal care count is too high.
- **Break in 2025-26:** hours are now staff hours, not hours received. Mark the break.

## What it adds
Care home residents, self-funders, care at home clients, hours and spending, by council and quarter, for 65+ and 18 to 64.

## Bronze and silver
- Bronze: two workbooks a year, about 1 MB.
- Silver: `PersonalCare`: council, year, quarter (or whole year), age group, measure, value, rounding.

## Size and effort
1 MB a year. Effort: small.

## Open questions
- None for the user.

## As built (2026-12-22, pack `fpnc` 1, engine 11, not released)
- `fpnc_65` and `fpnc_18_64`: `Newest(split=True)` takes the newest year's page that links "FPNC, Scotland, {year} data
  tables - Age 65+" (or 18-64). Each workbook has every year, so each release is kept as a new version (revisions).
- Eleven tables, one per annual table (1a to 11a), each with both age groups as the breakdown `age` (engine 11's
  breakdown by file). The quarterly tables (b) aren't read yet: they need a quarter period kind.
- **SW03a** = Table 6a ÷ (6a + 1a), 65 and over. 128 of 128 match exactly, 2017-18 to 2020-21. From 2021-22 the check
  allows the range the counts rounded to 10 could give (`Rebuild.spread`): 42 of 160 fall in it, **118 don't**, some by
  over a percentage point. So rounding isn't the whole reason: the LGBF probably takes these counts from another
  return or date from 2021-22 (perhaps the quarterly returns). Logged in `to-review.md`; not confirmed.

