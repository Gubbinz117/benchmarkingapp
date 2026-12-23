# To go through with the user at the end

The user's decision (2026-12-21): **don't stop for small things** such as figures that differ from the LGBF's. Log them here
while building each dataset. Once all the datasets are in, go through every item with the user, one dataset at a time.
Until then, leave the LGBF's figures as they are. For each item, say what differs, the likely reason, and the choices.

## LFR council spending
Costs rebuilt from the returns that differ from the LGBF's (cash, £000). The other 3,796 of 3,803 match in the first seven returns.

| Indicator | Year | Council | Return | LGBF | Likely reason (none confirmed) |
|---|---|---|---|---|---|
| CHN01 | 2017-18 | Edinburgh | 136,823 | 138,837 | Same gap as CHN02: one correction |
| CHN02 | 2017-18 | Edinburgh | 120,582 | 122,596 | As above |
| CHN01 | 2018-19 | Edinburgh | 158,732 | 151,299 | Same gap as CHN02: one correction |
| CHN02 | 2018-19 | Edinburgh | 135,381 | 127,948 | As above |
| CHN02 | 2024-25 | Aberdeenshire | 147,794 | 149,984 | The return was revised in June 2026 |
| ENV01a | 2024-25 | West Dunbartonshire | 2,744 | 2,244 | Exactly 500 apart: perhaps a typing slip |
| ENV03a | 2022-23 | Clackmannanshire | 0 | 777 | The return gives zero for street cleaning |


Social work and the summary, added 2026-12-21. CHN08a, CHN08b and CORP01 match for all 32 councils in all 8 years.

| Indicator | Year | Council | Return | LGBF | Likely reason (none confirmed) |
|---|---|---|---|---|---|
| SW01, SW02, SW05 | Every year | Highland | 0 (SW05 66 in 2018-19) | Its own figures | NHS Highland runs adult care there, so the council's return has none |
| SW02 | 2018-19 | Aberdeenshire | 11,531 | 5,881 | The return has nearly the same sum under both kinds of payment: perhaps entered twice |
| SW05 | 2017-18 | East Lothian | 15,441 | 16,270 | Unknown |
| SW05 | 2017-18 | Fife | 56,355 | 57,006 | Unknown |

- SW01 can only be rebuilt to 2020-21 and SW05 to 2018-19: the later detail for older people isn't published. The Spending
  tab shows a blank "Adds up to" for those years. Should SW05 keep its tab for just two years?
- 2017-18: staff costs for environmental services differ between LFR 06 and the summary in 20 councils (Fife 9,842 and 16,388).
  The form had no check on it then. Which should people see?
- 2018-19: the summary's all-councils sheet is £79,000 below its councils (South Ayrshire's council housing). Listed as
  known in the pack, so it doesn't hold the workbook back.
- "Children with a disability" (2017-18 and 2018-19) is a side column whose own totals often don't add up. Shown as published.
- Whether "Total planning" kept its meaning when building standards moved out of that heading in 2020-21.

The other returns, read whole (rules no. 3, added 2026-12-21). These are the publisher's own sums, not LGBF figures:

| Return | Year | Council | What | Likely reason (none confirmed) |
|---|---|---|---|---|
| 23 Reserves | 2017-18 | All 32 | "Total after statutory adjustments" doesn't equal its parts in the statutory accounts column | That year's layout defined the total differently |
| 23 Reserves | 2017-18 | Falkirk | Gain or loss on disposal of assets is 747, its parts add up to 1,047 | Unknown: perhaps a typing slip |

## Datasets not built yet
Their pages in this folder already note some differences (housing regulator, Ofcom, free personal care, welfare fund, council
tax and others). Copy each one here when its dataset is built.

## PHS (added 2026-12-21)
| Indicator | Year | Council | PHS | LGBF | Likely reason (none confirmed) |
|---|---|---|---|---|---|
| SW08 (numerator) | 2023-24 | Eilean Siar | 4,871 | 4,760 | PHS revised its figure after the LGBF took it |

## Housing Regulator (added 2026-12-21, explained by the correction logs the same day)
Rebuilt from each council's own Charter return, allowing only the LGBF's rounding. **Six of the seven are the regulator's
later corrections:** putting back the old value of the corrected field gives the LGBF's figure exactly (`rebuilds.explain`,
shown in the notes and on the Data page). The LGBF was published before the correction.
| Indicator | Year | Council | Rebuilt | LGBF | Why |
|---|---|---|---|---|---|
| HSN01b rent arrears | 2018-19 | Stirling | 10.58% | 11.38% | Arrears corrected 2,107,158 to 1,957,913, 31 Oct 2019 |
| HSN02 rent lost to empty homes | 2021-22 | Falkirk | 1.79% | 2.26% | Rent lost corrected 1,380,127 to 1,094,544, 28 Sep 2023 |
| HSN02 | 2022-23 | Angus | 2.02% | 4.33% | Rent lost corrected 1,284,153 to 598,336, 16 Jul 2024 |
| HSN02 | 2025-26 | Stirling | 1.35% | 1.58% | Rent lost and rent due corrected, 1 Oct 2026 |
| HSN03 homes meeting SHQS | 2013-14 | East Dunbartonshire | 57.4% | 81.7% | Homes meeting SHQS corrected 2,934 to 2,061, 19 Mar 2015 |
| HSN03 | 2021-22 | South Lanarkshire | 72.2% | 78.3% | Homes meeting SHQS corrected 19,838 to 18,299, 16 Nov 2022 |
| HSN03 | 2021-22 | Highland | 76.1% | 71.8% | **Not explained**: no correction is logged for Highland that year |

