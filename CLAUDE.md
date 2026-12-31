# benchmarkingapp

Django 6.1 + SQLite, one image, one Portainer stack. Read `docs/HANDOVER.md` first.

- Set up: `.devenv/setup.sh`
- Test: `DEBUG=true uv run python manage.py test`
- Lint: `uv run ruff check . && uv run ruff format --check .`
- Dev server: `DEBUG=true ALLOWED_HOSTS=$DEV_HOST uv run python manage.py runserver 0.0.0.0:8000`
- Test the real image: `docker buildx build --builder devenv --target smoke --build-arg APP_VERSION=X.Y.Z .`
  (`deploy/smoke-test.sh` runs during the build, because `docker run` isn't available)

## Data layers
- `bronze/`: source files exactly as published, append-only (database triggers enforce it).
  Never clean or rename here. Files are listed in `bronze/sources.py`.
  `parse.find_table` finds the header's sheet and line by the known column names, or refuses the file. The answer is
  saved in `Snapshot.place`, so later rules never change how an old version reads.
  Every original is kept, but parsed rows only for each source's latest version (`storage.py`; the triggers allow
  only that). **Read rows with `Snapshot.cells()`**, never `snapshot.rows`: it reads old versions from the original.
  - `lfr.py` saves the council spending workbooks from gov.scot, found from its collection page, as originals only
    (`lfr_<year>_<return>`, no `Row`s: one sheet per council). One `lfr` check a day covers them all.
  - `history.py` loads the shared earlier versions, on a new install or when asked (`docs/COLLECTOR.md`). So versions are ordered
    by `ingested_at`, never by id: use `Snapshot.older()`.
