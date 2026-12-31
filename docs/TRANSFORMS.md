# Building blocks instead of Python notebooks: design

The user's decision, 2026-12-21: people build their gold datasets from **standard transform blocks**, connected
like FME's transformers, and no longer write Python. **Built 2026-12-21** (in 0.5.0). See "As built" at the end.

## Why
- Nobody's own code runs on the server, so the biggest risk in the app goes. It also makes the demo and account requests safer.
- People who don't write Python can still build what they need.
- A flow is data. The app can check it before running, show what each step does, upgrade it, and explain any figure.
- **The same engine can follow rule packs** ([rule-packs.md](datasets/rule-packs.md)), which were already to be
  "only steps the engine knows". One engine, written and tested once.

## What a flow is
Blocks joined by lines. Data runs from **Read** blocks, through transforms, to **Save dataset** blocks. A block can
take more than one input (join, append) and feed more than one block. Saved as JSON with a format version.

| Group | Blocks |
|---|---|
| Read | The LGBF's indicators, figures and averages (each figure with `period_shown`, the period it really covers in words, beside the LGBF's `year`), expenditure, council spending, **any other source's table** (one long table: area, period, `period_shown`, `lgbf_year`, measure, value, text and a column per breakdown; `gold/sources.py`, copied only for flows that read it), or one of the person's own datasets |
| Rows | Filter (conditions built from lists, no typing code), Keep top or bottom N, Remove duplicates, Sort |
| Columns | Keep or remove, Rename, Change type, Fill blanks, Split text, Join text |
| Calculate | New column from a formula: arithmetic, round, if and case, text, dates, blanks |
| Combine | Join (inner, left, full, with a warning when keys repeat), Append, Look up council details |
| Summarise | Group and summarise (count, sum, mean, median, min, max, first, last), Pivot, Unpivot |
| Benchmarking | Rank within a group, Change since an earlier year, Share of a total, Per head, Real terms, Family group median |
| Write | Save dataset, with column descriptions |

Each block has a short form with columns picked from lists, so it never needs typing a column name.

### Formulas
- A small formula language, parsed by the app into a tree: `if(value > family_median, "Above", "Below")`.
- Only listed functions and the columns that reach that block. Never evaluated as Python or passed to the
  database as text: the app writes the SQL itself, with values as parameters.
- Errors point to the place in the formula, before anything runs.

## Running it
- Each block becomes one step of an SQL query on the person's temporary copy of their silver layer, which `runner.py`
  already makes. Column names come only from known columns, never from what someone typed.
- Still in a separate process with time, memory and row limits, through `run_jobs`, one job at a time. Keep the sandbox for
  that process as a second wall, even though no user code runs.
- Types are tracked through the flow, so a block that needs a number warns when it would get text.
- Saved datasets work as now: reports, the API and other flows read them.

## The editor
- A canvas with blocks and lines, like FME. On a phone, the same flow as a list of steps.
- **Few clicks:** click a block's output to see suggested next blocks. Settings open beside the canvas and apply at once.
  Undo and redo.
- **Inspect any block:** its first 100 rows, row count and columns, worked out up to that block only. A badge on each
  block shows its row count after a run.
- Ready-made flows to start from, including the one behind the ready-made report.
- Plain JavaScript like the report designer, with no build step.

## Moving from notebooks
- **The ready-made report's data** (`DATA` in `reports/starter.py`) becomes a ready-made flow. Everything it does maps to
  blocks: joins, renames, fill blanks, conditions, text, ranks and changes. Check the result against the current one,
  row by row, before switching.
- People's own notebooks stay readable with their last datasets, but can't run or be edited. "Rebuild as a flow" offers
  to start a flow with the same outputs. Tell people on the Notebooks page before the switch.
- Once nobody relies on notebooks, remove `kernel.py`, the notebook pages and the Python packages only notebooks need.
  `sandbox.py` stays for flows and report rendering.