**Stock data, Fife Council 2019-20 (added 2026-12-21):** the regulator's file is inconsistent. Its homes add up to 10,676 by
type of provision (4,469 "general"), but 30,455 by size and 30,425 by dwelling type; 2020-21 has 30,597 for all three. Kept as
published, so Fife's general-needs homes look like they jump from 11,776 (all landlords) to 36,866.

## SEPA household waste, ENV06 (added 2026-12-21)
Rebuilt from SEPA's newest figure for each council-year: 442 of 448 match.
| Year | Council | Newest SEPA | LGBF | Why |
|---|---|---|---|---|
| 2020-21 | Angus, Clackmannanshire, Orkney Islands, Stirling | revised (Orkney 25.9%) | as first published (Orkney 23.4%) | The LGBF kept the 2020 rate as first published |
| 2022-23 | Dundee City | 33.8% | 35.6% | **Not explained.** The 2022 old-method figure is 33.8% too. Perhaps revised in the 2023 tables, which aren't published |
| 2022-23 | East Dunbartonshire | 51.8% | 48.6% | **Not explained**, as above |

## NRS population (added 2026-12-22)
Every population denominator checked matches exactly (5,096). **SW08's 75 and over isn't NRS's estimate**, for any year as
revised: Stirling 2025-26 is 9,641 in the LGBF, 9,724 at mid-2024 and 9,899 at mid-2025. Probably PHS's own figures or
NRS's before the 2022 census revisions. Not checked, so no notes; ask PHS or compare with an older NRS release.

## Nomis claimants, ECON12a and ECON12b (added 2026-12-22)
Every council matches in every year from 2010-11 to 2024-25. **2025-26 differs** for 31 councils (ECON12a) and 23 (ECON12b),
by about 1%: Stirling 1,440 in the LGBF, 1,435 now; Glasgow 22,155 and 21,870. No other month of 2026 matches, and March
2026 matches 1 and 9 councils, so Nomis has revised March 2026 since the LGBF took it. Explainable only once an older
version is saved: from now on each fetch is kept, so the next revision will show.

## Welfare Fund decision times, CORP09 and CORP10 (added 2026-12-22)
Each quarter's council table from its own release, the four quarters of a year added up (same day + next day ÷ all
for CORP09; up to 15 working days ÷ all for CORP10). Every year to 2020-21 matches exactly where all four quarters were
read. From 2021-22, CORP09 differs for 53 of 249 council-years (e.g. Aberdeen City 2022-23: 85.8% against 89%) and
CORP10 for 43 of 252 (mostly by a point, at the LGBF's rounding edge). Likely reason: counts are rounded to 5 and
councils revise earlier quarters, so the LGBF's own sums (from councils' returns) differ; not confirmed. 2019-20 and
2020-21 can't be rebuilt for one to three councils each (a quarter missing).