- `silver/`: latest version, uniform names, typed, one row per key. `mappings.py` holds the known names,
  `automap.py` picks columns (user's choice, then known name, then best guess), and
  `build.py` rebuilds the tables. Choices made on the mapping page live in the database.
  - `amendments.py`: compares saved versions to find amended figures. `calculate.rank_amendments` records the rank
    changes they caused, also to councils whose own figure didn't change. The publisher's
    corrections list is only checked against these; never treat it as evidence.
  - `properties.py`: every indicator property, its source and default. Edits are stored in
    `IndicatorEdit`, per person, as differences from the starting values. `SECTIONS` are the
    column sets of the editable table. `static/silver/sheet.js` edits cells in the table and on an
    indicator's Properties tab, and saves through `indicator_edit`: all the changes sent, or none.
  - `layer.py` gives one person's view. **Pages must read indicators, values and averages
    through it**, never from the models directly. Rows with no `owner` are shared; a person
    gets their own rows only for indicators they edited.
  - `checks.py` runs before a version replaces the clean data, and holds it back on problems (lost councils, years
    or codes, cut short, unit changes, swapped columns, unproved guessed number columns) until an admin accepts it.
  - `packs.py` reads the rule packs in `packs/<source>/<number>.json`: data only, never code. A change of names,
    ids or spellings is a **new pack number**, never an edit to a published one; run `manage.py check_packs`.
  - `lfr.py` reads council spending from the LFR workbooks by `packs/lfr/` (every return since pack 3; pension funds are `bodies`, not councils), and `lfr_sheet.py` turns a form into figures
    with their headings. Find things by their words, never a row or column. Unknown names are reported, never guessed.
    After any change run `check_packs` where the workbooks are saved (`ingest_lfr`): expect no unknown names or faults.
    Then run `replay_lfr` (about a minute): past years as if newly published. Expect no wrong figures.
  - `review.py`, `lfr_names.py` and `name_views.py`: the To settle page, where people settle names the rules lack (`docs/NAMES.md`).
    `collector_api.py` and `drafts.py` link it to the owner's collector. Its listening process must never get `GH_TOKEN` or serve anything
    unsigned. The collector makes its own key: never make, ask for or print it.
    `lfr_form.py` reads the blank form early; never settle anything from it, as it has no figures.
    `guidance.py` finds what the PDFs say (read only by `pdf_kernel.py`, in the sandbox). Settle a name without a person only on
    the guidance's outright statement, never on likeness. `ask_claude.py` is the copy-and-paste prompt: a reply only fills in the form.
  - `spending.py` loads those figures into `CouncilSpending`, one workbook at a time, with its own checks and `Build`s
    (`lfr_<year>_<return>`). Raise its `VERSION` when its logic changes. The pack's `costs` say what makes up each LGBF cost.
    `cost_checks.py` rebuilds those costs after each load and notes where they differ from the LGBF: a test of our reading. `Trial` does it for draft rules in the collector.
    Known ones stay quiet; a new one is told once. Expect 24 of 5,019 (December 2026, `to-review.md`).
    `prices.py` takes real terms' yearly factors from the LGBF's own files. Never use another index.
  - `watch.py`, `propose.py`, `github.py` and `watch_sources` run only in the collector, a separate optional stack
    (`docs/COLLECTOR.md`), and draft a new pack as a pull request from a `pack/...` branch when a file's layout changes.
    **Every source follows the same steps** (user's rule): `watch_tables.py` watches the other sources' tables as `watch.py` does the
    LGBF's files, and drafts the next pack only on proof. A new source needs nothing more there; check `watch_sources` covers it.
    `share.py` adds the saved files to the `history-<family>` release if `SHARE_HISTORY` names them; `all` (the default, user's choice) is every source under the OGL. A source with unclear terms goes in `share.OWN_TERMS`, so it's shared only when named.
    They must never write elsewhere, force, merge or publish anything else. Never run `watch_sources` on the app's own database.
    Check `gh pr list` when starting a chat: the user isn't notified without ntfy.
  - The other sources (PHS, the Housing Regulator, SEPA, NRS, Nomis, ASHE, DESNZ, Ofcom, DWP, SDS, children's social work, free personal care, school statistics, the Welfare Fund, planning, Council Tax, the household survey, councils' climate reports, the Care Inspectorate, homelessness, public sector employment and non-domestic rates so far): `bronze/public.py` saves their files (`Linked` finds a file on a
    page by its link's title, never a guess, with `years` for a title holding its year; `Yearly` saves a file a year as `<key>_<year>` (`split`, `after`: words after the year, `since`); `Collected` follows a gov.scot collection to the newest year's page; `Nomis` joins an API's pages, only when the
    dataset's date changes; `Newest` takes the newest year's page that links the file; `GovUk` finds a GOV.UK page's file by title through its content API; `EachYear` saves `<key>_<year>` from each year's own page, with `earlier` years elsewhere (`split`: "2024-25" pages, saved by the first year); `GovUkLatest` follows a GOV.UK collection's latest release; `Quarterly` saves each release linked from a collection as `<key>_<YYYYMM>`, the month it ends ("for 2nd Quarter 2026" too); `Downloads` saves each year's file from a page of labelled downloads, by the label's year), `tidy.py` reads any table by `packs/<source>/` (no
    Django), `areas.py` names councils by any code or spelling, `datasets.py` builds `SourceValue`, one generic table (a pack's `each_row` keeps a list, such as a log,
    line by line; `period_of_file` gives each file's period from its title, `header_lines: 2` joins a two-line header,
    `periods_across` reads years as columns, `occurrence` picks a repeated column name). Sheets are named by whole words; years from 1800 (engine 9).
    Engine 11: `area.only: "scotland"` keeps a UK-wide table's Scottish rows; only the sheets a table names are read;
    `member` may list a few plain names; a breakdown's `first` is shown first; `periods_across.measures` (several
    measures' year columns), "FYE 2024" years and the `fraction` unit. A month-dated table is monthly on the
    council page only with several months a year (Ofcom's releases are yearly).
    Engine 13: `section` headings may hold `{n}` (any table number, for tables renumbered yearly) and `{year}`; "[a]" and
    "<4" cells are marks; a period's note ("2025-2026 [n]") flags its line; "2019 Quarter 1".
    Engine 10: `section` reads lines between two headings (two tables on a sheet), `area.scotland` names Scotland's line, and
    "2025 [p]" year columns keep p or r as the flag. Keep a table under ~300,000 rows (memory): split by breakdown if bigger.
    Revisions: `datasets.record_revisions` notes each figure a new version of a file changed (`SourceRevision`, only with the same
    rules, rounding alone isn't one); `find_revisions` (the scheduler, once) finds those in versions saved before; `/data/revisions/`.
    Downloads send `ingest.AGENT`, a plain User-Agent of our own (NRS refuses Python's): never a browser's. And
    `rebuilds.py` checks the LGBF figures they're behind
    (`tolerance=None`: only the LGBF's own rounding). `explain` calls a difference a publisher's correction only if
    the old values give the LGBF's figure exactly; `older_match` (SEPA) names the older version of the source's figure that
    gives the LGBF's, where the LGBF hasn't taken in the newest; `spread` gives the range rounded counts allow. Raise `datasets.VERSION` when reading changes. Raising `packs.ENGINE` alone rebuilds nothing (`BASE_ENGINE`): only packs declaring a newer engine. **Keep each source's own period**; the LGBF year is a separate
    field by a proved rule, as LGBF years label calendar years as split years. A new source: its files, its pack, its
    family in `packs.TABLES`, its rebuilds, then `manage.py ingest_public <source>` and `check_packs`.
  - **The Care Inspectorate's Datastore holds personal details** (managers, contacts; childminders are people at home).
    `bronze/removal.py` blanks a service's details in every saved file and in each new one before it's saved
    (Data → Removing someone's details; the scheduler does it, and tells the collector). It's the only change to bronze the
    database allows, only for `ci_` files (bronze 0006). Its pack reads registration numbers, never names or contacts;
    keep it so. It's never shared (`share.NEVER`). `Monthly` finds its files: each March since 2015, every month since.
  - `periods.py`: the period each LGBF figure really covers (`period`, beside the LGBF's `year`), set in enrichment from
    the LGBF pack's `periods`. The LGBF labels calendar years, months and pooled surveys as split years. Only proved or
    stated rules; otherwise the label stays, marked not confirmed. Show `row|period` on pages, not `row.year`.
  - `enrich.py` runs after `build.py` and fills in ranks, changes and averages
    (`calculate.py`). Raise `BUILD_VERSION` or `ENRICH_VERSION` when their logic changes.
  - The user wants all of this in silver. Gold is only for what people make themselves.
  - **Never override the LGBF's own figures.** Other sources sit behind the indicators as detail; figures rebuilt from
    them are checks, and differences become mismatch notes (`docs/datasets/README.md`).
    Log them in `docs/datasets/to-review.md` and carry on: the user goes through them all at the end.
- **Layout: council first** (user's choice, 2026-12-21). The sidebar: Overview, Councils, Indicators (LGBF), Data map,
  Sources and data; then Yours: My groups, My datasets, Reports, Connect.
  - `silver/council_views.py`: a council's figures from every source by topic. **No source is set apart** (user's
    request, 2026-12-22): each topic holds the LGBF's indicators and the other sources' tables (`silver/topics.py` places
    each table; a new source needs its rule there), with a filter by source and the source on each card. Council spending stays its own topic, **over a range of years, never one year**, beside Scotland, the family group, people's own groups
    (`core.models.CouncilGroup`, owner only) and chosen councils. `compare.py` (no Django) makes the series.
    **Comparisons are calculated medians, never the publishers' averages** (user's choice, as in their LGBF report
    repo): Scotland and family groups from `IndicatorAverage.value_median`; labels say what they're the median of.
  - `core/linechart.py` draws the charts as SVG on the server, **on the table's columns** (PC first, user's request:
    each point above its period's column, the chart as wide as the page), in the condensed report's style (user's choice: smoothed
    lines from `reports/charts.py`, the family group's range as a grey band, dashed years): colours by kind (`.k-council` and so on in `app.css`),
    never by rank; every line named at its end, a tooltip on each point, and a table beside it.
  - `detail.py`: an indicator's **Detail** tab (user's request, 2026-12-23): the source tables its rebuild reads (`Rebuild.table`,
    `shows` for what's first), broken down by any breakdown, within the council, across a group (family, all, own) and over time,
    in the table's own periods, with medians we work out. Cost indicators' Detail is the spending page, with the same parts across councils.
    Chart or table (`?view=table`); `detail_charts.py` draws the charts on the server. A new rebuild with a `table` gives
    its indicator a Detail tab by itself.
  - `drill.py`: drill-through from a table cell (user's request). A cell with `data-drill` (`core/static/core/drill.js`) opens,
    in a side panel, that figure over time beside the group's councils, highest first, with our medians: hover says so,
    a click opens it, a right-click offers it, its own page or copying the figure. The page that shows the figure answers
    with `drill=...` (`panel=1` for the panel alone), working it out as it already does; LGBF figures use `indicator-drill`.
  - `profile.py` (no Django): a council overview's gap to its family group's median, direction over three years and
    unusual figures (robust z-score). Better or worse only from an indicator's own `aim`; `council_profile` uses it.
  - `mismatches.py` turns the differences recorded by `rebuilds.py` and `cost_checks.py` into notes beside LGBF
    figures, on the council and indicator pages. They never change the figure.
  - The ready-made report's data step (`reports/starter.DATA`) puts the true period in `year`, and the LGBF's
    label in `lgbf_year`.
  - `core/diagram.py` draws the data map (`/map/`): each source's tables in a dashed box, joined to the shared councils
    and periods. A new source table appears by itself; its checks show where `Rebuild.table` names it.
- `gold/`: people's own datasets, made by flows of building blocks from their own silver layer (`docs/TRANSFORMS.md`).
  The model is still called `Notebook`, with the flow in `flow`. Old Python notebooks can't run (`NOTEBOOKS_RUN`).
  - Flows read every source's tables (`gold/sources.py`: copied only when read; a rebuilt table reruns the flows that read
    it). Figures and averages carry `period_shown`. A saved dataset holds up to 250,000 rows.
  - `formula.py`, `blocks.py` and `flow.py` have no Django: they also run in `flow_kernel.py`. A new block needs its
    form in `BLOCKS`, a check in `plan()` and its work in `run()`. Never `eval` or build SQL from what people type.
    `transforms.py` (no Django either) holds the newer blocks, merged into `blocks.BLOCKS`; `blocks.PALETTE` orders
    the list, and `WORDS` in `flow.js` lets the search find a block by other tools' names. **Everything people do
    with pandas to a table should be a block** (user's request, 2026-12-31): a form, never code (`docs/TRANSFORMS.md`).
    Formula functions need a `FUNCTION_GROUPS` entry. A changed setting keeps old flows reading (`flow.clean`).
  - `run_jobs` (in `core`, its own process) sends the outbox, makes PDFs and runs flows, one at a time. `runner.py`
    copies the owner's silver layer to a temporary database and starts `flow_kernel.py` as a separate process.
  - `sandbox.py` locks that process down before any user code runs. **Never weaken it or let code
    run without it.** `gold/tests.py` tries to escape; add a case for anything you open up.
  - Treat everything the kernel sends back as untrusted.
- `reports/`: pages and snippets designed in the app, filled from the owner's gold datasets.
  - `designs.py` cleans a visual design and compiles it to Jinja2 and CSS. With `use_code`, the
    person's own code is used instead. Designs name datasets as `Notebook / Dataset`.
  - `render.py` starts `render_kernel.py`, which fills templates in the notebook sandbox.
    `export.py` starts `print_kernel.py`, which runs Selenium and Chrome limited by Landlock.
    Reports are people's own HTML: **never render or print them outside those processes**, let
    the preview iframe run scripts, or loosen `POLICY`.
  - **Everything in the designer can be done without code** (user's rule); code is only an extra. `static/reports/designer.js`
    (canvas, choosing, saving) with `designer/ui.js` (controls), `designer/tokens.js` (data in text as chips: a chip is a Jinja
    expression `build()` writes and `parse()` reads back, anything else stays a code chip) and `designer/panels.js` (the tabs).
    A new setting: clean it in `designs.py`, write CSS only when it isn't the default (older designs must look the same),
    and give it a control. Conditions become `test()`, summaries `summary()`, sums `calc()` (in `render_kernel.py`).
  - `charts.py` draws SVG and `pictures.py` has the built-in SVG map, logo and icons.
    Never assume 8 councils in a family group or 32 in Scotland: results are often missing, so
    use `family_count` and `scot_count`, and say when there's no result.
    `starter.py` is the ready-made report (full or condensed) and snippets; the condensed
    layout's packing is in the `DATA` cell. Theme icons are in `pictures.THEMES`, `icon()` in templates. If `DATA` or the data card changes, add the
    old version's hash to `OLD_DATA` / `OLD_DATA_CARD`, so untouched copies can be updated. Compare changes to it with `_ref/LGBF/FinalReport.pdf`. `static/reports/designer.js`
    is the designer: plain JavaScript modules, no build step (`config/storage.py` hashes their imports).
- `api/`: the read-only OData 4 API (`/api/odata/`) and the Connect page with people's tokens.
  - `tables.py` lists what someone can read, as Django querysets. Datasets go in a temporary SQLite
    table. New silver tables need adding there. `query.py` uses odata-query to parse queries.
  - **Only a table's own columns and `FUNCTIONS` may reach the parser's Django part**: it would
    follow links to other tables, such as passwords in accounts.
  - Blanks and letter case must behave as in OData, not SQL, or Power BI's filters give wrong rows.
- `accounts/`: custom user model, setup, sign-in and People pages. Every page needs a signed-in
  user unless marked `login_not_required`. `admin_required` guards what everyone shares.
  In tests, use `accounts.testing.SignedIn`.
  - The demo link (`accounts/demo.py`, off until an administrator turns it on): temporary visitors, removed with all they made. A page a visitor
    mustn't use goes in `demo.NOT_IN_DEMO`. `docs/SIGN_UP.md`.
  - Account requests (`ask`, off until an administrator turns them on), email addresses confirmed by link,
    password resets and ntfy notices: `docs/SIGN_UP.md`, `docs/EMAIL.md`. Emails and notices go through `Outbox`;
    never put personal data in a notice or a log. Links in emails come from `APP_URL`, never the request.
  - django-allauth does sign-in, limits and two-step sign-in. Only the pages in `config/urls.py`
    are exposed; never include `allauth.urls`, which adds sign-up and email pages. Its templates
    are replaced in `accounts/templates/{account,mfa}`.
  - `HTTPS_ONLY` is the switch for the internet (`docs/HTTPS.md`). It must stay off by default,
    because the app is also used over plain HTTP at home. `/healthz` is exempt from its redirect.
  - The content policy (`SECURE_CSP`) allows only our own script files: no inline scripts.
- `deploy/tailscale.sh` gives the optional HTTPS address (`TAILSCALE`). It must never stop the app,
  and `public` must never work without `HTTPS_ONLY`.
- **Logs** (user's request, 2026-12-24): every failure must be diagnosable from the container's log alone. Lines carry the
  time, level, process (`config/logs.py`: web, run_scheduler, run_jobs, run_collector) and module. A caught error is
  logged with what was being done (source, file, address, run or report id) and why: `logger.exception` for the
  unexpected, its message for the expected, never a bare `except: continue` or only the error's class. Never log
  personal data, email addresses, tokens, keys, signatures or the ntfy topic (`accounts.outbox.why_unsent`).
- **Nothing bulky on the SSD** (user's request, 2026-12-28): with `DRIVE` (the release stack's `/drive`, the HDD folder with
  the `.devenv-backups` marker) the app's data, Tailscale's state and `TMPDIR` are in `benchmarkingapp/data` there, and it waits
  for the drive rather than write elsewhere; `deploy/move-data.py` moved the old `/data` volume across once (0.10.2). The collector
  is on the HDD too. Docker's own logs (SSD) are capped in both stacks. A new kind of file goes under `DATA_DIR` or `TMPDIR`, never
  a fixed path. Chrome's socket limits the temp path's length: keep `DRIVE` short.
- A migration that alters a bronze table must recreate its triggers (see bronze 0002).
- **Deep links** (user's request): every view's state is in its address. A page that chooses anything itself (a
  remembered choice, the person's own council, a default) passes the whole address as `address`, which `nav.js` puts in
  the address bar; `open=` reopens a drill-through panel; cards, data map tables and To settle items have ids, and
  `data-copy-link` copies a link. A new page or filter keeps to this.
- `core/search.py`: search everywhere, from the box at the top of the sidebar (`search.js` lists results as you type).
  It finds only what the person can see; a new kind of thing people look for gets added there.
- Design: few clicks matter most (user's request). Act on choices straight away (`data-submit` and
  `data-go` in `nav.js`, `filter.js`), and put actions in lists. Colours are variables in `app.css`,
  for light and dark; the purple is the reports' own.
  - **Appearance** (user's request, 2026-12-31): each person picks one of ten styles, light or dark, an accent colour,
    background, sidebar, fonts, text size and corners (`core/themes.py`, `themes.css`, `User.theme`). Classes go on
    `<html>` and the colours in the page's `<style id="theme">`, worked out on the server. **New CSS uses the variables**
    (colours, `--radius-*`, `--font`, `--font-head`, `--on-brand`, `--side-strong`, `--scroll-*`), never fixed values,
    or the looks miss it. Text on any accent keeps 4.5:1 (`ThemeTests`). Status and chart colours never change.
- `core` `run_scheduler` runs beside the web server: daily ingest, then any stale builds. The Data page's "Check for new files now"
  only leaves an `UpdateRequest` for it (`updates.py`), so two checks never run together. `upkeep.py` makes nightly
  backups with `deploy/sqlite-backup.py --daily` and warns about failed backups, a missing drive and low space.
- By hand: `uv run python manage.py ingest_spatialhub`, `... ingest_lfr`, `... automap [--dry-run]`.

The repo is **public**: no secrets, LAN addresses or personal emails, including in commits.

## Releasing X.Y.Z
0. Check for a newer stable `tailscale/tailscale` version and update the `Dockerfile`: it faces the internet.
1. In one commit: set the tag in `deploy/portainer-stack.yml` and `deploy/collector-stack.yml`, `version` in
   `pyproject.toml` (then `uv lock`), and update `CHANGELOG.md`, `docs/HANDOVER.md`
   and `deploy/stack.env.example`.
   The promote workflow needs the stack file **at the tag** to name that version.
2. Run the checks above. Push `main`, then tag `vX.Y.Z` and push the tag.
3. `release-image.yml` smoke-tests and publishes the image. Wait for it to pass.
4. Promote only when the user has asked in chat for that exact version to go live:
   `gh workflow run promote-release.yml -f version=X.Y.Z`, then `gh run watch`.
   "Make a release" means steps 1-3 only. Never push to `release` directly.
5. The user says automatic redeploy isn't available in their Portainer edition. Tell them
   to open the release stack and tap **Pull and redeploy**, then check `$APP_URL/healthz`.
