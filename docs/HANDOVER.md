# Handover

## Current state (2026-12-22)
- **0.11.0 released and promoted (2026-12-31)**, from 0.10.2 (0.10.3 skipped, included): Appearance, the report
  designer's second pass with chart looks and snippets, the fuller set of flow blocks, and the Connect copy-box fix.
  Tailscale stays at v1.106.6: v1.106.7 is tagged on GitHub but had no Docker image yet.
- In 0.9.0: the cost check (`silver/cost_checks.py`, silver migration 0008), shown on the Data page under council
  spending. On the real workbooks it finds the 24 differences already in `docs/datasets/to-review.md` and nothing else.
  Also `replay_lfr` and what it led to (`docs/datasets/02-lfr.md`, "Replaying past years"). The review page came out of it.
- In 0.9.1: evidence from the guidance PDFs, Ask Claude by copy and paste, names settled by an outright
  statement, the cost check in the collector, and one To settle page (`docs/NAMES.md`). Claude's answers haven't been measured yet.
- **0.9.1 is live** (2026-12-21), straight from 0.8.1. The user confirmed that the app and their collector are linked.
- **Welfare Fund and housing payments built** (2026-12-22, not released): pack `swf` 1, 13 tables. `Quarterly` saves
  each release as `swf_<YYYYMM>` / `dhp_<YYYYMM>` from the social security collection page. Engine 11: councils as
  columns (`areas_across`), families of saved files read each or newest (`family`), earlier layouts (`earlier`),
  quarters and "Apr 2021" months. CORP09 to CORP12 checks; differences in `to-review.md`. Not read yet: the
  Scotland-only tables (items, payment methods, SIMD, household types, rejections), the summary and review tables
  (sub-tables numbered differently in each edition), the series before April 2022 (older files, other layouts),
  housing payments' Tables 1, 3 and 5.
- **Planning and Council Tax built** (2026-12-22, not released): packs `pas` 1 (33 tables from the newest annual ODS,
  found with `Collected`, `page_year` now a few spellings with `{long}` "2025 2026") and `ctx` 1 (Figures 3 and 5).
  Engine 11: `blocks` reads years side by side (each year a block of the same columns, its label above the block;
  a mistyped year only through `blocks.spellings`), `area.drop_notes` drops "(c-n)", "*" and "Moray2" from names,
  year columns count when finding a header. Planning tables 21 and 28 are left out: two of their blocks are labelled
  2024/25. ECON03 matches 153 of 153; CORP07 232 of 384 (`to-review.md`). Not read: planning's quarterly tables and
  tables 36 to 37, Council Tax's billed and received amounts (Figure 1) and chargeable dwellings. m15 is done; next
  m16, the household survey (dataset 18).
- **Household survey built** (2026-12-22, not released): pack `shs` 1, 110 tables from five families of `EachYear`
  files (`shs_culture`, `_health`, `_leisure`, `_councils`, `_schools`, 2023 on). Culture moved into "Cultural
  engagement in Scotland" in 2025 (sheets 40 to 55; the rest are also by council and read as `engagement_*`).
  Engine 11 `answers`: an answer a line (the label column names the measure), years (`across: period`) or a
  breakdown's groups across; pooled years "2007/2008" are calendar periods "2007-2008". By-year tables read the
  newest file, breakdowns each year's file. Left out: 2023's Scotland-only "every answer" council sheets (percentages,
  and two answers written twice), and the "Base" column of the tables with answers across. Checks C&L05a/c/d and
  CHN10 (`rebuilds.survey_average`); differences in `to-review.md`. Parks, refuse and street cleaning aren't
  published. The pack was written by a one-off script (not kept): a new number starts from this pack.
- **Climate reports built** (2026-12-22, not released): 32 `ccr_<council>` families found by `public.Downloads`
  (343 workbooks kept whole, about 1 GB, the user's choice), pack `ccr` 1: `footprint` (section 3a of the newest
  report, on the council page) and `emissions` (section 3b of every report, a line each). Engine 11: `area.files`
  (the council from the file), a breakdown's `skip` and `needed`, `ends_at_column`, `period.blank`, and `section`
  headings across cells. CLIM03 to CLIM05 checked (docs/datasets/19 "As built"; differences in `to-review.md`).
  m17 is done; the remaining sources' work is next: the review of small differences with the user, then the demo link.
- **PHS integration indicators built** (2026-12-22, not released): pack `phs` 2 (pack 1 plus NI1 to NI20);
  SW06 192 of 192. docs/datasets/15 "As built".
- **School statistics built** (2026-12-22, not released): pack `sch` 1, 60 council tables from five publications;
  13 indicators checked, 3,231 of 3,243 match (12 CHN20a to review). Not read yet: docs/datasets/11 "As built".
- **Free personal care built** (2026-12-22, not released): pack `fpnc` 1; SW03a exact to 2020-21, later years to review.
- **Children's social work built** (2026-12-22, not released): pack `csw` 1; CHN09 checked, 2023-24 differs (to-review).
  Older years and dated-column tables not read yet: docs/datasets/13 "As built".
- **SDS participation built** (2026-12-22, not released): pack 1; CHN21 352 of 352. docs/datasets/12 "As built".
- **DWP child poverty built** (2026-12-22, not released): pack 1, `public.GovUkLatest`; CHN24 64 of 64.
  See docs/datasets/10 "As built".