## Housing payments, CORP12 2021-22 (added 2026-12-22)
Spent ÷ total estimated funding from each year's Table 4. Every other year matches every council. 2021-22 differs for
all 32 by under 0.2 points: the LGBF's funding isn't a whole number of pounds (Stirling 906,927.36 against the
release's 907,003). Likely reason: the LGBF took 2021-22's funding from another source or worked it out; not
confirmed. CORP11's 33 differences are all explained by the release the LGBF used (March 2026, revised in June).

## Climate reports, CLIM03 to CLIM05 (added 2026-12-22)
Each council's report, section 3b, lines added up by what they are. CLIM05 (natural gas) 217 of 224 match; CLIM04
(every electricity line) 217 of 248; CLIM03 (petrol, diesel, cars, vans and lorries, and local buses from 2023-24)
180 of 247. Biggest: Shetland and Orkney 2024-25 CLIM03 (the LGBF about 13,000 and 10,800 tonnes higher: likely ferry
fuel, "Marine gas oil", but neither all nor none of it gives the LGBF's figure), North Lanarkshire 2019-20 CLIM05 (ours
18,600 higher), West Lothian 2020-21 CLIM05 (the LGBF 11,600 higher), East Lothian 2023-24 CLIM04 (the LGBF 3,500
higher). Likely reasons: reports amended after the LGBF took them, or lines the LGBF placed by hand; not confirmed.
Fife's 2024-25 report fills in the 2024-25 footprint (49,001 tonnes) but leaves its year as 0, so the footprint table
has no 2024-25 for Fife.

## Household survey, C&L05a/c/d and CHN10 (added 2026-12-22)
Each survey year's share satisfied, of those with an opinion, as a whole percent, averaged over the three latest
surveys (2024-25: 2022, 2023, 2024). Libraries, museums and sport match all or nearly all councils for 2014-15 to
2017-18 and 2024-25 (and libraries and museums 2025-26), but differ for about 30 councils in 2013-14, 2018-19,
2019-20, 2022-23 and 2023-24. No choice of survey years explains those; likely reason: the survey's figures were
revised after the LGBF took them; not confirmed. CHN10 matches the unrounded average for about 24 councils a year
before 2024-25, and the rounded rule for 30 of 32 since. 2023's Scotland-only "every answer" council sheets write
"Somewhat agree" and "Strongly agree" twice (for the disagree answers), so they're left out.

## Council Tax collection, CORP07 (added 2026-12-22)
In-year share from the newest release's Figure 3. 232 of 384 council-years match; 128 of the other 152 by under half a
point. Biggest: Orkney 2025-26 (91.5% against the LGBF's 96.3%), Orkney 2022-23 (95.5% against 98.8%), West
Dunbartonshire 2022-23 (92.7% against 94.8%), Dumfries and Galloway 2024-25 and Dundee 2025-26 (the release higher).
Likely reason: the LGBF takes councils' own figures at the time, and the release has since been revised; not
confirmed. The letters after councils' names mark years reported on a "line by line" accounting basis, not revisions.

## Planning tables 21 and 28 (added 2026-12-22)
Two of their five year blocks are labelled 2024/25 in the 2025/26 annual file, so which is which can't be told. Left
out of pack 1; a later file, or the publisher, may settle it.

## Children's social work, CHN09 (added 2026-12-22)
Looked after children in the community ÷ all, from each year's `Table 24` (`Table 3.3` before 2024-25). 2022-23 matches
all 32 councils, 2024-25 31 of 32. 2023-24 differs for 20 of the 27 that can be rebuilt, mostly by under one percentage
point (Argyll and Bute 77.6% against the LGBF's 81.5%). Likely reason: the LGBF took 2023-24 from figures revised or
provisional at another time; not confirmed. East Lothian 2024-25: 82.7% against 82.3%, as in the study.
- 2023-24 can't be rebuilt for 5 councils (Eilean Siar, Fife, Orkney, Shetland and Stirling: at
  least one placement cell is suppressed).

## Free personal care, SW03a (added 2026-12-22)
Personal care at home ÷ (that + care home residents), 65 and over, from the newest workbook's Tables 6a and 1a. Every
council matches from 2017-18 to 2020-21. From 2021-22, 118 of 160 differ by more than the rounding to 10 allows (e.g.
Aberdeen City 2023-24: 54.1% against 52.8%; Orkney 2021-22: 56.5% against 63.2%). Likely reason: the LGBF uses another
return or date for these counts from 2021-22 (perhaps the quarterly tables, not read yet); not confirmed.

## School exclusions, CHN20a (added 2026-12-22)
Cases per 1,000 pupils from the newest exclusions workbook's Table 2.1b, which rounds to one decimal place (allowed
for), and 2012-13's LGBF figures are whole numbers (allowed for). 237 of 249 match. 12 differ by more: seven in 2010-11
(e.g. Aberdeen City 61.9 against 62.09), Clackmannanshire 2014-15 (48.0 against 48.3), Argyll and Bute and Shetland in
2020-21 (14.06 against 14.25; 4.25 against 4.55), Orkney and the Borders in 2022-23 (15.02 against 15.38; 8.78 against
8.92). Likely reason: the LGBF took the figures before a later revision (2022-23 was corrected in April 2025); not
confirmed. CHN04 to CHN07, CHN11, CHN13a/b, CHN14a/b and CHN19a all match exactly.

## LGBF year labels not confirmed (added 2026-12-21)
These keep the LGBF's own label, marked "period not confirmed", until a source proves which period they cover.
| Indicator | Years | Why |
|---|---|---|
| ECON11 (GVA per person) | all | Calendar years by the metadata, but no study has matched the ONS file yet |
| ECON08 (broadband) | to 2022-23 | The LGBF changed Ofcom release and premises between years; only 2023-24 to 2025-26 are proved |
| C&L05a-d, CHN10, ENV07a-b | 2018-19 to 2023-24 | The three-year windows shifted around the COVID gap; no rule fits |

## Homelessness, staff and rates: not read yet (added 2026-12-23)
No mismatches: none of the three is behind an LGBF indicator. What isn't read, for a decision at the end:
- Homelessness tables 47 and 48 (unsuitable accommodation breaches, households not offered accommodation): quarters
  written "2023-24 Apr-Jun", and only the councils that had any. Homelessness years before 2022-23 for the breakdowns
  (earlier years' pages aren't at the same address), and the half-yearly updates.
- Staff by service (Joint Staffing Watch) isn't published as tables; staff by organisation is read instead.

