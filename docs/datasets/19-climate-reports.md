# 19. Councils' climate change duties reports

Studied 2026-12-21. **Verdict: worth building. All three indicators rebuild exactly for a sample of six councils.**
The data is one large workbook per council per year, so this is the heaviest small source.

## Where
- [Sustainable Scotland Network](https://sustainablescotlandnetwork.org/reports-by-organisation/): each public body's
  report page (`/organisation-report/stirling-council/`) lists a workbook for every year since the 2014-15 pilot.
  2024-25 reports were due by 30 November 2025 and posted in March 2026.
- **File names are inconsistent**: `Stirling-Council-PBCCD-Report-2025.xlsx`, `Stirling-CouncilClimate-Change-Report-2023-24.xlsx`,
  `West-Lothian-Council-PBCCD-2025.xlsx`. Find them from each page, matching the year label beside the link, never by name.
  Some slugs differ from the council name (`highland-council` doesn't exist).
- About 6 MB per council per year: roughly 190 MB a year for all 32.

## Proof
Sheet `Emissions and Projects`, the table headed `Emission Type`, `Emission source`, `Scope`, ... `Emissions (tCO2e)`:

| Indicator | Lines added up | Six councils, 2024-25 |
|---|---|---|
| CLIM05 natural gas | `Natural gas` | 6 of 6 exact |
| CLIM04 electricity | Every `Electricity` line (grid, plus transmission and distribution) | 6 of 6 exact |
| CLIM03 transport | `Fuels` petrol and diesel, `Transport - car`, `Transport - van/HGV`, `Average local bus` (road transport; not rail, taxis, ferries or flights) | 6 of 6 exact |

Tested: Angus, East Lothian, Fife, Glasgow, Stirling, West Lothian. Each is then divided by NRS population per 1,000
(the revised mid-year figure: Stirling 94,620 for 2024-25, see [06](06-statistics-gov-scot.md)). Report year
`2024/25` is the LGBF's `2024-25`.

**Check all 32 when building**, and every past year: councils fill the table in themselves, so lines vary (East Lothian
lists vehicles by type, Glasgow and Stirling list fuel bought). The rule must group by what the line is, not by name.

## Watch out for
- 50-plus template rows reading `Please select from drop down`: skip them.
- The template changes some years (the 2025 one includes a DESNZ sheet, `2005-23-local-authority-ghg`).
- Emission factors change each year; use the reported tonnes, not our own calculation.
- Reports name officers and contacts in `Governance` and `Profile of Body`. Not needed in silver; under the user's rule
  for public data they can stay in the bronze copy.

## What it adds
Each council's own footprint by scope and source, targets, projects with savings, adaptation and procurement answers.

## Bronze and silver
- Bronze: 32 workbooks a year, about 190 MB. This is where trimming large originals matters most (the open
  bronze-versions question): only one sheet is needed.
- Silver: `CouncilEmissions`: council, year, emission type, source, scope, consumption, unit, factor, tonnes.

## Size and effort
190 MB a year whole, under 1 MB as rows. Effort: medium: 32 files, each filled in by hand.

## As built (2026-12-22)
- Bronze keeps every workbook whole (user's choice): 343 workbooks, 32 councils, 2014-15 to 2024-25, about 1 GB.
  `public.Downloads` reads each council's page and takes each download's year from its label ("... Climate Change
  Report 2024-25", "pilot year 2014-15"), never the file's name; two files for one year stop the check.
- Pack `ccr` 1, one table `emissions`: section 3b of the form, wherever it is (sheet `Emissions and Projects` from
  2020-21, `Required section` 2018-19 and 2019-20 or 2014-15, `Sheet4` 2015-16 to 2017-18, one `3. Emissions`).
  A line each as written (`each_row`), with its kind of source (2020-21 on), source, scope and unit; tonnes, amount
  used, emission factor and the factor's unit. Unfilled template lines and the form's total lines are left out.
  The council comes from the file (engine 11 `area.files`). 34,834 values. It's kept for detail and the checks; the
  council page leaves line-by-line tables out.
- Table `footprint`: section 3a of each council's newest report, the total and scopes 1 to 3 for every year from the
  council's baseline (2005-06 at the earliest). This is the one on the council page (Tackling Climate Change).
  1,731 values. A year the council left unfilled ("0", Fife's 2024-25) is left out, never guessed.
- Checks (`rebuilds.report_tonnes`, numerators): CLIM05 217 of 224 match, CLIM04 217 of 248, CLIM03 180 of 247.
  CLIM03 counts local buses from 2023-24 only: that fits the LGBF (before, 22 to 24 councils a year match without
  buses and 13 to 18 with them; since, 25 and 29 with them). Differences in `to-review.md`.

## Open questions
- None for the user. Targets, projects, adaptation and procurement answers aren't read yet (free text, mostly).