- **Ofcom built** (2026-12-22, not released): pack 1, engine 11 additions, `public.EachYear`; ECON08 160 of 160.
  See docs/datasets/09 "As built".
- **DESNZ emissions built** (2026-12-22, not released): pack 1, engine 11, `public.GovUk`; CLIM01 and CLIM02
  match 960 of 960. See docs/datasets/08 "As built".
- **Care Inspectorate built, with the removal of personal details** (in 0.9.8): docs/datasets/03 "As built".
  Still to do there: a council summary, complaints by year, old themes' grades.
- **Demo link built** (in 0.9.8): `accounts/demo.py`, People → Demo link, `/demo/`. docs/SIGN_UP.md.
  The review of small differences waits until the user says (their choice, 2026-12-22).
- **Flows read every source's tables; true periods in flows** (in 0.9.10): `gold/sources.py`.
- **Open: repeated notices.** On 2026-12-23 about 20 "Can't share SWF/SHS history" ntfy notices arrived at once, though
  the collector's log shows each told once. The user chose logging over a limit (a limit would hide changes after
  updates): notices now log `Notice N queued ... (from <steps>, process P)` and `Notice N sent`, and checks log what
  they remember. Read those lines in the collector's log if it happens again.
- **Drill-through** (2026-12-23, in 0.9.12): `silver/drill.py`, `core/drill.js`. Every figure cell on the Results tab,
  council page (LGBF and source cards), Detail and spending pages opens the figure over time beside the other councils.
  Spending's works out only the chosen group (all 32 councils take ~3.5 s), so Scotland's median shows only for all
  councils. Also the home page's results and the council page's Overview (rank cells open all councils or the family
  group) and Spending topic (`drill=spending`, as slow as that topic's page: about 2 s).
- **Detail tab** (2026-12-23, in 0.9.11): `silver/detail.py`, from the user's look at a drill-through design
  (canvas artifact "Benchmarking App: redesign from scratch"). Only indicators with a rebuild have one so far.
  Chart or table switch (charts by default, `detail_charts.py`), on cost indicators' spending page too. The user
  found a dot-on-range chart with each row on its own scale hard to read for a cost's parts: those are paired bars
  (council, group median) on one scale.
- **Appearance** (2026-12-31, not released): the user asked for a theming menu with the ten most popular website
  styles and control of colour and font. `core/themes.py` (no Django) works out a whole palette from one accent in
  OKLCH, with text kept at 4.5:1; fonts are system font stacks (Modern Font Stacks, CC0), so nothing is downloaded
  (the content policy allows our own fonts only). Stored per person in `User.theme` (accounts 0006). Scroll bars
  follow each style (user's follow-up). With no choices made, pages are as before apart from the new scroll bars.
- **Flows, fuller set of blocks** (2026-12-31, not released): the user asked for a user-friendly approach like the
  designer's, covering everything people do with pandas to transform tables. Checked against pandas, Power Query,
  Alteryx, KNIME and dplyr: 21 new blocks in `gold/transforms.py`, more options on the old ones, about 40 formula
  functions, and an editor with search, a function list, value suggestions, notes and Duplicate. The table of pandas
  calls and blocks is in `docs/TRANSFORMS.md`. Still never people's code: forms and the formula tree only. Checked
  in the real sandbox on a flow using every new block, and by `MoreBlocksTests`.
- **Report designer, second pass** (2026-12-30, not released): the user found it unintuitive and asked for
  everything to be possible in the GUI, with code only as an option, covering CSS, HTML and Jinja2. Data in text is
  chips (`designer/tokens.js`: a token is a Jinja expression the menus can read back; anything else stays a code
  chip). Conditions and style rules compile to `test()`; summaries and calculations to `summary()` and `calc()`
  (render kernel). New style settings write CSS only when changed, so older designs and the ready-made report render
  exactly as before. Report theme in `Report.theme` (reports 0002). Nothing about it has been seen by the user yet.
  Charts (user's follow-up: "everything possible in Plotly" in the GUI): `charts.LOOK` and each series' `style`,
  cleaned by `clean_look`/`clean_series_style` both when saved and when drawn (people's own code can pass anything);
  scatter, pie and ring. Charts stay our own SVG (no scripts in reports, sharp in PDFs), so it covers Plotly's
  static styling, not its interactivity (hover, zoom), which a PDF can't use. With the default look the SVG is byte
  for byte as before (checked on 320 random charts). Snippets are listed by name under Add (user's choice: left bar).
- **Old SSD volume dropped** (2026-12-28, 0.10.3 prepared, not promoted: the user moved on to the designer): the user checked 0.10.2 and asked to remove the old volume. The
  stack's `/data` is a tmpfs; after redeploying, the user removes the `<stack>_data` volume in Portainer.
- **All data on the HDD** (2026-12-28, in 0.10.2, live and checked by the user): user's request. The release stack mounts the HDD folder
  (`APP_DRIVE`) at `/drive` with `DRIVE=/drive`; the app's database moves there from the old `data` volume on its first
  start (`deploy/move-data.py`: SQLite backup, integrity check, row counts, then rename). The old volume stays mounted in
  0.10.2 for going back. **Next:** once the user has checked 0.10.2, a release drops the `data:/data` mount, then the user
  removes the volume in Portainer (Volumes). Temp files of both apps are on the HDD; Docker logs capped (10 MB x 3).
  Also in 0.10.2: the Housing Regulator's corrections log found again (titles' year ranges with a dash or "to"), expected
  404s no longer logged as warnings.
- **Logs made diagnosable** (2026-12-24, in 0.10.1): user's request after a collector run failed without
  saying why. Every line has time, level and process; downloads, GitHub, the collector link, notices, flows, PDFs, the API
  and the start-up scripts say what failed and why. Identical waiting notices are merged.
- **0.10.1 promoted** (2026-12-28): 0.10.0's picked improvements (0.10.0 never went live) and the logs. The user asked for it to go live; their Pull and redeploy of both stacks is unconfirmed.
- **0.9.14 promoted** (2026-12-23): homelessness, council staff and non-domestic rates. The user asked for it to go live
  straight away. Tailscale 1.106.7 still has no image; 1.106.6. 0.9.13 was tagged but its image never published:
  gov.scot refused GitHub's runner the ASHE page twice. The smoke test's collector check now uses `sds` (not on gov.scot).
- **0.9.12 promoted** (2026-12-23): drill-through from every figure. Tailscale 1.106.7 still has no image; 1.106.6.
  Promote only when asked.
- **Homelessness, council staff and non-domestic rates built** (2026-12-23, in 0.9.14): packs `hl` 1 (43 tables),
  `pse` 1 and `ndr` 1 (`docs/datasets/20-homelessness-staffing-rates.md`). Chosen after reviewing what every council
  publishes alike (user's request "look across all open data for councils"): councils' own portals are too patchy (14 of
  32, three platforms), so national collections are the way in. Next candidates from that review, high value: housing
  supply and stock, justice social work; good: road casualties, recorded crime, vacant and derelict land, SPSO
  complaints, FOI statistics. Not worth it: fire statistics (council tables only 2013-14), contracts registers.
  Engine 13 for them: `{n}` and `{year}` in `section` headings (homelessness renumbers its tables yearly), "[a]" and
  "<4" marks, a period's note as its line's flag, "2019 Quarter 1"; `Quarterly` reads "for 2nd Quarter 2026". Source
  cards show pounds in £ millions once figures reach £10 million.
- **0.9.11 promoted** (2026-12-23): the Detail tab with charts or tables. Tailscale 1.106.7 had no image yet; still 1.106.6. Promote only when asked.
  Its first image run failed the same way as 0.9.10's (gov.scot refused GitHub's runner the ASHE page); a rerun
  passed. Done in 0.9.14: the check uses `sds`.
- **0.9.10 promoted** (2026-12-23): flows read every source; period_shown; notice logging. Promote only when asked.
  Its first image run failed: gov.scot didn't serve GitHub's runner the ASHE and LFR pages (fine from here), and the
  smoke test's collector check needs ASHE. A rerun passed. If it recurs, give the smoke test a source that doesn't
  depend on gov.scot.
- **0.9.9 live** (2026-12-23, confirmed by its health page): history indexes take long addresses (swf, shs failed to share); an engine bump
  alone rebuilds nothing (`datasets.BASE_ENGINE`). Promote only when asked.
- **0.9.8 live** (2026-12-23; slow until its one-off full rebuild finished): demo link, Care Inspectorate, removal of personal details. No new variables. Promote only when asked.
- **0.9.7 is live** (2026-12-22, confirmed by its health page; collector redeployed with SHARE_HISTORY=all,ccr): `SHARE_HISTORY` takes `all` (the default; every OGL source). The user wants every
  source shared, the climate reports too: they're asked to set `all,ccr`. `share.OWN_TERMS` sources are left out of `all`
  on purpose, so a future one (the Care Inspectorate) is never shared without being named.
- **0.9.6 prepared** (2026-12-22): every source through the collector (user's rule: all datasets follow the same steps).
  `silver/watch_tables.py` watches the other sources' tables and drafts packs on proof; `history.public_family` makes
  each source shareable (`SHARE_HISTORY` any source; ask the user before each first upload; `share.OWN_TERMS` for
  sources not under the OGL, so far the climate reports). The user held back redeploying 0.9.5 until this was in.
- **0.9.5 prepared** (2026-12-22, not live until the user asks): every source built since 0.9.4, DESNZ to the climate
  reports. Items above marked "not released" are in it. Tailscale stays v1.106.6 (v1.106.7 isn't on Docker Hub yet).
- **0.9.4 is live** (2026-12-22, confirmed by its health page): spending per person, NRS population, Nomis claimants, ASHE low pay,
  every source in its topic and charts on the table's columns. Items below marked "not released" are in it.
- **0.9.3 is live** (2026-12-22, confirmed by its health page): the Housing Regulator's correction logs and stock data, and SEPA
  household waste.
- **0.9.2 is live** (2026-12-21, confirmed by its health page): everything marked "not released" below, up to the council-first layout.
  No new settings. Tailscale stays 1.106.6: 1.106.7 was tagged but had no Docker image yet.
- **Built, not released:** the collector reads each year's blank form early (`docs/NAMES.md`). The 2025-26 form needs no new rules.
- **Next (user, 2026-12-21): read every source whole**, starting with the remaining LFR returns, then the other 18 sources.
  **The LFR is done (2026-12-21, not released):** `packs/lfr/3.json` (engine 4) reads all ten remaining returns, 128 workbooks
  with no unknown names or faults (`docs/datasets/02-lfr.md`, "The third rule pack"). Pushing `main` publishes it as `pack-lfr-3`,
  but only apps with engine 4 can use it: release the app with it. Next: the other 18 sources, each read whole.
  **The shared engine for them is built (2026-12-21, not released)**, with PHS as the first (`docs/datasets/README.md`,
  "How the other sources are read"). Each next source needs its files in `bronze/public.py`, a pack in `packs/<source>/`,
  its family in `packs.TABLES`, and its rebuilds in `silver/rebuilds.py`. The user's point: keep each source's own
  periods; the LGBF labels calendar years as split years (`docs/datasets/lgbf.md`).
  **LGBF labels corrected in silver (user's decision, 2026-12-21, LGBF pack 2, not released):** each figure carries the
  period it really covers (`silver/periods.py`). Unconfirmed ones are listed in `to-review.md`. Other pages (charts,
  reports, flows) still show `year`: move them to the period with the new layout.
  **Housing Regulator read whole (2026-12-21):** `packs/shr/1.json`, the all-years Charter file (fixed address),
  every landlord's 450 measures, 615,369 values. HSN01b, 02, 03 and 04b rebuild exactly but for 7 council-years, the
  regulator's corrections. Released in 0.9.2.
  **Its correction logs and stock data are read too (2026-12-21, pack 2, engine 7, in 0.9.3):** six of the seven
  differences are explained by corrections (`04-housing-regulator.md`). **User's order (2026-12-21): the Care Inspectorate
  last**; next are the remaining sources by priority.
  **SEPA household waste is read too (2026-12-21, pack 1, engine 8, in 0.9.3):** 19 tables from 12 yearly workbooks
  and the open data CSV; ENV06 matches in 442 of 448 council-years (`05-sepa-waste.md`). SEPA's Discover data tool is a
  Spotfire dashboard with no file address or interface. The user is looking into it themselves (2026-12-21): build no
  upload for its exports until they say.
  **NRS population is read (2026-12-22, pack 1, engine 9, not released):** the time series workbook; every population
  denominator matches (5,096). SW08's 75 and over doesn't (`06-statistics-gov-scot.md`).
  **Spending per person is built (not released):** the council page's spending tab has Total and Per person
  (`council_views.per_head`, NRS all ages by LGBF year). Tests now never fetch the real shared history (settings:
  `HISTORY_REPO` is off under `manage.py test`); the collector published `history-lgbf` and `history-lfr` on 22 December.
  **Nomis claimants and ASHE low pay are read (2026-12-22, packs nomis 1 and ashe 1, engine 10, not released):**
  `07-nomis.md`. Claimants: whole series since 1986 in four files fetched in pages (`public.Nomis`), split so no table is
  above ~280,000 rows (building 410,000 took 588 MB). ECON07 matches 372 of 372; ECON12a/b every year to 2024-25,
  2025-26 differs by Nomis's revision (to-review). Engine 10: `section`, `area.scotland`, notes on year columns.
  `check_packs --source <name>` checks one source.
  **Council page reworked (2026-12-22, not released, user's requests):** PC first; charts share the table's columns
  (`core/linechart.py`, `.aligned` in app.css). No "Other sources" tab: `silver/topics.py` puts each source table in a
  topic beside the LGBF's indicators, with source chips and a badge per card; Population is a new topic. Card choices are
  named `<table>.<breakdown>`. The smoke test waits 3 minutes for the collector: the LGBF's site was taking ~10 s a request.
  Checked 22 December: both are complete and the app reads their indexes (`history-lfr` 130 workbooks; `history-lgbf` all
  6 files, finished by the collector's retry after GitHub answered 503 once). Uploads now also retry GitHub's 502/503/504
  at once, removing a half file first (`share.upload`); reads retry too (`github.send`). The Care Inspectorate needs a removal process first
  (`03-care-inspectorate.md`).
  **The "council first" layout is built (2026-12-21, not released; the user asked for it before the other sources):**
  Councils pages (`silver/council_views.py`), My groups, the data map and the new sidebar. Each topic shows charts and
  tables over a range of years. The indicator pages and the ready-made report show true periods (flows
  and the API already had `period`), notes show where other sources differ, and the Overview links into the
  council pages. Not done: spending "per head" in the council pages (in the design). Then the remaining sources; the Care Inspectorate last.
- `SHARE_HISTORY=lgbf,lfr` is set in the collector (2026-12-21). Its first upload comes with the next morning run: check that the
  `history-lgbf` and `history-lfr` releases appear on GitHub.
- 0.9.0 was prepared, never live (2026-12-21): the three items below.
- In 0.9.0: the New names page and its link to the collector (`docs/NAMES.md`), tried as two real processes in a browser.
  A real pull request from it is still unproven.
- 0.8.1 was live before it (version confirmed on the server on 2026-12-21): the collector saves and can share the council spending workbooks too. The user was
  advised to set `SHARE_HISTORY` = `lgbf,lfr` in the collector: check the first upload (a release tagged `history-lgbf` and one `history-lfr`).
- 0.8.0 was live before that, the same day (version confirmed on the server on 2026-12-21): "Get historic files" and "Check for new files now" on the Data page, and sharing
  the LGBF's history from the collector. Uploading to the real GitHub is untested: check the first one after the user sets
  `SHARE_HISTORY` = `lgbf` (they haven't yet).
- 0.7.0 was live before that, the same day (version confirmed on the server on 2026-12-21): social work and the summary of all services (LFR pack 2).
  The user must choose "Use them" beside LFR rules no. 2 on the Data page; not confirmed yet.
- 0.6.0 was live before that, the same day (version confirmed on the server on 2026-12-21): council spending (LFR stages 1 to 3). The user hasn't
  confirmed the first workbook load yet.
- 0.5.1 was live before that, the same day. It adds remembered devices for two-step sign-in, finding the
  LGBF tables wherever they move in a file, and the optional collector stack (`docs/COLLECTOR.md`).
- 0.5.0 was live before that, the same day. It added flows in place of notebooks, account requests, email
  and ntfy, rank changes from amendments, the LGBF checks and rule packs, backups on the separate drive every night, and
  compact old versions. The user confirmed on 2026-12-21 that Data says the nightly backup is "on the backup drive".
- 0.4.0 was live before that (from 2026-12-18). It added the new look and
  editable indicator table, the OData API, sign-in security, optional HTTPS through Tailscale, the
  condensed report and more snippets.
  Public HTTPS through Tailscale is on. The user confirmed that it opens from outside and that failed
  sign-ins log the visitor's real address. Not tried yet: Power BI (the user will, another time).
- 0.2.0 was the first with data (first download confirmed on the server): bronze and silver layers, column
  mapping, amendments, and the indicator list, results and properties pages.
- 0.3.0 was live before that: accounts, a personal silver layer for each user, properties
  prefilled from the LGBF repo, the gold layer (notebooks and the datasets they save), and
  the report designer with PDF export.
- 0.1.0 was a starter app, confirmed live in Portainer.
- Purpose: an app for LGBF data, which compares Scotland's 32 councils. Reference (read-only, don't
  copy code without asking): https://github.com/SC-TPP/LGBF, cloned to `/workspace/_ref/LGBF`.

## Decisions
- **Starter app first:** the repo was empty when the first release was requested, and
  the user chose a minimal app to prove the release path.
- **Django + SQLite.** Accounts use a custom user model. `is_staff` means administrator.
- **Images are published by GitHub Actions:** the dev container has no registry credentials.
- **`ALLOWED_HOSTS` is required in the stack**, so a missing value fails with a clear
  message rather than a "Bad Request" page.

- **Medallion layers:** bronze keeps each published file whole (original bytes and every row
  as text) whenever its content changes, compared per file by SHA-256. The user expects the
  source to rename, add and remove columns, and it does: three layouts were seen in 2026.
- **Old versions keep only their original** (user agreed, 2026-12-21): parsed rows are kept for each source's latest
  version, and older ones are read from the gzipped original when needed. Rows go only after they've been compared
  with the original. Originals stay whole, even the big climate and broadband files, as there's room on the SSD.
- **Nightly backups** (user agreed, 2026-12-21), since updates alone could leave weeks unprotected. They have their own
  folder and count, so restarts can't push them out.
- **Silver holds only the latest version**, because it can be rebuilt from bronze. Two tables
  are the user's own and can't be: `MappingChoice` and `IndicatorEdit`.
- **Ranks, changes, averages and indicator properties are in silver** (user's decision).
- **One silver row per indicator, council and year.** If a file repeats a key, the last row
  wins, and repeats that disagree are flagged.
- **Amendments come from comparing our own versions** (user's decision: don't trust the
  publisher's list). Claims on that list are checked and kept apart in `reported_corrections`
  as confirmed, not checked or disagrees. A May 2026 copy against the December 2026 file had
  7,276 amended cash values, of which the list mentions 33.
- **Rounding isn't an amendment:** the source moves between two decimals and full precision.
- **Indicator properties** replace the LGBF repo's SharePoint list. They start from the
  indicator information and metadata files. Committee, council service, report groups, axis
  limits and dashed years aren't published there, so they start from a copy of the LGBF
  repo's files (user agreed; MIT licence). Committees and services are Stirling's.
  Axis limits are its Plotly ones, which use the same units as our values.
- **Each user has their own silver layer** (user's request), stored as their own copy of only
  the indicators they edited, and of the figures only if ranks change. A full copy would add
  about 60 MB a person. Raw data and column mappings are shared, so only administrators map.
- **Gold is notebooks** (user's request): people write Python to reach their own final datasets.
  Notebooks are edited in the app rather than in JupyterLab, which would give anyone signed in
  the run of the container. Every run starts fresh, top to bottom, so results can be repeated.
- **A failed run keeps the last good datasets.** Notebooks rerun when their owner's silver layer
  changes, but only after the owner has run them once.
- **Notebooks and datasets are private**, also from administrators. Sharing could come next.
- **Report designer** (user's request): visual first, a wrapper around Jinja2, HTML and CSS, with
  hand-editing possible, fed by gold datasets, PDFs through Selenium and Chrome. **Everything must be possible
  without code** (user's request, 2026-12-30); code is an extra. Three levels of
  code: an element's own CSS, a Code element, or the whole page. Hand-edited pages can't be
  turned back into a visual design, so the last visual version is kept to go back to.
- **The ready-made report has the same 32 pages as the LGBF repo's `FinalReport.pdf`** (user's
  request: several columns and groupings on the overviews, SVG pictures as in the repo, nothing
  dropped). The user allowed its pictures and wording to be copied. Which themes share a page,
  their names, the overview breaks and the notes are lists in the report's notebook. Three page
  designs cover the themes: cards on top, cards at the side (over 6 indicators) and two themes.
  They are mixed in the data's order with `repeat.mix`. The Stirling logo and the note about
  museums are only added for Stirling. Family groups and the list of indicators that use the
  other grouping come from the data, which lists more than the repo's page does.
- Reports use Open Sans, because Segoe UI can't be shipped. It's one file per weight, because
  Chrome turns a variable font into shapes in PDFs.
- **Charts** are our own SVG instead of Plotly. They start at 0 unless an indicator has an axis minimum, and stretch if a line wouldn't
  fit. Dashed years come from the indicator's properties and stop at 2024-25, as in the repo, so
  2025-26 is solid until someone adds it.
- **Axis limits stretch to fit the data.** The repo's were tuned for Stirling and flattened others.
- **The first visitor creates the administrator**, so no password is needed in Portainer. That
  account takes over the edits made in 0.2.0, when there was no login.
- **Accounts are turned off, not deleted**, which keeps the person's edits.
- **Guessed mappings are used at once but flagged.** Files missing a key column are refused,
  and the previous silver data stays.
- **Extra columns** kept on the mapping page go in each silver row's `extra` JSON as text.
- **Left out:** the dataset's CPOP files, which belong to a different framework.

- **Less white, more style, fewest clicks** (user's request). The app uses the reports' purple. The
  Overview shows the results of the council saved on the person's account. The form for each
  indicator was replaced by one editable table, whose cells save by themselves, with Undo. Choosing
  an aim of "closer to a target" before its target is allowed, and marked as needing attention.
- **Fluent UI look in plain CSS** (user's request, with a sidebar): Fluent 2 values and icons
  in `core/static/core/app.css`, so there's no JavaScript build step.

- **Ready-made snippets** (user's request, each approved from a sample on 2026-12-17). The user turned down
  "Where you stand" (all councils on a line), "About this indicator" and "Biggest movers". The
  chart and table card stays as it was, next to the new chart and ranks card, which keeps the
  filled area. The report's pages use only the two original cards so far.
- **Missing results** (user's request): councils don't all supply every indicator, and results
  aren't always a year apart. In the December 2026 data, family groups had 3 to 8 results and
  Scotland 19 to 32. So places are in quarters of those ranked, rank charts grey out places that
  didn't exist, and family rankings list councils with no result. Rank arrows still compare plain
  positions (user agreed), so ranks with councils missing get a * and a note below the tables.
- **Condensed layout** (user's request, approved from samples on 2026-12-17, built as a second
  ready-made layout; the full one stays). The user asked for no lost data or changed groupings,
  graphs all one size ("different sizes imply some are more important"), uniform spacing rather
  than uneven gaps, centred text except titles, no "was" for previous ranks, text away from edges,
  clear separation between themes, icons, and costs drawn differently from other indicators.
  The data cell works out the layout: theme blocks in the shape that suits them (4 as 2 by 2, no
  gaps inside a theme, nothing tall and thin), fewest pages then fewest empty places, each group
  on a new page, then the tallest panel that keeps that plan. Overview tables are split over 3
  pages of 2 columns where every row gets the most room, with the same row padding everywhere.
  The family range comes from every council's values. Contents icons use `nth-of-type`, so they
  assume the usual order of groups. `starter.create_report(..., layout="condensed")`.
- **Sign-in security** (user's request before going online, "use standard existing tooling"):
  django-allauth with its `mfa` part, rather than our own code. No email is set up, so there are
  no password resets by email. Limits are counted in the database cache, shared by the web
  processes, and by username alone (allauth's own key includes the Host header, which can be varied).
  Two-step sign-in is required only with `HTTPS_ONLY`, unless `REQUIRE_TWO_STEP` says otherwise.
- **HTTPS through Tailscale, inside the app's container** (user's request: free or very cheap, and one
  container). The image has `tailscale` and `tailscaled`, run by `deploy/tailscale.sh` without special
  permissions. `TAILSCALE` is `off`, `private` (the owner's devices) or `public` (Funnel, anyone).
  `public` turns on `HTTPS_ONLY` and refuses to run without it. It's approved by opening a link from
  the log, so there's no key to keep. Its identity is in `/data/tailscale` and isn't backed up: if
  lost, approve it again. If Tailscale fails, the app carries on. The free plan is for non-commercial
  use. A domain with Cloudflare Tunnel (`deploy/cloudflare-tunnel-stack.yml`, a second stack) is a
  possible upgrade. Neither has been connected to a real account yet.
- **API** (user's request: tokens people make themselves, OData, easy in Power BI, JSON, XML and so on).
  OData 4.0 at `/api/odata/`, read-only, with the owner's own silver layer and gold datasets. Tokens
  go in Basic authentication's password because Power BI's OData connector offers that. They last at
  most a year, are stored hashed, and making one asks for the password again. XML is our own plain
  layout, since OData's XML format was dropped from most programs. `$expand` and `$apply` aren't
  supported. Raw data isn't in it. Checked with Microsoft's OData library for .NET (every table and
  page read, description valid), but not yet with Power BI itself.
- Designs saved by an older version lack newer settings, so `clean_body` runs whenever one is read.

## Things to know
- Real-terms figures for every year change when prices are rebased, so expect a large batch
  of real-terms amendments then. Cash figures show the true corrections.
- `numerator` and `denominator` are as published, often in thousands. `scaled_*` apply the
  multipliers, which are worked out from the data and can be edited.
- Results were compared with the LGBF repo's output. Values and averages match. Known
  differences: 20 tied ranks on target indicators; missing numerators stay blank, not 0;
  improvement from a negative or zero start; ratios use only councils with both figures.
- Stirling's SharePoint aims differ from Spatial Hub's for CORP03b (target 0.5), CORP11 and
  CORP12 (target 1), ECON06 (lower) and FINSUS05 (lower). Not changed here.
- A full rebuild takes 10-20 seconds and about 260 MB. The database starts near 60 MB.
- A 36-page PDF takes about 3 seconds and 630 MB at its peak. Chrome makes the image bigger
  (about 416 MB to download). Blurred CSS shadows become pictures and make PDFs much larger.
- Going online: `docs/HTTPS.md`. Since flows, nobody's own Python runs, but report templates still run in the
  sandbox, so every account matters. Cloudflare Access or a VPN in front is stronger than the app's sign-in alone.
- With `HTTPS_ONLY`, signing in over the home network's plain HTTP address stops working, but
  `/healthz` still answers there. That address must stay in `ALLOWED_HOSTS` for checks.
- Signing in can wait up to about 20 seconds while a data build is writing to the database.
- Authenticator secrets are stored as they are in the database, and so in its backups.
- Every database backup is a full copy, so the backup folder grows with bronze.
- The user says automatic redeploy needs Portainer Business, so each release needs
  **Pull and redeploy** on the stack.

## One-time release setup (done; needed again only if the repo or server is rebuilt)
- `production` environment limited to the `main` branch, holding the
  `RELEASE_DEPLOY_KEY` secret (required reviewer is an optional extra gate)
- `GH_TOKEN` with Actions: Read and write, so Claude can start the promote workflow
- matching deploy key with write access
- ruleset protecting `release`, with deploy keys as the only bypass
- Portainer Repository stack on `refs/heads/release`

## Next steps
The user has a private checklist artifact, "Benchmarking app checklist", of everything below. When work is finished,
agreed or added, update its tasks too (database collection `items`; change rows, don't republish the page).
Never clear the user's ticks or their own tasks. These files stay the full record.

**Improvements the user picked (2026-12-23)**, from 50 ideas. The user then said: **do everything that doesn't need their
input first, not in batches**. Built since 0.9.14, in 0.10.0: deep links, search everywhere, your
council by default, saved views, breadcrumbs and back links, faster first load (cards read ahead, gzip), council
profile (best/behind, biggest rank changes, gap to median, three-year direction, unusual figures, a summary line on every
card), download any card (CSV, Excel), chart pictures for slides, units on hover, flags in plain words, per person for
every source, maps in every drill-through, Health page (administrators), one-click council report PDF (a PDF now waits
for its owner's flows), plain words under indicator names (publisher's first sentence), five most alike councils,
five flow templates (`gold/recipes.py`), accessibility pass, revised figures for every source (`SourceRevision`).
Still to do without input: per household (needs NRS household estimates as a source), the open data items (Housing
Regulator, earnings survey Scotland tables, homelessness tables 47 and 48), new sources (housing supply and stock,
SPSO and FOI, NRS projections). Needs the user: comments on figures (who sees them: no teams exist), joined views (which joins), the
to-review walk-through. The original plan, in batches:
- A. Finding your way: **deep links first** (user's request, 2026-12-23: every page's state in its address, so it can be
  copied, bookmarked or sent: council, topic, tab, source filter, years, comparison groups, chart or table, breakdown,
  open drill-through panel; also a single figure, an indicator tab, a data map table, a To settle item; saved views,
  sharing a view and back links build on it), search everywhere, your council by default, saved views, breadcrumbs and back links,
  plain-language names; and a faster first load (precompute topic cards after each build).
- B. Comparing: council profile summary, biggest changes, gap to median, trend arrows, outlier flags, similar councils
  by the data, joined views across sources.
- C. Charts: per head and per household, maps, download any card, a chart picture for slides, units on hover.
- D. Trust: revisions history for every source, flags in plain words.
- E. Data: finish the open items (SEPA, the Housing Regulator, the earnings survey's Scotland tables, homelessness tables
  47 and 48), housing supply and stock, SPSO complaints and FOI statistics, NRS population projections.
- F. Sharing and building: one-click council report, share a view by link, comments on figures, flow templates.
- G. Running: admin dashboard, accessibility pass.
- Last: the to-review walk-through, which still waits until the user says to start.
Not picked: recently viewed, keyboard shortcuts, side by side, index to a base year, small multiples, scatter plot, pinned
columns, freshness badge, what changed since your last visit, source health on the data map, justice social work, road
casualties, recorded crime, vacant and derelict land, scheduled reports, report snippets from cards, your own
indicators, targets, guided tour.

1. Confirm the first daily check (06:00) ran on the server.
2. Ask how the new table feels to use, and how connecting Power BI went.
3. **Done 2026-12-21: an in-depth strategy for every public dataset (all 19).** Results and what the engine must
   handle are summed up in `docs/datasets/README.md`. **User's rule: never override the LGBF's own figures**; other
   sources are detail behind the indicators, and differences are recorded as mismatch notes. Child poverty turned out not to need a Stat-Xplore key. The user
   decided to keep the names and contact details in the Care Inspectorate files, as they're already public.
   They also want administrators to be able to remove someone's details: design in
   `docs/datasets/03-care-inspectorate.md`, to build before that source is loaded.
   **Once all have a strategy: building blocks first (`docs/TRANSFORMS.md`), then the LGBF checks and rule pack
   (`docs/datasets/lgbf.md`), then the LFR** (user's decisions). The LFR must cope with yearly changes to the
   files: see "When the files change" in `docs/datasets/02-lfr.md`,
   and `docs/datasets/rule-packs.md` for releasing its rules separately from the app.
   Background: `docs/DATA_SOURCES.md` lists the public datasets behind each indicator, a priority
   order and a storage estimate.
   **Backups onto a separate drive** (user's decision, 2026-12-21): the stack now binds the server's
   `/mnt/data/app-backups` to `/backups`, and backups go to its `benchmarkingapp` folder if the drive's
   `.devenv-backups` marker is there, else to `/data/backups` with a warning. In 0.5.0. The user
   confirmed on 2026-12-21 that the folder and marker exist and that any user can create a folder there. The server has
   a 250 GB SSD (Docker and live data, 124 GB free) and an 8 TB hard disk (backups). If the app couldn't write to a
   marked drive, the backup would fail and the app deliberately wouldn't start. Old copies in `/data/backups` aren't moved or
   deleted. Don't add more data sources until this works (user's request).
4. A demo link without sign-in: designed in `docs/DEMO.md`. Build it after all the other datasets (user's decision).
5. **Built 2026-12-21, in 0.5.0:** account requests that an administrator approves, email addresses with
   password resets, and ntfy notices (`docs/SIGN_UP.md`, `docs/EMAIL.md`). The user still has to choose a mail
   service and an ntfy topic, and put them in Portainer. Until then the app works as before.
6. **Built 2026-12-21, in 0.5.0:** flows of building blocks replace Python notebooks (`docs/TRANSFORMS.md`,
   "As built"). The ready-made report's flow gives byte-for-byte the notebook's datasets on real data.
   Also built: rank changes caused by amendments (user's request), including to councils whose own figure didn't change.
   **LGBF checks and rule pack built 2026-12-21, in 0.5.0** (plans A and B of `docs/datasets/lgbf.md`).
   Pushing `main` will publish `pack-lgbf-1` through `release-packs.yml` (needs the token's Workflows permission to
   push the workflow). Expected indicators is only a warning (user: the count has been under 100 before).
   **The LGBF work is finished** (watcher, moved headers and sheets, damaged files, empty install): for 0.5.1. Next: the LFR.
   **LFR stage 1 built 2026-12-21, not released:** `bronze/lfr.py` saves every workbook, guidance file and blank form
   (138 files, 85 MB, 67 MB in the database, so every backup grows by about that). Tested on the real site. **Stage 2 built the same
   day:** the first rule pack (`packs/lfr/1.json`, `silver/lfr.py`) for education, culture, roads, environment, planning and
   capital; it rebuilds 3,796 of 3,803 LGBF costs. Pushing `main` will publish it as `pack-lfr-1`. Social work (LFR 03) and
   the summary (LFR 00) are in pack 2 (built 2026-12-21, in 0.7.0; it waits for an administrator, as it corrects 35 figures. Release it with the app: 0.6.0 refuses it). **Stage 3 built the same day:**
   `CouncilSpending` (`silver/spending.py`), a Spending tab on 15 cost indicators, and the table in flows and Power BI, in cash and in
   the LGBF's real terms. The user
   agreed the three judgements in the pack (school meals, adult social care capital, integration joint boards). **Small differences wait for the end**
   (user, 2026-12-21): log them in `docs/datasets/to-review.md` for each dataset, then go through them all together. **History sharing was built 2026-12-21, in 0.8.0** (`docs/COLLECTOR.md`): off until the user sets `SHARE_HISTORY`. Next: the other datasets. In 0.6.0. The database grows by about 140 MB in all for the LFR, and so does every backup. The
   collector doesn't watch the LFR yet.
7. **The collector is built, in 0.5.1** (`docs/COLLECTOR.md`): a separate stack that runs the watcher, so the dev container
   needn't keep running. **Running since 2026-12-21** (the user
   showed its log: first check fine, on the HDD). ntfy works on their phone. No real pull request yet. After that: sharing historic files with new
   installs through GitHub releases (agreed 2026-12-21, not built).
8. Maybe: sharing notebooks, datasets and reports, loading one dataset from another notebook, plotting.
