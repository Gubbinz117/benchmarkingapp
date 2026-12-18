# 2. Council spending: Local Financial Returns (LFR)

Studied 2026-12-18. **Verdict: the most valuable source.** 19 of its 21 cost figures can be rebuilt,
and behind each are dozens of spending lines. More work than PHS, because it's Excel.

## Where
Scottish Local Government Finance Statistics (SLGFS), gov.scot, Open Government Licence. Each year has
a **workbooks** publication: `/publications/scottish-local-government-finance-statistics-slgfs-YYYY-YY-workbooks/`
(2017-18 has no `slgfs-` in its address). Find the files by reading the links on its `/documents/` page;
there's no API. Addresses and file names change at every revision.

- **2017-18 to 2024-25** have full workbooks: 15 to 17 files, about 14 MB a year.
- **2010-11 to 2016-17** have only summary tables and annexes, by council but with less detail. Not studied.
- **Old years get revised:** 2022-23 and 2023-24 were reissued in February 2026, and 2024-25 in June 2026.
  So check every year's page, not just the latest.

## Layout (2024-25)
One workbook per return, one sheet per council, every sheet laid out the same. Also sheets for Scotland,
all councils and the valuation joint boards (VJB), plus `Notes` and `Definitions`.

| File | Holds |
|---|---|
| LFR 00 | Summary of all services, support services |
| LFR 01, 01 ELC | Education; early learning |
| LFR 02 | Culture, sport, parks, tourism |
| LFR 03 | Social work |
| LFR 05 | Roads and transport |
| LFR 06 | Environment: waste, trading standards, environmental health |
| LFR 07 | Planning and economic development |
| LFR 09, 12, 20, 23, 24, A0, CR, SS | Central services, Council Tax, housing, reserves, pensions (by fund), accounts, capital, support |

**Columns are services** (headings over 2 or 3 rows), **rows are types of spending or income**: support
services, gross, income, net, then "Additional information" (teachers, other staff, transport, meals).
All in £000.

## Proof: how the LGBF makes each numerator
Found by trying combinations of lines and comparing all 32 councils for 2024-25.

**The usual rule: the line adjusted for LFR purposes, minus support services, plus revenue
contributions to capital (RCC).** The adjustment removes money passed between councils.

| Indicator | Service | Starts from | Match |
|---|---|---|---|
| CHN01, CHN02, CHN03 | Primary, secondary, pre-primary | Gross, usual rule | 32, 31, 32 of 32 |
| C&L01, C&L02, C&L03, C&L04 | Sport, libraries, museums, parks | Net, usual rule | all (museums 27 of 27) |
| ENV01a, ENV02a | Waste collection, disposal | Net, usual rule | 31, 32 |
| ENV05a, ENV05b | Trading standards, environmental health | Gross, usual rule | 32, 32 |
| ECON02 | Building standards + development management + planning policy | Gross, usual rule | 32 |
| ECON06 | Economic development + tourism | Gross minus support, **plus capital spending** on both | 32 |
| ENV04a | Road maintenance (winter and other) | Gross minus support, **plus all roads capital** | 32 |
| CHN08a, CHN08b | Children and families | Lines "Total accommodation-based" and "Fostering / family placement" | 32, 32 |
| SW02 | Adult social care | Direct payments + managed personalised budget | 31 |
| CORP01 | LFR 00, total general fund | Line "Support services" | 32 |
| ENV03a | Street cleaning | Net, minus its support costs (both in "Additional information") | Checked for Stirling only |

- **SW01 and SW05 (older people's home care and care homes) can't be rebuilt for 2024-25.** LFR 03 now has
  one adult social care column, without the older people split that the LGBF uses. In 2019-20 and 2017-18
  home care had its own line or column, and SW01 matches 31 of 32. SW05 wasn't found in any year tested.
- **2019-20:** the 16 rules tested by the general search match in every council (SW01 31 of 32). The special
  rules (ECON02, ECON06, ENV04a, SW02, ENV03a) haven't been tested for older years.
- **2017-18:** most match, but the sheet has no "adjusted for LFR purposes" line, so school and some
  environment figures match only 19 to 30 councils. The adjustment has to be worked out from the
  contributions line.

## What it adds
- **Why a cost is high:** staff or contracts, gross or income, teachers or other staff, and how much is
  school transport, meals or additional support.
- **ENV04a and ECON06 move with one-off capital projects.** Splitting running costs from capital shows
  whether a jump is a new road or dearer maintenance. The LGBF can't show that.
- **Support services are left out of nearly every cost,** and councils charge them differently, so
  comparing them is useful context.
- Agrees with the LGBF expenditure file already in bronze, so it can be checked against that too.

## Bronze
- Keep each workbook as published. It needs two new things: finding files from a page's links, and
  workbooks with many sheets (the reader allows one).
- Read every council sheet into cells: file, sheet, row, column, value. Keep it raw.

## Silver
- `Spending`: council, year, return, service, line, amount (£000), is_total. One row for each cell with a
  figure; about 60 lines by 10 services by 32 councils for each return, so roughly 100,000 rows a year
  if blanks and zeros are dropped. Estimate, not measured.
- **Find lines by their words, never their position:** rows and columns move between years (the social work
  total was row 58 in 2019-20 and row 63 in 2024-25). The existing column mapping page can be extended
  to lines and services.
- `IndicatorPart`: for each indicator, the lines and signs in the table above. One general rule then
  rebuilds all of them and explains each.
- Load 2017-18 onwards first. Leave out the joint boards and the validation block, which repeats
  **last year's** gross, income and net under nearly the same labels.

## What people could make
- A breakdown of any unit cost into staff, other spending, income and capital, against the family group.
- Running cost and capital for roads, side by side.
- Spend per pupil on teachers, support staff, transport and meals.

## Watch out for
- Costs are cash. Use the same price index as the LGBF for real terms (its expenditure file has both).
- The notes say the data is checked but that not everything collected is fully reliable, and comparisons
  between councils need care. Show that wording with it.

## Size and effort
About 14 MB a year of originals, 110 MB for all 8 years, plus revisions. Effort: large. Start with LFR 01,
05 and CR, which cover schools and roads, then reuse the reader for the rest.

## Open questions
- Will the Improvement Service say how SW01 and SW05 are split for older people?
- Are the 2010-11 to 2016-17 annexes detailed enough to be worth reading?
