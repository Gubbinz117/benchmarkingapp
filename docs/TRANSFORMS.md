# Building blocks instead of Python notebooks: design

The user's decision, 2026-12-21: people build their gold datasets from **standard transform blocks**, connected
like FME's transformers, and no longer write Python. Not built.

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
| Read | An indicator table, values, averages, expenditure, any newer silver table, or one of the person's own datasets |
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
