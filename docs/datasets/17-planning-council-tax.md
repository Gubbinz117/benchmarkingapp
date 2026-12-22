# 17. Planning applications and Council Tax

Studied 2026-12-21. **Verdict: build planning (exact). Council Tax collection is close, not exact: keep the published
table as detail behind CORP07 and record mismatch notes; the LGBF's figures stay.** CORP04's dwellings count is still not found.

## Planning: ECON03
- [Planning Application Statistics 2025/26](https://www.gov.scot/publications/planning-application-statistics-2025-2026-annual-and-quarterly-october-2025-to-march-2026/),
  Scottish Government, annual edition in December, quarterly in between. **ODS files** (`PAS_2025_26_Annual_Tables_Dec_2026.ods`),
  so the engine must read ODS as well as Excel.
- **ECON03 = `Table_12` (local business and industry), "Applications not subject to processing agreement",
  `Overall Average Time (weeks)`.** Matches every council the LGBF has, for all five years in the file (2021-22 to 2025-26).
- Each annual file holds five years side by side, years in a row above the headers (`2025/26`, `2024/25 ` with a space).
  A row of generated names (`Column124`) sits above them: ignore it.
- Planning authorities include Loch Lomond and the Trossachs and Cairngorms national parks. They aren't councils: keep
  them in silver, leave them out of council comparisons.
- Adds: decision times and volumes for every type of application, approval and delegation rates, appeals and enforcement.

## Council Tax collection: CORP07
- [Council Tax Collection Statistics 2025-26](https://www.gov.scot/publications/council-tax-collection-statistics-2025-26/), each June.
  `Figure 3`: in-year percentage received, by council, 2014-15 onwards. Year headings are on row 15, below 14 rows of notes.
- **Close, not exact:** within 0.06 points for 19 to 28 councils a year, within half a point for 28 to 32. Biggest gaps in
  2025-26: Orkney 4.8 points, West Dunbartonshire 1.2, Dundee 1.5.
- Why: the LGBF takes each council's own figure at the time; the published table is revised later, and its footnote
  letters say so (`Angus (c-n)` means revised for 2014-15 to 2025-26).
- **Council names carry those footnote letters** and trailing spaces: strip anything in brackets before matching.
- Adds: the total collected by 31 March of later years, by year billed (`Figure 5`), and billed versus received amounts.

## Dwellings for CORP04 (from dataset 6)
- Not chargeable dwellings from [Council Tax datasets](https://www.gov.scot/publications/council-tax-datasets/): Stirling had 41,387 in
  September 2026, and the LGBF's 2025-26 denominator is 43,683. Not NRS household estimates either.
- CORP04 is "provided directly" to the Improvement Service, so councils probably send their own count of dwellings on
  the valuation list. No check is possible for its denominator. The chargeable dwellings by band are still worth loading for context.

## Bronze and silver
- Bronze: the planning ODS each December (and quarterly), the collection workbook each June, chargeable dwellings each year.
- Silver: `PlanningApplications` (authority, year, type, agreement, count, average weeks, share under two months),
  `CouncilTaxCollection` (council, year billed, as at, percent), `ChargeableDwellings` (council, year, band, count).

## Size and effort
Under 5 MB a year. Effort: small, once the engine reads ODS.

## As built (2026-12-22)
- Packs `pas` 1 and `ctx` 1. Planning: 33 of tables 1 to 35, every year block, read by the engine's `blocks`; the
  publisher's typos "20223/24" (table 10) and "2022/22" (table 15) are named in the pack. Tables 21 and 28 have two
  blocks labelled 2024/25 and are left out. National parks are kept as other areas.
- Council Tax: Figures 3 and 5. The letters after names mark a "line by line" accounting basis, not revisions (the
  study above was wrong about that). ECON03 153 of 153; CORP07 232 of 384, noted in `to-review.md`.

## Open questions
- None for the user. CORP04's dwellings could be asked about if ever wanted.
