# 4. Scottish Housing Regulator: the Charter returns

Studied 2026-12-21. **Verdict: easy and valuable. Build early.** Four of the five housing indicators match almost exactly,
from one clean file. Its correction log shows figures the LGBF hasn't caught up with.

## Where
[Statistical information](https://www.housingregulator.gov.scot/landlord-performance/statistical-information/):

| File | Holds |
|---|---|
| `charter_all_years.csv` ([link](https://shrpublicdata.blob.core.windows.net/csv/charter_all_years.csv)) | Every landlord, every year from 2013-14: 2,374 rows, 452 columns, 12 MB. Also split into three files by period |
| Charter data correction logs (Excel) | Every correction: year, landlord, field with its number, old and new value, dates. Two logs, plus one per period |
| Stock data, 2019-20 to 2025-26 (Excel) | Homes by type, size, rent and council area, for every landlord |
| `eessh_export_all.csv` | Energy efficiency, 2015-16 to 2018-19 only |
| Annual accounts (AFS) | Housing associations only. Not needed for councils |

- The CSV addresses are fixed, and their server reports `Last-Modified` and `ETag`. Cheap to check daily. Updated 20 December 2026.
- The Excel addresses carry a random folder and a date (`/media/0ucf0fy5/...-20261102.xlsx`), so find them from the page's links.
- No licence was checked; the user decided reuse of regulators' published data isn't a concern.

## Proof
Matched against every council and year in the LGBF, 2013-14 to 2025-26:

| Indicator | Numerator / denominator columns | Match |
|---|---|---|
| HSN01b rent arrears | `Gross rent arrears year end` / `Rent due in year` | 336 of 338 |
| HSN02 rent lost to empty homes | `Rent lost through empty properties` / `Rent due in year` | 331 of 338 |
| HSN03 homes meeting the quality standard | `Properties meeting SHQS year end` / `Properties within scope of SHQS year end` | 335 of 338 |
| HSN04b days for non-urgent repairs | `Working days to complete non-emergency repairs` / `Non-emergency repairs completed` | 338 of 338 |
| HSN05a energy efficient homes | Not in the Charter file | Not tested |

- **The mismatches are corrections.** Stirling 2025-26: the LGBF has £2,176,285 arrears on £24,800,104 due; the regulator
  corrected these on 1 October 2026 to £2,213,281 on £25,203,781, and the correction log shows exactly that. Others
  look the same: Angus and Falkirk empty-home losses, Edinburgh's rent due rounded to £102,000,000 in the LGBF.
  Check every mismatch against the logs when building.
- 26 councils still own homes. The other six moved theirs to housing associations and have no figures: say so, never zero.
- HSN05a stopped after 2021-22. The energy file holds only 2015-16 to 2018-19, so later years would need the regulator.
  Low priority: the indicator has ended.

## What it adds
- **Fresher and corrected figures**, with the correction's date and old value. Fits the app's amendments, which
  already compare versions and must not trust a publisher's list alone: here the list and our own comparison can agree.
- **Hundreds more measures:** tenant satisfaction, repairs, lets, evictions, homelessness, complaints, anti-social behaviour.
- **Housing associations as well as councils.** The stock data gives each landlord's homes by council area, so a council's
  whole social housing can be shown, not just its own.
- A Scottish average row for every year.

## Watch out for
- **Column names change.** `Properties meeting SHQS year end` and `Stock meeting the SHQS (at end of the reporting year)`
  both exist, for different years. The correction log has the field's number (`23.1 Gross rent arrears year end`),
  which is steadier than the name. Use rule packs, keyed on the number where possible.
- Text isn't consistent: `Urban` and `urban`, `NULL` as text, two styles of constitution. Some council rows have
  a blank `Form type`.
- Names differ: `Comhairle nan Eilean Siar`, and councils are written `Stirling Council`. Add to the lookups.
- `Name of Chief Executive` is a column. Public role, kept as published (the user's rule for public data).
- The stock workbook also has raw system sheets (`dbo.Stock`, `DataMap`) with internal ids. Use `StockDataset`.
- Percentages are written 0 to 100 in the log and 0 to 1 in the LGBF.

## Bronze
The all-years CSV, checked daily by `ETag`. The two current correction logs and the stock workbook, found from the page.

## Silver
- `HousingMeasure`: landlord, landlord id, year, field number, field name, value. Long form, as there are 452 columns. About 2,374 × 450
  cells, roughly 1 million rows before dropping blanks, fewer after. Measure on loading.
- `HousingCorrection`: from the logs, linked to the measure.
- `SocialLandlord`: id, name, type, council areas from the stock data.
- Check (rebuild and compare) HSN01b, 02, 03 and 04b after every load. Report differences, explaining each from the corrections log. Mismatches become notes; the LGBF's figures are never changed.

## What people could make
- Rent arrears and repairs with every housing association in the same council area.
- Tenant satisfaction against the family group, which the LGBF doesn't hold.
- A list of figures corrected since the LGBF was published.

## Size and effort
About 15 MB of originals a year, mostly the all-years file, which is replaced in full. Effort: small to medium.

## Open questions
- None for the user.

## As built (2026-12-21)
- **Bronze:** `shr_charter`, the all-years CSV at its fixed address (`bronze/public.py`, `Fixed`), checked daily with the server's
  `Last-Modified`. Saved whole when it changes.
- **Silver:** `packs/shr/1.json` reads it into one table, `shr.charter` (OData: `shr_charter`): **every landlord and year,
  450 measures**, 615,369 values. Each landlord is an area: the 32 councils by their LGBF names (26 with homes), about 190
  housing associations as "other", and `Scottish Avg` as Scotland. The landlord's type, constitution, ids and so on are text
  measures. The 75 "by council area" columns (SHQS stock in each council area) are one measure each, with the breakdown
  `council_area` (`all` is their total). Percentages stay 0 to 100, as published; `NULL` is no figure, never 0.
- **Rebuilds:** HSN01b, HSN02, HSN03 and HSN04b, numerator over denominator, allowing only the LGBF's own rounding (half its
  last published decimal place). 1,345 of 1,352 council-years match. The 7 that don't are in `to-review.md`: the study
  traced such differences to the regulator's corrections.
- A new column in the file is reported, and left out until a new pack lists it.
- **Correction logs and stock data (built 2026-12-21, pack 2, engine 7):** `bronze/public.py`'s `Linked` finds each file on the
  statistics page by its link's title (the stock file's by how its title starts, as its years grow): no link or two, and
  nothing is fetched. All on the regulator's own site.
  - `shr.corrections`: the three logs (latest year, 2019-20 to 2024-25, 2013-14 to 2018-19), 4,033 corrections. A log is a
    list, not one figure per field (some fields are corrected twice, some rows repeat, a landlord can list several
    subsidiaries), so the pack's `each_row` keeps each line, with the breakdown `line`. The field keeps the form's reference
    (`23.2 Rent due in year`). The oldest log orders its columns differently and says "New value": names, not places.
  - `rebuilds.explain`: a difference is explained only if putting back the old values of the corrected numerator or
    denominator gives the LGBF's figure exactly. The log's words are matched to the Charter's columns without the reference
    number; pack 2 adds the 2013-14 names of the two SHQS fields. Six of the seven differences are explained (`to-review.md`).
  - `shr.stock`: the `StockDataset` sheet, every landlord's homes in every council area since 2019-20, 160 measures,
    525,455 values. The landlord and its registration number are breakdowns (eight landlords were renamed). The council
    page adds up counts over landlords ("All, added up"); rents are averages and never added.
  - Not read: the other stock sheets (the same figures, split up, and raw system tables), the AFS files (housing associations'
    accounts), the EESSH file (2015-16 to 2018-19 only, for HSN05a, which has ended).