- Reports' own code (`use_code`, Jinja templates) isn't Python and stays as it is, rendered in its locked-down process.

## Effort
Large: engine, formula language, editor and moving the ready-made report. **Built before any dataset strategy is implemented,
including the LGBF rule pack** (user's decision, 2026-12-21).

## As built (2026-12-21)
- Code: `gold/formula.py` (formula language), `gold/blocks.py` (every block's form, column check and work),
  `gold/flow.py` (checking and running a flow), `gold/flow_kernel.py` (the locked-down process),
  `gold/static/gold/flow.js` (the editor). A flow is stored in `Notebook.flow`; models keep their old names, so
  reports, the API and the `Notebook / Dataset` names work unchanged.
- **Runs in pandas inside the sandbox, not as SQL.** Medians, pivots, ranks and the ready-made report's layout
  planning are awkward or impossible in SQLite. Safety is the same: blocks only do what `blocks.py` says, column
  names only come from columns that reach a block, and formulas are trees worked out by `formula.evaluate`, never
  `eval`. The sandbox is unchanged (`sandbox.py`), with the engine imported before it locks down.
- **The ready-made report's data is one block** ("Ready-made report data", four outputs: Latest, Trends, Family
  comparison, Family groups). Its layout planning doesn't fit general blocks, so the block runs the app's own code
  from `reports/starter.py` (never anyone's). Checked on the real data for Stirling and Fife: all four datasets are
  byte-for-byte those the notebook made. `gold/tests.py` repeats that check on test data.
- Blocks left out for now: Per head and Real terms (no population table in silver yet; values already come in
  real terms) and Look up council details (family groups are already on every row).
- Columns are checked before running. Blocks whose columns depend on the data (Pivot, Ready-made report data)
  use those of the last run.
- "Show rows" on any block runs the flow up to that block only (`Run.upto`) and saves nothing. Each run keeps the
  first 100 rows of every block's result.
- **Old notebooks** keep their datasets, can't run or be edited (`runner.NOTEBOOKS_RUN` is on only in the sandbox
  tests, which still try to escape `kernel.py`), and offer "Rebuild as a flow". Ready-made report notebooks that
  nobody changed, apart from council, money basis, years and notes, become flows automatically when the person next
  makes a report or snippets (`starter.update_notebooks`).
- Not done yet: removing `kernel.py` and the notebook pages once nobody needs them.

## The fuller set of blocks (2026-12-31)
The user asked for everything people do with pandas to transform tables, as easy to use as the report designer. The
list was checked against pandas' API (DataFrame, Series.str, Series.dt, GroupBy, Window, reshaping), Power Query's
ribbon, Alteryx, KNIME and dplyr/tidyr. Nothing runs people's code: every block is a form, and the formula language is
the advanced option.

| pandas / others | Block |
|---|---|
| `query`, `isin`, `between`, `str.contains`, `fnmatch` | Filter: tests incl. between, not one of, ends with, matches a pattern; or a formula |
| `head`, `tail`, `iloc`, `groupby().head` | Keep rows by position (first, last, a range, every nth; in groups) |
| `sample` | Random sample (count or percent, repeatable seed, in groups) |
| `drop_duplicates(keep=)` | Remove duplicates: keep first, last or none |
| `dropna(how=, subset=)` | Remove rows with blanks |
| `sort_values(na_position=)` | Sort, blanks first or last, text ignoring capitals |
| `select_dtypes`, `filter(like=)` | Keep or remove columns by name, type or pattern |
| `rename`, `add_prefix`, `str.lower` on names | Rename: one by one, prefix, suffix, replace, tidy, capitals |
| column reordering | Reorder columns (start, end, after a column, A to Z) |
| `astype`, `to_datetime`, `to_numeric` | Change type of several columns: number, whole number, text, date, true/false |
| `fillna`, `ffill`, `bfill`, `interpolate` | Fill blanks: a value, from above or below, between, mean, median, most common, in groups |
| `replace`, `map`, `str.replace` | Replace values: a list of find and replace, whole values or text inside |
| `str.strip/lower/title`, regex clean-up | Tidy text |
| `str.split(expand=)`, `explode` | Split text: one part, into columns, into rows |
| `str.slice`, `str.extract` | Take part of the text (first or last characters, a word, between two texts, the number) |
| `dt.year/month/quarter/day_name` | Date parts, incl. the financial year |
| arithmetic between columns | Quick calculation (column and column or number: +, −, ×, ÷, % of, % change, difference, round, min, max…) |
| `np.where`, `np.select`, `case_when` | Conditional column: tests in order, then a value or another column |
| `cut`, `qcut` | Group numbers into bands: equal bands, quantiles (in groups) or your own edges and names |
| `cumsum`, `cummax`, `expanding` | Running total, count, mean, lowest, highest, product |
| `rolling` | Moving figure, in order and groups |
| `shift` | Value from another row (previous or next) |
| `cumcount` | Number the rows |
| `sum(axis=1)`, `idxmax(axis=1)` | Figure across columns, incl. which column is highest or lowest |
| z-scores, min-max, index to a base | Rescale (z-score, robust, 0 to 1, % of highest, index = 100 at a chosen row) |
| `merge(how=)`, `indicator` | Join: inner, left, right, full, only matching (semi), only not matching (anti), every pair (cross) |
| `concat(join=)` | Append: all columns or only shared ones, with a column saying where each row came from |
| `groupby().agg` | Group and summarise, now also std, var, quartiles, filled count, most common, joined text |
| `pivot_table(aggfunc, fill_value)` | Pivot, with median and last and a fill value |
| `melt(id_vars=)` | Unpivot these columns, or all but these |
| `value_counts(normalize=)` | Count each value, with shares |
| `T` | Swap rows and columns (last block; up to 500 rows) |
| `describe`, `info` | Describe the columns (type, blanks, distinct, lowest, highest, mean, median, std, most common) |
| `corr(method=)` | Correlation between pairs of columns (Pearson or Spearman) |
| `rank(method=, pct=)` | Rank: ties as lowest, dense, in order, average, or percentile |
| `groupby().transform` | Group figure: also std, quartiles, first, last |

The formula language gained logic (`coalesce`, `in_list`, `between`), numbers (`mod`, `power`, `log`, `clamp`,
`percent_change`, `divide` with a fallback), text (`title`, `mid`, `find`, `split_part`, `text_between`, `pad`,
`first_number`, `matches`) and dates (`date`, `year`, `quarter`, `month_name`, `financial_year`, `days_between`,
`add_days`, `add_months`, `format_date` with patterns like `D MMMM YYYY`). Dates are kept as ISO text, read from ISO,
day-first or Excel serial numbers.

### The editor
- **Find a block**: a search box over names, help and other tools' words (`vlookup`, `melt`, `cumsum`, `np.where`).
- Fields that need no typing: ticks, multiple choices, lists of replacements, tests with "then", bands. Value boxes
  suggest the column's values from the last run. Column lists filter by type and offer "all the number columns".
- Formulas: an "Insert a function" list by group that puts in a template, operator buttons, and every function listed.
- A note on any block, shown on the canvas. Duplicate a block. "Show rows" follows the chosen block.
- Code: new blocks are in `gold/transforms.py` (no Django) with their own `BLOCKS`, `plan` and `run`, merged into
  `blocks.BLOCKS`; `blocks.PALETTE` orders the list. Field types: `tick`, `options`, `replacements`, `rules`, `bins`,
  `value`; `kinds` limits a column list by type; `when: [field, "*"]` shows a field once another is set.
- Old flows read as before. Convert and Fill now take several columns: an old single `column` becomes `columns`
  when the flow is next saved. Text now sorts ignoring capitals.
