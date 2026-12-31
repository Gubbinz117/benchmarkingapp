# Changelog

## 0.11.0 (2026-12-31)

What to try: **Appearance** in the sidebar (pick a style, colour and fonts); the report designer (everything
without code, chart look under each chart's Look heading, snippets under Add); a flow with the new blocks
("Find a block" searches them); Connect, where tokens and the address now show whole with a Copy button.
Nothing to change in Portainer. 0.10.3 was never put live, so its change comes with this one: the old SSD
volume is no longer used.

- **Appearance: your own look for the site** (sidebar → Appearance). Pick one of the ten styles websites use most:
  Fluent (the standard), Material, Minimal, Flat, Glass, Soft, Neo-brutalist, Corporate, Editorial or Retro. Then
  choose light, dark or your device's setting, an accent colour (ten ready-made or your own), the background,
  the sidebar, fonts for text and headings, text size and corners. Changes show straight away and follow you
  to any device; nobody else's view changes. Text stays readable whatever colour you pick.
- **Scroll bars match the look**: slim and rounded as standard, and in each style's own shape and colours.
- **Fixed: tokens, the API address and the two-step sign-in key showed one character per line** on the Connect
  and two-step pages (a chart style shared their name). They now show whole, each with a Copy button.
- **Flows: nearly everything pandas does to a table, as blocks** (no code needed; formulas stay as the extra):
  - **New blocks**: Keep rows by position, Random sample, Remove rows with blanks, Reorder columns, Replace values,
    Tidy text, Take part of the text, Date parts (incl. financial year), Quick calculation, Conditional column
    (if this then that, without a formula), Group numbers into bands (quartiles, equal bands or your own), Running
    total, Moving figure, Value from another row, Number the rows, Figure across columns, Rescale (z-score, 0 to 1,
    index to 100), Count each value, Swap rows and columns, Describe the columns, Correlation.
  - **More in the old ones**: filter by "between", "not one of", "ends with", a pattern or a formula; joins that keep
    only matching or only unmatched rows, right and cross joins; append with only shared columns and a "came from"
    column; group by standard deviation, quartiles, most common or joined text; fill blanks by interpolating, mean,
    median or most common, within groups; change several columns' type at once, also to dates; rename with a prefix,
    suffix or tidy names; split text into columns or rows; keep the last or no duplicates; sort blanks first.
  - **About 40 new formula functions**, among them dates (`financial_year`, `add_months`, `format_date`), text
    (`title`, `split_part`, `text_between`, `first_number`) and numbers (`percent_change`, `divide`, `clamp`).
  - **Easier editor**: "Find a block" search (also by other tools' words, like vlookup or melt), an "Insert a
    function" list and operator buttons for formulas, values suggested from the data, notes on blocks, Duplicate,
    and "Show rows" that follows the block you choose.
  - Text now sorts ignoring capitals.

- **The report designer, redone so everything can be done without code** (code stays as an option):
  - **Data in text as chips.** "+ Data" puts in a value from the data, a summary of several rows (average, median,
    total, lowest, highest, count), a calculation between columns, a report value or a page number. Click a chip to
    change it. Numbers get a format chosen by name (pounds, percentages, decimal places) or your own pattern.
  - **Formatting in text**: bold, italic, underline, crossed out, raised, colour, bullet and numbered lists, links.
  - **Rules tab**: show something only when a condition holds (such as when a figure is missing), and change its
    colour, fill or weight when another holds. Table columns have their own rules, for red and green cells.
  - **Menus instead of typed codes**: filters ("is more than", "contains", "is blank" and others) with a list of the
    column's values to pick from, "this page's value", chart axes from a number or a column, the grey range from two
    columns, dashed periods picked from the data.
  - **Style tab**: font, letter and line spacing, capitals, wrapping, text columns, fill fading to a second colour,
    opacity, border style and sides, round corners, space on each side, shadow, turning. Ready-made styles (title,
    heading, caption, card, banner and more). Tables: heading text colour, stripe colour, lines, cell spacing.
  - **Chart look**: title, axis titles (with data in them), text size and colour, gridlines across, up, both or
    none and their colour, axis lines, roughly how many steps, turned labels, a plot background, legend at the top,
    bottom, right or none, smooth, straight or stepped lines, stacked lines or bars, bar width, a value on each point.
    Each series: line width, solid, dashed or dotted, points (circles, squares, diamonds, triangles, crosses) and
    their size, a fill below, opacity. New kinds: points only, pie and ring (with the total in the middle, and slice
    colours to choose). Charts that weren't changed look exactly as before.
  - **Snippets listed by name** on the left under Add: click one, or drag it onto the page.
  - **Report style** on the report page: font, text colour and the report's own colours, offered first wherever a
    colour is chosen.
  - **New things to add**: heading, figure, list (a line for each row), box, line, page number, icons.
  - **Working on a page**: settings in tabs (Content, Data, Style, Rules, Layout); choose several things (Shift-click
    or drag a box) to line them up, space them evenly or style them together; copy and paste, also between pages;
    right-click menu; copy and paste a style; hide or lock things in the list on the left, rename them, drag to
    reorder; a grid to snap to; drag something from the left onto the page. "Keys" lists the shortcuts.

## 0.10.3 (2026-12-28)

The app no longer uses the old volume on the SSD: its data has been on the HDD since 0.10.2. **After Pull and
redeploy**, remove the old volume in Portainer: **Volumes**, tick the one named after the release stack ending in
`_data` (it shows as Unused), then **Remove**. That frees its space on the SSD.

- The app's `/data` is now only memory, as the collector's is, so nothing can be written to the SSD there.

## 0.10.2 (2026-12-28)

Nothing to change in Portainer: the new settings default to the HDD folder already used for backups. Pull and
redeploy **both** stacks. **The first start is slower**: the app moves its database to the HDD (it needs free space of
twice the database's size there). Its log says "Moving the data…", then "Moved: … checked". Portainer may show it as
starting until then. **What to check:** the app opens with all your data, and the Health page's disk is the HDD.

- **Nothing bulky on the SSD.** The app's database, Tailscale's state and both apps' temporary files are on the HDD
  (`benchmarkingapp/data` in the backup drive's folder). Without the drive the app waits for it rather than write to the
  SSD, as the collector does. The old volume is kept, unused, for going back; a later release lets you remove it.
- Docker's own logs of both containers are capped at 30 MB each (`LOG_MAX_SIZE`, `LOG_MAX_FILES`).
- **Housing Regulator**: its 2019-20 to 2024-25 corrections log is found again (the page wrote its years with "to").
- Pages not published yet (next year's) are no longer logged as warnings.

## 0.10.1 (2026-12-24)

Everything in 0.10.0 (below, never live), and logs that say why something failed. Nothing to change in Portainer.
**What to try:** open a container's log in Portainer: each line now has its time, level and process (web,
run_scheduler, run_jobs or run_collector). Pull and redeploy the collector too.

- **Logs say where, what and why** for every failure: downloads name their address and reason at each try, GitHub's own
  explanation is kept, the collector names what failed at the end of a check and how long a source has been out of
  reach, the link between the app and the collector says why it refused or got no answer, notices and emails say why
  they weren't sent (never the address), failed flows, PDFs and API queries are logged, and a stopped process is
  named with its exit code.
- **The same notice waiting goes once**: repeated notices queued before they were sent are merged.

## 0.10.0 (2026-12-24)

Nothing to change in Portainer. The first start after the update upgrades the database (a backup is made first). **What
to try:** open your council: the overview's summary cards, "Most alike in the figures" and the plain words under each
name; click any figure for its map; on a topic, Per person; a card's menu to download its figures or copy its chart;
type in Search at the top of the menu; Save this view; "Report for … as a PDF"; Health in the menu (administrators);
New flow's ready-made flows; Sources and data, Revised figures.

- **Deep links**: every page's state is in its address (council, topic, years, comparisons, chart or table, an open
  panel, a card), so a link opens exactly what you saw. "Copy link to this view" in the menu.
- **Search everywhere**: councils, topics, indicators, source tables and figures, and your own flows, datasets, reports and groups, as you type.
- **Saved views**: save any page with its filters under a name; they're listed in the menu.
- **Your council by default**, breadcrumbs and back links.
- **Council overview**: best and furthest behind in the family group, biggest changes in rank, the gap to the family
  median, the direction over three years, unusual figures, and the five councils most alike in the figures. Every
  chart card says how the council compares.
- **Plain words**: what each indicator is, in the publisher's own first sentence.
- **Downloads**: any card's figures as CSV or Excel, with the source and its terms; its chart as a picture or copied for slides.
- **Units on hover**, and the sources' flags in plain words (provisional, revised, confidential…).
- **Per person** for every source's money (per person) and counts (per 1,000 people).
- **Maps**: every drill-through shows every council shaded by the figure.
- **One-click council report**: the condensed ready-made report as a PDF from the council page.
- **Ready-made flows** to start from: over time, years across, gap to the family median, ranked, change since last year.
- **Revised figures** for every source: each figure a newer version of a file changed.
- **Health** (administrators): sources, names to settle, storage and backups, jobs, and messages on one page.
- Faster first load (cards read ahead after each build, pages sent compressed) and an accessibility pass.

## 0.9.14 (2026-12-23)

0.9.13's changes, below; its image was never published (gov.scot refused GitHub's build machine during the
image's own test, which now uses a source on another site).

## 0.9.13 (2026-12-23, not published)

Nothing to change in Portainer. **What to try:** open a council's Housing Services topic and pick Homelessness
statistics in the source filter; then Corporate Services, Public sector employment; then Economic Development,
Non-domestic rates. The first daily check after the update downloads the files.

- **Homelessness** by council: applications, rough sleeping, assessments, temporary accommodation (households,
  children, by type, time spent, entering and leaving), outcomes, housing support and more: 43 tables, most from
  2002-03, each year's breakdowns from 2022-23.
- **Council staff**: each council's headcount and full-time equivalent every quarter since 2019, beside every other
  public body's.
- **Non-domestic rates**: each council's business rates income from the gross amount payable to what it pays into the
  national pool, and every relief (small business bonus, charity, empty property and the rest), each year from 2009-10.
- Large pound figures on council pages are shown in £ millions, so they fit their columns.

## 0.9.12 (2026-12-23)

Nothing to change in Portainer. **What to try:** click any figure, such as a value on an indicator's Results tab or a
year's figure on a council's page, and a panel opens: that figure over time, and the group's councils over the years.
Switch the group at its top. Right-click a figure for its menu.

- **Drill through from any figure.** On the home page's results, the Results tab, every topic of the council page
  (Overview, the LGBF's and other sources' cards, and Spending), and the Detail and spending tables and charts, hover over a figure to see it can be opened. A click opens a panel beside the page: that figure over time
  for the council, against its group's median, range and Scotland's median, and a table of the group's councils over
  the years, highest first in the period you clicked, with the medians. Switch the group in the panel (family groups,
  all councils, your own groups). Right-click a figure for the same, to open it on its own page, or to copy it.

## 0.9.11 (2026-12-23)

Nothing to change in Portainer. **What to try:** open an indicator, such as CHN 17 (children's development) or SW 08
(delayed discharges), and its **Detail** tab. Change the breakdown and the group, and switch between Chart and Table.
Then a cost indicator, such as CHN 01, and its Detail tab: pick a part of the cost to compare.

- **An indicator's Detail tab** (replaces Spending). For an indicator rebuilt from another source, it shows that
  source's data behind the figure: broken down by any of its breakdowns (developmental area, deprivation, reason
  for delay...), as a figure or a share, for your council against your family group's and Scotland's medians, for
  every council in the group side by side, and over time. Choose the period, the group (family, all councils or
  one of yours) and the breakdown. For cost indicators, the spending page now also compares the same parts of the
  cost across the group's councils for a year.
- **Chart or table** on the Detail tab: a Chart / Table switch at the top. The charts: your council's dot on the
  group's range with both medians, part by part; the group's councils as bars for one part; and your council over time
  against the group's median, range and Scotland's median. Charts are the default.
- **Charts for spending too**: a cost indicator's Detail tab gets the same switch. Its parts as bars beside the group
  median's, on one scale; the group's councils as bars for any part; and your council over time for any part.

## 0.9.10 (2026-12-23)

Nothing to change in Portainer. **What to try:** My datasets → a new flow → Read → "Another source's table" →
a Care Inspectorate table, then a Filter for your council and Save dataset. Read the LGBF's figures and look for
the `period_shown` column.

- **Flows read every source's tables.** A Read block's new choice, "Another source's table", gives any table on the
  Data map (the Care Inspectorate's services, SEPA's waste, Nomis's claimants...): one row per figure, with the
  council, the source's own period, the period in words, the measure and a column for each breakdown. 0.9.8 said
  you could build datasets from the Care Inspectorate's tables: only now can you. A flow that reads one runs again
  when that table is updated.
- **True periods in flows.** The LGBF's figures and averages have a `period_shown` column, such as "March 2025" or
  "2024", beside the LGBF's year label. The council page's From and To say "2017 (or 2017-18)".
- The logs say more about notices: where each was asked for, when it's sent, and what the collector remembers
  having told. About 20 "Can't share" notices reached the phone at once on 2026-12-23; the next time, the log
  shows why.

## 0.9.9 (2026-12-23)

Nothing to change in Portainer. **What to try:** after Pull and redeploy on both stacks, the collector's next check
shares the Welfare Fund and household survey histories with no failure notice.

- A newer reading engine no longer rebuilds every table: only the rule packs that use it. 0.9.8's upgrade rebuilt
  every table after the redeploy, so pages were slow until it finished.
- The collector can share the Welfare Fund's and the household survey's history: three of their files have web
  addresses over 500 characters, which the history's index refused. It now takes up to 2,000.

## 0.9.8 (2026-12-23)

Nothing to change in Portainer.

**What to try:** People → Demo link → Turn on, then open `/demo/` in a private window and press Look around.
Under Sources and data → Removing someone's details, search for a childminder to see what's held (don't remove
anyone unless you mean it). The Care Inspectorate's tables are on the Data map.

- **A demo link.** Under People → Demo link, an administrator can let anyone look around without an account. It's off
  by default. When it's on, `/demo/` (and the sign-in page) offers a **Look around** button: each visitor gets a
  temporary account of their own for 2 hours, then it's removed with everything they made. Visitors can try
  everything an ordinary user can, with their own copy, but not account settings, API tokens, picture uploads or data
  checks. At most 20 at once. Turning it off ends every visit.

- **Care Inspectorate: every registered care service.** Its Datastore is checked daily: each March since 2015 and
  every month since November 2025. The clean tables keep each service's kind, provider type, places, staff and grades
  by registration number, never names or contacts. Find them under Data map, or build datasets from them.
- **Removing someone's details.** The Datastore names managers and gives contacts, and childminders are people
  working at home. Under Sources and data → Removing someone's details, an administrator finds a service, sees what's
  held, and removes it from every saved file and from each new one before it's saved. The collector is told too.

## 0.9.7 (2026-12-22)

- **Sharing history is on for every source by default.** The collector's `SHARE_HISTORY` now takes `all`, which is
  also its default: every source under the Open Government Licence. Sources with other or unclear terms (so far the
  climate reports, `ccr`) are shared only when named, so `all,ccr` shares everything. `none` turns sharing off.
- In the collector's stack, set `SHARE_HISTORY` to `all,ccr` (it's `lgbf,lfr` now). Its first run then uploads every
  saved file to the repo's releases (about 1.5 GB, a file a second). What's shared can't be recalled.
- Includes everything in 0.9.6 and 0.9.5.

## 0.9.6 (2026-12-22)

- **Every source follows the same steps in the collector.** Until now the collector watched only the LGBF's files for
  layout changes. It now also saves and reads every other source (Public Health Scotland to the climate reports) each
  day, with the newest rules. When a file changes, it drafts the next rules as a pull request, as it does for the LGBF:
  - a renamed column is settled by itself when its figures are the same as before, and so is a council's new spelling;
  - a new column nobody uses is left out;
  - anything else (a table it can't find, new kinds of breakdown, figures that don't prove a change) waits for you on
    the To settle page, from the Data page, and in a draft pull request.
- **Any source's history can be shared.** `SHARE_HISTORY` in the collector can name any source as well as `lgbf` and
  `lfr`, and a new install loads a source's shared files before that source's first download.
- What to try: nothing changes in the app itself. After updating the collector, its first daily run downloads every
  source's files once (about 1.4 GB, most of it the climate reports) and its log should say each source's rules
  "cover every file".
- Update the collector's stack too (it pins the same version). A new optional collector setting, `COLLECT_SOURCES`
  (`all` by default), chooses which sources it watches. Nothing else to change in Portainer.

## 0.9.5 (2026-12-22)

- **Councils' climate change reports (Sustainable Scotland Network).** Every council's yearly climate change duties
  report since the 2014-15 pilot, kept whole: each council's own carbon footprint by scope for every year since its
  baseline (from 2005-06 for some), and its emissions line by line as the council wrote them, with the kind of source,
  scope, amount used and its unit, the emission factor and tonnes of CO2 equivalent. Councils → Tackling Climate
  Change shows the footprint beside Scotland's median.
- Checked against the LGBF: CLIM05 (natural gas) matches 217 of 224 council-years, CLIM04 (electricity) 217 of 248
  and CLIM03 (road transport) 180 of 247. The differences are noted for review; the LGBF's figures stay.
- **Scottish Household Survey (Scottish Government).** Every council-level table of its topic releases since 2023:
  satisfaction with schools, local health services, sport and leisure, and libraries, museums and theatres; being treated
  with dignity by health services; views of the council (high-quality services, listening, influence); and the
  cultural engagement tables (attendance, participation, what limits it, views on culture). Each by year since
  2007/2008, and by sex, age, deprivation, disability, ethnicity and more for each survey year. 110 tables. Councils →
  Culture & Leisure, Children's, Adult Social Care and Corporate Services.
- Checked against the LGBF: C&L05a (libraries), C&L05c (museums), C&L05d (sport and leisure) and CHN10 (schools) are
  each year's share satisfied (of those with an opinion), averaged over the three latest surveys. They match every or
  nearly every council from 2014-15 to 2017-18 and from 2024-25; the years around the COVID gap differ, and are noted
  for review. The LGBF's figures stay.
- **Planning applications (Scottish Government).** The newest annual Planning Application Statistics, five years side
  by side, by planning authority (councils and the two national parks): decisions and average times for every kind of
  application, with and without processing agreements and legal agreements, local reviews, appeals, enforcement, and
  the shares approved and delegated. Councils → Economic Development.
- Checked against the LGBF: ECON03 (local business and industry applications, weeks) matches every council in every
  year from 2021-22 to 2025-26 (153 of 153).
- **Council Tax collection (Scottish Government).** The share of each year's Council Tax collected in that year, and
  collected to date, by council since 2014-15. Councils → Corporate Services, beside CORP07.
- Checked against the LGBF: CORP07 matches 232 of 384 council-years; the published table is often a little different
  from the LGBF's (128 of the other 152 by under half a point). They're noted for review; the LGBF's figures stay.
- **Scottish Welfare Fund and Discretionary Housing Payments (Scottish Government).** Every quarterly Welfare Fund
  release since 2018 and every yearly housing payments release since 2017-18, by council: applications, awards and the
  share awarded, monthly spending, repeat applications and awards, yearly budgets and spending since 2013-14, how long
  Community Care Grants and Crisis Grants took to decide each quarter, applications by reason, and housing payments'
  applications, decisions, awards, funding and spending. Councils → Corporate Services, beside CORP09 to CORP12.
- Checked against the LGBF: CORP11 (budget spent) matches or is explained by the release the LGBF used for all 416
  council-years; CORP12 (housing payments funding spent) matches 256 of 288, all but 2021-22; CORP09 and CORP10
  (decision times) match 196 of 249 and 209 of 252, every year to 2020-21 exactly. The rest are noted for review.
- **Health and social care integration indicators (Public Health Scotland).** All the national integration
  indicators by partnership: survey results on care and support, premature deaths, emergency admissions, bed days and
  readmissions, the last six months of life at home, falls, care service grades, care at home, delays leaving hospital
  and spending on emergency stays. Councils → Adult Social Care Services. SW06 matches every council in every year
  (192 of 192).
- **School statistics (Scottish Government).** Five publications by council: school leavers' qualifications and
  destinations (since 2009-10), Curriculum for Excellence levels by stage, subject and deprivation (since 2016-17),
  attendance and absence by sector, reason, stage, sex, support needs, ethnicity, English, deprivation and free school
  meals, persistent absence, exclusions by sector, reason and pupil group (the series since 2007-08), and looked after
  children's attendance, exclusions, qualifications and destinations. Councils → Children's Services.
- Checked against the LGBF: 13 indicators (CHN04 to CHN07, CHN11, CHN13a/b, CHN14a/b, CHN19a/b, CHN20a/b), 3,231 of
  3,243 figures match. 12 of CHN20a's older figures differ; they're noted for review.
- **Greenhouse gas emissions (DESNZ).** Every council's emissions each year since 2005, by sector (industry, homes,
  transport, land use, farming, waste and their parts): all greenhouse gases, carbon dioxide, methane, nitrous oxide,
  and carbon dioxide within councils' influence, with per person and per km². Councils → Tackling Climate Change.
- Checked against the LGBF: CLIM01 and CLIM02 match every council in every year from 2010-11 to 2024-25 (960 of 960).
- **Broadband and mobile coverage (Ofcom).** Every release on Ofcom's site, September 2022 to July 2026, by council:
  the premises (all, and homes) that can get each broadband service, full fibre take-up, broadband speeds and data use,
  and mobile coverage by service, place and number of networks (2023's 5G too). Councils → Economic Development.
- Checked against the LGBF: ECON08 matches every council from 2021-22 to 2025-26 (160 of 160), with the release and
  premises type the LGBF used each year. Earlier years' releases aren't on Ofcom's site.
- **Free personal and nursing care (Scottish Government).** Every council's care home residents, self-funders, care at
  home clients, hours and spending, for people aged 65 and over and 18 to 64, every year in the release (since 2016-17).
  Councils → Adult Social Care Services.
- Checked against the LGBF: SW03a matches every council from 2017-18 to 2020-21. From 2021-22 most councils differ by
  more than the publisher's rounding allows; it's noted for review.
- **Children's social work (Scottish Government).** Looked after children by placement, by sex, age, ethnicity and
  disability, and by destination on leaving care (2022-23 to 2024-25); continuing care (since 2020-21); and children on
  the child protection register, number and rate, since 2014, and by age. Councils → Children's Services.
- Checked against the LGBF: CHN09 matches every council in 2022-23 and 31 of 32 in 2024-25. 2023-24 differs slightly
  for most councils; it's noted for review.
- **Participation of 16 to 19 year olds (Skills Development Scotland).** Every council's share in education,
  employment or training, by age, sex, ethnicity, disability and deprivation, with counts, every year since 2016.
  Councils → Children's Services. CHN21 matches every council in every year (352 of 352).
- "All, added up" shows no figure where the publisher hid one of the parts, rather than a total that's too small.
- Breakdowns whose parts overlap (such as ages beside their total) are no longer offered "All, added up", and choices
  keep the publisher's order.
- **Children in low income families (DWP).** Every council's children in relative low income after housing costs, and
  relative and absolute before housing costs, as counts and shares, from the newest release (2021-22 on) and the
  2015 to 2024 release (2014-15 on). Councils → Children's Services.
- Checked against the LGBF: CHN24 matches every council in 2023-24 and 2024-25 (64 of 64). Earlier years of CHN24
  came from End Child Poverty's estimates, not DWP's, so aren't checked.
- Long time series fit wide screens better: figures are rounded to suit their size, and the LGBF's year labels under
  each column no longer run into each other.
- What to try: a council's topics with the source chips: Tackling Climate Change (DESNZ and climate reports),
  Children's Services (school statistics, child poverty, looked after children), Economic Development (planning,
  Ofcom, participation), Corporate Services (Council Tax, the Welfare Fund), Adult Social Care (integration indicators,
  free personal care) and Culture & Leisure (the household survey). The Data map shows every new table.
- The first start after updating fetches each new source's files and builds their tables once. It takes a while
  (the climate reports alone are about 1 GB, kept whole) and needs about 2 GB more space on the data volume. Nothing
  to change in Portainer.

## 0.9.4 (2026-12-22)

- **Every source in its topic.** The council page has no "Other sources" tab any more: each topic (the service areas,
  and a new Population topic) shows the LGBF's indicators and every other source's tables together. Choose a source
  above the charts to see only its figures; each chart says which source it's from. The LGBF is one source among them.
- **Charts for wide screens.** Charts fill the page's width and line up with the table below them: each point sits
  above its year's column. Each source table has its own choices (measure, breakdowns, months) on its card.
- **Population from National Records of Scotland.** Every council's and health board's population by sex and single year
  of age, every year since 1981, as NRS has revised it; Scotland's since 1855. Councils → Population. The LGBF's
  population figures are checked against it: all 5,096 match exactly (twelve indicators, every year).
- **Council spending per person.** On a council's Council spending tab, choose **Per person** beside Total: every line is
  divided by that year's population, as the LGBF does (mid-2024 for 2024-25). Counts such as staff are per 1,000 people.
- **People claiming unemployment benefits (Nomis).** Every council's claimant count, every month since January 1986, by
  sex and every age band, and Nomis's claimant rates: Councils → Economic Development. Monthly tables show March of each
  year, as the LGBF does, or choose **Every month**.
- **Low pay (earnings survey).** Employees paid less than the real living wage, and the living wage or more, in
  thousands and as a percentage, each year since 2012, also in Economic Development. Provisional and revised years are marked.
- Checked against the LGBF: low pay (ECON07) matches all 372 council-years. Claimants (ECON12a, ECON12b) match every
  council in every year to 2024-25; 2025-26 differs because Nomis has since revised March 2026.
- The collector retries GitHub's passing faults when sharing history.
- What to try: a council's Economic Development and Population topics, the source chips, and a wide window.
- The first start after updating rebuilds every source table once (new reading rules), and fetches Nomis's claimant
  files (about 100 MB, once a month after that). Nothing to change in Portainer.

## 0.9.3 (2026-12-21)

- **Housing: every landlord's homes, and why figures differ.** The Housing Regulator's stock data is now read: every council's
  and housing association's homes in each council area since 2019-20, by type, size, age and rent. On the Councils page,
  Other sources, choose "Social landlords' homes by council area": counts are added up over all landlords in the council
  area, or pick one landlord.
- The regulator's **correction logs** are read too. Where the LGBF's housing figure differs from the regulator's, the note now
  says when the regulator corrected it and from what. The app checks each one: putting back the old value must give the LGBF's
  figure exactly. Six of the seven differences are explained this way; Highland 2021-22 isn't.
- Try: Councils → Other sources → the homes table. Then Sources and data → Scottish Housing Regulator, to see the reasons.
- **Household waste from SEPA.** Every council's household waste each year since 2011: generated, recycled, landfilled,
  carbon, per person, and by material and route to 2021. Also 2020 and 2024, which SEPA's own yearly tables lack, from the
  revisions and the next year's tables, and Scotland's figures for every year by waste category.
- The LGBF's recycling rate (ENV06) is checked against SEPA: 442 of 448 council-years match exactly. Four more are SEPA
  revising its 2020 rate after the LGBF took it, and the note says so.
- Try: Councils → Other sources → "Household waste by council" or "Household waste by material and route".
- The new files are fetched at the next morning's check, or straight away with Sources and data → "Check for new files now".

Nothing to change in Portainer. Redeploy the collector stack too: it names the same version.

## 0.9.2 (2026-12-21)

Nothing to change in Portainer. Redeploy the collector stack too: it names the same version.

- **New layout: council first.** The sidebar now has **Councils**, **Data map** and **My groups**.
  - **Councils** shows one council's figures from every source, topic by topic: each LGBF service area, council spending
    (every return, service and line) and the other sources. Each figure is a chart and a table over a range of years
    (From and To), beside what you choose to compare with: Scotland, the family group, your own groups and other councils.
    Your choices stay as you move between councils.
    Scotland and family groups are the **median** of their councils, as in your own LGBF report, not the published averages.
  - **My groups**: make your own sets of councils, such as neighbours, and compare with their median.
  - **Data map**: every source and table, and how they join on councils and periods, as a diagram and as a list.
  - The charts look like the condensed report's line charts, with the family group's lowest-to-highest range as a grey band
    behind the lines (also a row in the table). Dashed lines mark years an indicator says aren't comparable, as in the report.
  - Try: Councils, pick yours, add a council and a group, then change the years.
- **True periods everywhere.** The indicator pages and the ready-made report now show the period each figure
  really covers (such as 2024, March 2026 or 2023 to 2025), with the LGBF's own label beside it where it differs.
  Existing reports pick this up on their next run; the LGBF's label is kept in a new `lgbf_year` column.
- **Where other sources disagree.** A note now sits beside an LGBF figure when another source, or the council's
  own spending returns, gives a different figure. The LGBF's figure is always shown as published.
- The **Overview** links straight to your council's topics on the Councils page.
- **New source: the Scottish Housing Regulator.** Every council's and housing association's yearly Charter return since 2013-14,
  450 measures each: tenant satisfaction, repairs, lets, evictions, rent and more, beside the LGBF's housing indicators. It
  checks four of them and finds seven figures the regulator has corrected since.
- **Fixed: years that weren't really years.** The LGBF labels every figure with a financial year, even where its source counts a
  calendar year (waste, emissions), a month (claimants: March), a day (early years: 31 December) or pooled surveys
  (satisfaction: three survey years). Each figure now shows the period it really covers, such as "2024 (LGBF 2024-25)" or
  "2022 to 2024 (LGBF 2024-25)". The figures themselves don't change. Where the period isn't confirmed, it says so.
- **New: other sources, read whole.** Public Health Scotland's child development reviews (by council, sex, deprivation and
  age at review) and delayed discharges (bed days and census counts, every month since 2012) are fetched daily and listed on
  the Data page under Other sources, with how well they rebuild the LGBF's CHN17 and SW08. They're in the API too.
  Each source keeps its own periods: a month stays a month, a calendar year stays a calendar year.
- **New: every council spending return is read.** Central and support services, housing outside the housing account, trading
  services, the Council Tax account, memorandum items, reserves, the statutory accounts, COVID-19 grants paid as agent and pension
  funds now load as figures too, for every year since 2017-18 (LFR rules no. 3). None of them shows "Not loaded" any more. Pension
  funds are listed by fund, not by council.
- **New: early warning from each year's blank form.** The government publishes the blank return months before the councils'
  workbooks. The collector now reads it, and any line or service the rules don't know appears in To settle straight away, with the
  guidance for its row. There are no figures yet, so nothing is ever settled from the form alone. The 2025-26 form has none: the
  rules already know all of it.

## 0.9.1 (2026-12-21)

- **New: the evidence for each new name.** The page shows what the government's guidance says about a line, with a link to that page
  of the PDF, last year's description of the likeliest matches, some councils' figures for both years, where to find the line in
  the workbook, and which LGBF costs it affects. It warns when a name may be only part of a bigger line.
- **New: ask Claude by copy and paste.** Copy the questions, paste the reply, and the answers are filled in with their reasons for you to
  check. No key or account link is needed, and nothing is saved until you save it.
- **New: the collector settles a name by itself** when the guidance says outright what it replaced and the figures agree. You see
  the sentence it relied on, can undo it, and still merge the pull request.
- **Safer:** the collector rebuilds the LGBF's costs with new rules before it offers them to anyone.
- **New names is now called To settle.** It also lists files held back and rules waiting, so everything that needs you is in one place.
- Nothing you must change in Portainer. If you skipped 0.9.0, see its notes below for linking your own collector.

## 0.9.0 (2026-12-21)

- **New: say what a new name is.** When a publisher renames or adds a line, **Data > New names** shows it with its likeliest
  matches. Choose one, "It's new" or "Leave it out", and the figures load.
- **New: check rules before the collector makes them.** Link the app to your own collector and every draft waits for you on the
  same page. The collector makes the key itself: copy it from its log into the app's stack (`docs/NAMES.md`). If you don't
  run a collector, there's nothing to do.
- **New: the app checks its own reading of the council spending workbooks.** After each load it rebuilds the LGBF's costs from
  them and compares the two. The Data page says how many match and lists those that don't, with a link to each. You get a
  notice only about something new. The LGBF's own figures are never changed.
- **Safer when the government renames things.** I replayed every past year as if it had just come out. A workbook is now held
  back if a new name leaves a gap in one of the LGBF's costs, and you get a notice about any other name the app doesn't know.
- Nothing you must change in Portainer. To link your own collector, redeploy both stacks, then add `COLLECTOR_URL` and
  `COLLECTOR_KEY` to the app's. The collector now uses port 8889 on the server: set `COLLECTOR_PORT` if that's taken.

## 0.8.1 (2026-12-21)

- **New: council spending workbooks have history too.** The Scottish Government replaces a workbook when it corrects it. The
  collector now saves every version (about 67 MB to start with, on the HDD), and can share them: set `SHARE_HISTORY` to
  `lgbf,lfr`. **Get historic files** then adds the versions your app lacks and works out what was amended.
- Nothing you must change in Portainer. Update the collector's stack as well as the app: its first check then takes a few
  minutes longer. New and optional there: `COLLECT_SPENDING` = `false` stops it saving these workbooks.

## 0.8.0 (2026-12-21)

- **New:** administrators can check for new files straight away. On the Data page, choose **Check for new files now**. It
  looks for LGBF files, council spending workbooks and newer reading rules, loads what's new, and says what it found.
- **New: historic files.** On the Data page, administrators can choose **Get historic files** to add earlier versions of the LGBF
  files that have been shared on GitHub. They take their place by date, and past amendments then show. A new install
  does this by itself at the start.
- **New for the collector, off until you turn it on:** it can share each version of the LGBF files it saves, in this repo's
  releases. In its stack, set `SHARE_HISTORY` to `lgbf`. What's shared is public and can't be recalled.
- **Fixed:** the Data page now says that social work and the summary of all services are loaded.
- Nothing you must change in Portainer. New and optional: `HISTORY_REPO` in the app (where historic files come from, or `off`),
  and `SHARE_HISTORY` in the collector. Update the collector's stack too if you want to share.

## 0.7.0 (2026-12-21)

- **New: social work spending**, and a summary of what every service spent its money on (staff, buildings, supplies, grants and so
  on), for every council from 2017-18. Six more indicators have a **Spending** tab: children in residential and community
  care, home care, direct payments, care homes and support services. Home care's cost can be rebuilt up to 2020-21, and care homes' up to 2018-19,
  because later forms don't publish that detail. The Scottish Government warns that the detailed split isn't
  reliable enough for close comparisons between councils, so the tab says so.
- **Fixed:** in council spending, the "comparable" gross income for 2017-18 and 2018-19 left out income from
  integration joint boards. 35 figures change. Indicators and the Spending tab weren't affected.
- **To do after updating:** on the Data page, choose **Use them** beside "LFR rules no. 2". They wait for you because they
  correct those 35 figures. Social work appears a minute or two later.
- Nothing to change in Portainer. The database grows by about 60 MB.

## 0.6.0 (2026-12-21)

- **New:** the app saves the Scottish Government's council spending workbooks (Local Financial Returns), every year from
  2017-18, with the guidance and next year's blank form. It looks for new and reissued files daily and keeps every
  version, listed on the Data page. About 70 MB in all.
- **New: council spending in detail.** Education, early learning, culture, roads, environment, planning and capital are read
  from those workbooks, for every council from 2017-18. 15 cost indicators have a new **Spending** tab with what makes up
  their cost: per pupil, per premises and so on, so it adds up to the indicator's value, or as totals. It's in real terms with
  the LGBF's own inflation adjustment, or in cash. In flows, read "Council spending in detail"; in Power BI, `CouncilSpending`.
  The LGBF's figures don't change.
  A workbook that doesn't add up, or lacks a council, is held back on the Data page. About 75 MB more, loaded by itself in a
  minute or two after the first download.
- Nothing to change in Portainer.

## 0.5.1 (2026-12-21)

- **New:** two-step sign-in can remember a device. After your code, choose "Remember it" and that browser needs only
  your password for 30 days. Changing your password, or your two-step sign-in, makes every device need a code again.
- **New:** LGBF files are still read when the publisher moves things: title lines above the column names, a table on
  another sheet, a CSV file replaced by an Excel one, or footnote markers such as `[r]` in the names. If it isn't
  clear where the table is, the file isn't loaded and your current figures stay.
- **New, optional: the collector**, a separate small stack for whoever maintains the reading rules. It checks the
  published files daily, and drafts new rules as a pull request when their layout changes. Steps: `docs/COLLECTOR.md`.

## 0.5.0 (2026-12-21)

- **New: flows replace notebooks.** Build your datasets from blocks joined by lines, like FME: read a
  table, filter, calculate with a formula, join, group, pivot, rank, work out changes and group medians, then
  save. No Python. Each block shows its rows and row count, problems are shown before anything runs, and there's
  undo, a list view for phones and suggested next blocks. The ready-made report's data is now a flow, and gives
  exactly the same figures.
- **Changed:** your notebooks keep their datasets, so reports still work, but they can't run any more. Open one to
  rebuild it as a flow. Ready-made report notebooks you haven't changed become flows by themselves.
- **New:** when an amendment changes a figure, the ranks it changes are recorded too, including other councils'
  that moved because of it. Shown on an indicator's results, with which council's figure changed.
- **New:** people can ask for an account from the sign-in page, once an administrator turns that on in People.
  Administrators approve or decline each request.
- **New (with email set up):** email addresses on accounts, confirmed by a link, password resets by email,
  signing in with your email, and emails when your password or address changes. Set `APP_URL`, `EMAIL_HOST`,
  `EMAIL_FROM` and the mail account's details. Without them everything works as before.
- **New:** notices for administrators by ntfy (`NTFY_URL`): a request for an account, or a failed daily update.
- **New: new LGBF figures are checked before they replace yours.** A version that loses councils, years or
  indicators, is cut short, renames a council, changes a unit, swaps columns, blanks a year, or needs a column
  picked by its name alone is held back. Your current figures stay, the Data page says why, and administrators
  get a notice. An administrator can accept it after checking. A notice also says when a new year's figures are in.
- **New: rules for reading the LGBF files, released apart from the app.** They say where each file is (and find
  it by name if its id changes), what its columns are called, and how councils are spelled, so "City of Edinburgh"
  is read as Edinburgh City. Newer rules are fetched daily and tried on every saved version first. Rules that would
  change figures you have wait for an administrator on the Data page, and you can go back to older ones.
- **New:** on the column mapping page, your choices are written out as text to send Claude, so they can become
  rules for everyone.
- **Changed:** the backup made before each update goes to the server's backup drive (`/mnt/data/app-backups`), in a
  folder named `benchmarkingapp`. If the drive isn't there, it goes to `/data/backups` as before. Earlier backups stay
  where they are. Change `BACKUP_TARGET` or `BACKUP_NAME` only if your drive is somewhere else.
- **New: a backup every night** at 02:00, kept for 14 days on the backup drive and checked after it's made. The Data
  page shows administrators the last one and the space left on both disks.
- **New:** administrators get a notice if a nightly backup fails, the backup drive isn't there, or a disk is running low.
- **Changed:** older versions of each published file take far less space. Every original is still kept and can be
  opened as before.
- **Optional settings in Portainer:** `PACKS_REPO`, `BACKUP_DAILY`, `BACKUP_TIME`, `BACKUP_DAILY_KEEP`,
  `APP_URL`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_SECURITY`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_FROM`, `NTFY_URL`, `NTFY_TOKEN`. None is needed to update.

## 0.4.0 (2026-12-18)

- **New look:** purple to match the ready-made reports, with a dark sidebar and tinted pages in
  place of white.
- **New:** choose your council on the Overview and it lists that council's latest result, ranks and
  change for every indicator. Buttons show just the top or bottom quarter, or what got better or worse.
- **New:** change indicator properties in one table. Click a cell and type; it saves by itself. You
  can use the same value for every indicator shown, paste a block from a spreadsheet, and undo.
- **Changed:** fewer clicks. Filters apply as you choose them, Previous and Next move between
  indicators, recent reports and notebooks are in the sidebar, and you can make or open a PDF, run a
  notebook or download a dataset from its list. The designer has a Make PDF button.
- **Changed:** raw data, clean data and column mapping are together under **Data**.
- **Changed:** notebooks that follow your data wait for 2 minutes without edits before running again.
- **New:** use your data in Power BI, Excel and other programs. On the new **Connect** page you make
  a token, copy the address and see how to ask for exactly the columns and rows you want. It gives
  your clean data and your own datasets as OData, in JSON, XML or CSV. Programs can only read.
- **New:** the app can have its own free HTTPS address through Tailscale, which runs in the same
  container. `docs/HTTPS.md` has the steps. Set `TAILSCALE` to `private` for your own devices, or
  `public` for anyone. Public also turns on `HTTPS_ONLY`. Nothing changes until you set it.
- **New:** two-step sign-in with an authenticator app and recovery codes. Set it up by pressing
  your name in the sidebar. It's optional, unless `HTTPS_ONLY` is on. Administrators can reset it
  for someone who has lost their phone.
- **New:** wrong passwords are limited: 5 for an account in 5 minutes, and 10 a minute from one
  address. Failed sign-ins are in the container's log.
- **Changed:** new passwords need at least 12 characters, and you sign in again after a week
  instead of two. Existing passwords still work.
- **Optional settings in Portainer:** `TAILSCALE`, `TAILSCALE_NAME`, `HTTPS_ONLY`,
  `REQUIRE_TWO_STEP`, `PROXY_COUNT` and `SETUP_CODE`. You don't need to add any of them to update.
- **New:** a condensed ready-made report. It has the same figures and groupings as the full one
  in about 20 pages instead of 32. Each theme is a box of panels that are all one size, laid out
  to leave as few gaps as possible. Each panel has the latest result, its change, the family
  group rank, a chart and a table with the family and Scotland ranks. Costs are drawn as
  columns, everything else as lines, and each chart shows the family group's range in grey. The
  overview tables spread out to fill their pages, and each group of indicators has an icon.
- **New:** charts can be columns with marks for the other series, and can show a grey range
  between two columns, such as the lowest and highest in the family group. Year labels are the
  same size on every chart. Pages can use `icon("Education")` and the other group names.
- **New:** seven more ready-made snippets for your pages: Chart and ranks card, Scorecard, Family
  group ranking, Rank over time, What is behind it, Theme at a glance and Distance from the median.
- **New:** charts can show ranks with 1 at the top, bars across, one bar split by count, or a
  small line without an axis. They can also label the latest values. Tables can have small lines.
- **Changed:** the Data card shows the size of the change and how many councils are ranked.
- **Changed:** missing results are taken into account. Rankings say how many councils have a
  result and list those that don't, and old results say if you have none since. In the overview
  tables, a * marks ranks that leave out councils with no result, with a note below.
- **Try:** on Reports, create a report starting with **A ready-made benchmarking report,
  condensed** and make its PDF. It also adds an Indicator panel snippet you can use elsewhere.
- **Try:** open Reports and press **Add ready-made snippets**. It also updates the data notebook,
  data card and overview tables of a ready-made report you already have, where you haven't
  changed them yourself.
  Then open a page, add a Snippet and choose one.

## 0.3.0 (2026-12-17)

- **New:** signing in. The first person to open the app creates the administrator account,
  so do that straight after updating. Administrators add everyone else under People.
- **New:** everyone has their own indicator properties. Your changes affect only the ranks,
  changes and averages you see. Edits made before this version go to the first account.
- **New:** committee, council service, report groups, chart axis limits and dashed years are
  filled in from the LGBF repository. You can change them like any other property.
- **New:** My datasets. Write Python notebooks that turn your own clean data into exactly the
  datasets you want, then view them or download them as CSV. They run again by themselves
  when your data changes. You can bring in and take out Jupyter `.ipynb` files.
- **New:** Reports. Design pages by dragging text, charts, tables, images and your own snippets
  into place, fill them from your datasets and make a PDF. A page can repeat for each value,
  such as one for each service area. You can see the code and take it over when you need to.
- **New:** a ready-made benchmarking report for any council, with the same pages, layout and
  pictures as the LGBF one: cover, contents, introduction, about this report, family groups,
  two-column overviews and a page for each theme or pair of themes.
- **Changed:** only administrators can change column mappings, because everyone shares them.
- **Try:** add a second person, change an indicator's aim, and compare what each of you sees.
- **Try:** open My datasets, create a notebook and press Save and run. The example works as is.
- **Try:** open Reports, create the ready-made report for your council, wait a few seconds for its
  data, then press Make PDF. Open a page to move things around.
- **Good to know:** the download is larger than before, because it now includes Chrome.
- **In Portainer:** if you set `APP_MEM_LIMIT` yourself, raise it to `2g`. It's now the
  default, to leave room for notebooks and PDFs. `NOTEBOOK_MEMORY_MB` (default `768`) is optional.

## 0.2.0 (2026-12-17)

- **New:** the six LGBF files on Spatial Hub are downloaded when the app first starts,
  then checked once a day. When a file changes, all of it is saved with a date stamp.
  Earlier versions are never altered.
- **New:** clean data with the same column names whatever the source calls them, and one
  row per indicator, council and year. Renamed columns are recognised automatically, and
  guesses are flagged. A mapping page for each dataset lets you override them.
- **New:** each clean row holds the latest figures. If a figure changes after it was first
  saved, the row also lists what changed and when. The app finds these changes itself.
  The publisher's corrections list is only checked against them.
- **New:** an Indicators page with ranks, family group ranks, percentiles, changes since
  the previous and first year, and averages.
- **New:** a properties page for each indicator, filled in from Spatial Hub's indicator
  information and metadata. Your edits are kept when the source changes.
- **New:** a sidebar and a Fluent UI look, in light and dark, on computer and phone.
- **Try:** open Indicators, pick one, then change its aim under Properties and see the
  ranks move. "Undo all changes" puts it back.
- **Good to know:** data appears a minute or two after the first start. Amendments can
  only be found from the first saved version onwards.
- **Optional in Portainer:** `INGEST_TIME` sets the daily check time (default `06:00`).

## 0.1.0 (2026-12-17)

First release: a starter app that proves the path from GitHub to Portainer.

- **New:** a home page showing the version and whether the database works, and a
  health check at `/healthz`.
- **Try:** open the app and check that it says "Version 0.1.0" and "Working".
- **Set in Portainer:** `SECRET_KEY` and `ALLOWED_HOSTS` are required.
