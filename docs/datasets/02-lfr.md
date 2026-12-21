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
Found by trying combinations of lines and comparing all 32 councils for 2024-25, then **confirmed by the
government's own formulas**: since 2023-24 the return has had an `LGBF` sheet naming the exact cells
([blank return](https://www.gov.scot/publications/local-financial-return/), seen for 2025-26).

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
| ENV03a | Street cleaning | Net, minus its support costs (both in "Additional information") | 32 |

- **SW01 and SW05 (older people's home care and care homes) come from a form called LFR SC**, cells C19
  and E18. Councils fill it in, but it isn't among the published workbooks for any year, so they can't be rebuilt
  for 2024-25. Earlier workbooks held a home care line for older people, and SW01 matches 31 of 32 in 2019-20
  and 2017-18. The statistics team (lgfstats@gov.scot) may share LFR SC if asked.
- **2019-20:** the 14 figures found by the general search match in every council (SW01 31 of 32). The special
  rules (ECON02, ECON06, ENV04a, SW02, ENV03a) haven't been tested for older years.
- **2017-18:** schools, trading standards and environmental health match 31 or 32 of 32 with the usual rule. The
  line is spelled `Adjusted` there, and an early test missed it by matching letter case.

## The first rule pack (2026-12-21): `packs/lfr/1.json`
Education, early learning, culture, roads, environment, planning and capital (Part D only), 2017-18 to 2024-25: 51
workbooks, no unknown names, and every total equals its parts and the councils' total.

**Proof:** 15 LGBF costs rebuilt for all eight years match in **3,796 of 3,803** cases, within £2,000 (first given as 3,797: that check was too loose for small sums): CHN01 to 03, C&L01 to
04, ENV01a, 02a, 03a, 04a, 05a and 05b, ECON02 and ECON06. ENV04a adds the capital return's `roads` line and ECON06 its
`economic_development` and `tourism`. The seven that differ (£000, ours then the LGBF's) will be mismatch notes:

| Indicator | Year | Council | Workbook | LGBF |
|---|---|---|---|---|
| CHN01 | 2017-18 | Edinburgh | 136,823 | 138,837 |
| CHN02 | 2017-18 | Edinburgh | 120,582 | 122,596 |
| CHN01 | 2018-19 | Edinburgh | 158,732 | 151,299 |
| CHN02 | 2018-19 | Edinburgh | 135,381 | 127,948 |
| CHN02 | 2024-25 | Aberdeenshire | 147,794 | 149,984 |
| ENV01a | 2024-25 | West Dunbartonshire | 2,744 | 2,244 |
| ENV03a | 2022-23 | Clackmannanshire | 0 | 777 |

Edinburgh is out by the same amount in both indicators each year, so probably one correction. Aberdeenshire's 2024-25
return was revised in June 2026. Clackmannanshire gave zero for street cleaning in 2022-23, with £966,000 net for the
whole heading, so the LGBF probably got its figure another way.

**Judgements in it**, from the government's guidance and its notes on comparing years:
- Planning's new names in 2020-21 are only new names (the notes say recording didn't change).
- Payments to integration joint boards are taken off 2017-18 and 2018-19 for the comparable figure, as the notes say.
- School meals: from 2020-21 asked for in parts (term time, at home, holidays). Added up, with a break.
- Capital: "other bodies' projects" is split by funding from 2019-20. Added up, with a break. Adult social care is the
  older client groups added up. Trading services were redrawn, so only their total compares.

**Not in it:** LFR 09, 20 and the rest, and the other parts of the capital return. They were left for later because no LGBF cost
  or indicator uses them: saved whole, shown as "Not loaded" on the Data page. LFR 00 and 03 came in the second pack, and
  every other return in the third.

## The second rule pack (2026-12-21): `packs/lfr/2.json`
Adds social work (LFR 03) and the summary of all services by type of spending (LFR 00). Needs engine 3. All 16 workbooks read with
no unknown names. The summary agrees with the six other returns' totals, except staff costs in environmental services in 2017-18.
The first pack's 412,501 figures read the same.
- **Three designs of social work.** Lines are joined where the name and meaning stayed (fostering, care homes, home care, day
  care, direct payments), with a break at 2021-22. The older net spending section breaks at 2019-20 and ends in 2020-21. Everything else
  is kept as its own line for the years it was asked.
- The five adult client groups of 2017-18 and 2018-19 add up to adult social care, as the government says they should.
- **The government warns** that the detailed split isn't reliable enough for close comparisons between councils. The pack's
  `caveat` holds this, and the Spending tab shows it.
- **Income from joint boards moved:** until 2018-19 some councils put it under service strategy. Marked as breaks on income and net.
- **A correction to the first pack:** comparable gross income for 2017-18 and 2018-19 left out income from integration joint boards.
  35 figures change (`comparable_amount` only). So this pack **waits for an administrator** on servers that have the first.
- Payments to joint boards stay in the older years' totals (social work, all services), because today's totals count them.

## The third rule pack (2026-12-21, draft): `packs/lfr/3.json`
The user's decision: **read every source whole**, not only what the LGBF uses. This pack reads every return that is left, so no
LFR workbook shows "Not loaded" any more (the guidance and blank forms still do: they have no figures). Needs **engine 4**, so it
only works with the app release that brings engine 4; older apps refuse it. Its 128 workbooks read with no unknown names and no
faults, and what packs 1 and 2 read is unchanged (`check_packs`).

| Return | What | Years | Notes |
|---|---|---|---|
| 09 | Central services: Council Tax and benefits administration, elections, licensing, valuation, and more | all | |
| ss | Support services: finance, HR, IT, legal, property and so on, by type of cost | all | |
| 20 | Housing outside the housing account: private sector, benefits, homelessness, welfare | all | |
| 22 | Trading services: fisheries, harbours, other | all | |
| 12 | Council Tax account, and the affordable housing account fed by second homes and empty homes | all | One column ("£ thousands") |
| 10 | Memorandum items: publicity, and grants and payments to third sector bodies | 2017-19 | Only asked those years |
| 23 | Reserves: usable and unusable, and their movements, 24 columns | all | |
| a0 | Statutory accounts and funding basis: the accounts' statements and the adjustments between them | all | |
| ag | COVID-19 grants paid out as the government's agent | 2020-21 | Not the council's own spending (`caveat`) |
| 24 | Pension funds: fund account, contributions, benefits, investments, members, costs, retirements | all | One sheet per fund, not per council |

- **Lines are joined across years only where the meaning and sign stayed the same.** The pension funds' layout changed in 2020-21:
  the old income side (positive numbers) and the new fund account (income negative) are kept apart, though members, benefits,
  costs and retirements carry on as one series.
- **Pension funds are bodies, not councils** (`bodies` in the pack). Until 2019-20 the sheets were named by the council that runs
  the fund; they're stored under the fund's name (Fife → Fife Pension Fund, City of Edinburgh → Lothian, Dundee → Tayside).
  Aberdeen City's and Glasgow City's sheets then covered both their funds, so they're stored as "Aberdeen City Council's funds"
  and "Glasgow City Council's funds". In 2017-18 Aberdeen also had a sheet for each fund (`within`). In the API's
  `CouncilSpending`, these rows carry the fund's name in `local_authority`.
- **One judgement call in the Council Tax account:** "unoccupied property additional income" (older years) is joined with the later
  "additional council tax income from reducing discounts on second homes and long term empty properties".
- **Reserves 2017-18:** the publisher's "total after statutory adjustments" doesn't add up for every council that year (a different
  layout), and Falkirk's gain or loss on disposals differs from its parts. Both are known differences, logged in `to-review.md`.

**What engine 4 adds** (all opt-in for a return, so earlier packs read the same):
- A row of "n/a" is never taken for headings.
- `units`: a column headed only "£ thousands" is read, for returns with one column.
- `headings`: names that are always section headings, where a section shares its name with a total line.
- `repeats`: a heading repeated above a later block keeps the wider heading above it ("General Fund" under "Funding basis" stays
  apart from the one under "Statutory accounts"), and a row of text names the block below it.
- `subtotals`: a line given again below as a subtotal of itself, whose second figure is skipped.
- `bodies` and `within`: sheets for bodies other than councils (above). A service's own `unit` (staff numbers, retirements).

## The tidy table, as built (2026-12-21)
`CouncilSpending` (`silver/spending.py`): 320,650 rows for the 51 workbooks, one per workbook, council, service and line.
What was zero for every council is left out. It adds about 74 MB to the database, and the first load takes about 45 seconds.
- `amount` is as returned, `comparable_amount` as if on today's form, `break_year` the year a figure's meaning changed.
  `service_is_total` and `measure_is_total` mark rows that add up others. The pack's `costs` say which lines make each LGBF cost.
- Each workbook is built and checked by itself. It's held back if a council, or a line that had figures, is missing, or a
  total doesn't match. An administrator can accept it on the Data page. Unknown names are left out, with a warning.
- Reissued workbooks replace their rows, and `amendments` keeps what changed.
- Shown on the **Spending** tab of 15 cost indicators. Read by flows ("Council spending in detail") and by Power BI (`CouncilSpending`).
- **Real terms** (`silver/prices.py`, user's request): the LGBF uses one inflation factor a year for every council and cost, so
  real divided by cash in its own files gives it exactly. `real_amount` and `real_comparable_amount` use it, and all 3,803 costs
  line up in real terms just as in cash. When the LGBF's figures change, factors are worked out and spending repriced (under a
  second). A year the LGBF doesn't cover, or whose costs don't agree on a factor, stays blank.
- **Per pupil, premises, 1,000 people and so on** (user's request): the Spending tab starts this way, with the indicator's own
  divisor, so the lines add up to its value. "Totals" shows £000. The tables for flows and Power BI hold totals only.
- Not done: any marking of differences from the LGBF (the next stage).

## What it adds
- **Why a cost is high:** staff or contracts, gross or income, teachers or other staff, and how much is
  school transport, meals or additional support.
- **ENV04a and ECON06 move with one-off capital projects.** Splitting running costs from capital shows
  whether a jump is a new road or dearer maintenance. The LGBF can't show that.
- **Support services are left out of nearly every cost,** and councils charge them differently, so
  comparing them is useful context.
- Agrees with the LGBF expenditure file already in bronze, so it can be checked against that too.

## When the files change
The user's priority for this source. Compared LFR 00 to 09 in 2017-18 and each year from 2019-20 to 2024-25:

- **Big redesigns:** between 2017-18 and 2019-20, then 2020-21 and 2021-22 (social work: 41 lines gone, 51 new).
- **Quiet since:** 2022-23 to 2024-25 only added lines. But those still **moved** others: 93 in social work in 2023-24.
- **Many changes are only spelling:** `Covid-19` to `COVID-19`, `and` to `&`, `Building Control` to `Building Standards`.
- **Some are real:** five adult client groups became one `Adult Social Care` in 2019-20.

### What the government publishes about changes
| Document | Where | Use |
|---|---|---|
| Guidance, "What's new in LFR" | PDF beside the workbooks each year | Says what changed, by row, and which returns are unchanged |
| `Changes` sheet | The blank return; also holds a hidden list for 2021-22 | The same in a spreadsheet, with reasons |
| `LGBF` sheet | The blank return | Official cells for each indicator. Compare it every year |
| [Time series notes](https://www.gov.scot/publications/scottish-local-government-finance-statistics-slgfs-2019-20-workbooks/) | PDF with the 2019-20 workbooks | Formulas to make 2011-12 to 2018-19 comparable with 2019-20, and how social work was regrouped |
| `Notes` sheet | Every workbook | Councils that couldn't give a figure, and breaks in the series |

**The guidance explains, but doesn't list everything.** It covers the form councils fill in, not the published
workbooks. For 2023-24 it says only LFR 23 changed, yet most workbooks gained lines. So always compare the files,
and use the guidance to explain what's found. Nothing for 2018-19 or 2020-21 was on their workbook pages.
The blank return's page is replaced each year, so **save the blank return and guidance to bronze every year**.

### How the app should cope
1. **Give every line and service a lasting identity** (`education.teachers`), separate from its name and row. A table
   records the name used in each year. Indicators and people's work use the identity.
2. **Compare every new or reissued file with the last** and sort each difference:
   - *Same:* only case, spacing, `and`/`&`, punctuation or year differ. Accept.
   - *Likely rename:* similar wording in the same section, **and** the figures agree. Suggest.
   - *Split or merged:* several lines add up to an old one. Suggest, with the total.
   - *New* or *gone:* no match. Ask.
3. **Use figures as evidence.** Each workbook repeats last year's gross, income and net in its validation block, so
   a renamed service can be checked against the year before. A reissued year can be checked line by line.
4. **Show an administrator one review page:** old name, new name, evidence, and the guidance's wording with its page.
   Accept all the sure ones in one click. Record the reason, who decided and when.
5. **Never guess silently.** Until a change is settled, that line stays out for the new year and the last good data stays.
   An unrecognised layout loads to bronze, changes nothing in silver, and shows on the home page.
6. **Mark breaks.** Where meaning changed, not just the name, keep separate identities, link them with the reason, and
   show a break in charts. Never join them into one trend.
7. **Prove it after every load** (built in December 2026, `silver/cost_checks.py`): rebuild the LGBF figures. If a rule that matched 32 councils stops matching,
   flag it before anyone uses the data. This catches a wrong match that looked right.

### Yearly prework, months ahead (agreed approach)
The blank return comes out long before the figures: the 2025-26 form is dated July 2026, councils return it by
23 October 2026, and the 2024-25 workbooks came out on 3 February 2026. **Tested: the blank 2025-26 form has the
same wording in the same cells as the published 2024-25 workbooks** for 905 of 906 lines in 15 returns, and every
service heading. (LFR 24, pensions, is a separate form and wasn't compared.)

1. **Each summer:** the app notices a new blank return, saves it, and shows on the home page that the form is out.
2. **Claude, when the user asks:** compare it with last year's, read "What's new" and `Changes`, check the `LGBF` sheet's
   cells, and write the matches and any breaks into a new [rule pack](rule-packs.md), with reasons.
   Test it, summarise the changes for the user, and release when they say so.
3. **When the workbooks are published:** the app checks them against that mapping. If they fit, it loads them by
   itself and checks the figures, which the blank form can't do. If not, the review page takes over.

So the review page is the safety net, not the yearly routine, and no language model is needed inside the app.
The same pack holds the past years.

Extend the existing mapping page and `automap.py` (choice, known name, best guess), which already work this way for columns.
Test by replaying history: load 2019-20, then each later year in turn, as if each had just been published.

## Replaying past years (2026-12-21)
`manage.py replay_lfr` reads each year from 2018-19 knowing only the names seen before it, as if just published. 58 workbooks:

- **No figure would have been wrong.** The replay first found 188: totals the app adds up itself, short of a part with a new
  name. They're now left out whenever a name isn't recognised.
- **34 load whole, 17 are held back, 7 load with small gaps.** Nothing has been renamed since 2022-23. 2019-20 was the worst
  (every return), then 2021-22 (social work, with 75 unknown names, and the summary).
- Planning 2020-21 would have loaded without half its figures and with a wrong ECON02. Now a workbook is held back if a gap
  touches an LGBF cost (`spending.gaps`), and any other unknown name sends a notice.

**What it means for the review page.** 289 unknown names had figures: 185 were lines or services we knew, 104 were new or to be ignored.
Suggesting a match by half wording (last heading counts 80%, the whole 20%) and half figures (1 - the sum of differences /
the sum of sizes, against the last year that had the line) puts the right one first for 166 of 185, and in the first three for 178.
Words alone gave 153 and figures alone 139. But new lines often look like old ones ("gross" and "after charges" score 0.93),
so **no score is safe to accept without a person**: always offer "It's new" and "Leave it out" beside the suggestions.

## Bronze
**Built 2026-12-21** (`bronze/lfr.py`), and simpler than first planned: only the original is saved, because every cell of
every sheet would be millions of rows, and silver can read what it needs from the original.
- Years come from the [collection page](https://www.gov.scot/collections/local-government-finance-statistics/), so a new
  one needs no guessed address. Each year's `/documents/` page lists its files.
- A file is known by its year and return (`lfr_2024-25_05`), taken from its name. Unknown files are saved too, under
  their own name, and marked "not recognised".
- gov.scot answers `If-Modified-Since`, so a quiet day is about 150 tiny requests and takes 12 seconds.
- Returns 10 and 22 stop after 2018-19, AG exists only for 2020-21, and 01 ELC starts in 2022-23.

First plan:
- Keep each workbook as published. It needs two new things: finding files from a page's links, and
  workbooks with many sheets (the reader allows one).
- Read every council sheet into cells: file, sheet, row, column, value. Keep it raw.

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
- Ask lgfstats@gov.scot for LFR SC by council, and for workbooks before 2017-18. Their notes say those must be
  requested.
- Are the 2010-11 to 2016-17 annexes detailed enough to be worth reading?
