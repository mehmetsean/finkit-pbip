# Design

Status: the file checks, the TMDL round trip, the typed inputs, the CSV loader, the column map, the statement map, `finkit build-data`, the layout graph, the Python reference, the DuckDB reference, the agreement and golden tests, `finkit reference` and the TMDL tables, partitions, parameters and relationships are built. The measures and the other layers are planned, see docs/spec.md.

## Problem
Text-only finance models need checks that cover both syntax and finance meaning.

## Constraints
- All checks are planned to run on a Linux machine with free tools.
- Power BI Desktop and a DAX engine are not available in CI.
- No own TMDL parser or DAX engine.

## Options
See docs/spec.md, "Design options and choice", and docs/adr/.

## Chosen design
Layers, each with its own check: files (built), parse and round trip (built), hygiene and contract (planned), numbers (the Python reference, the DuckDB reference and the agreement tests are built). The Python core is pure functions over typed frozen dataclasses. File reading and the command line sit outside it.

Built data path: `src/finkit/model.py` holds the typed rows (frozen dataclasses, integer cents, no IO; a test checks that it imports no io, cli, csv or pathlib). `src/finkit/io.py` reads CSV files into those rows with caps and checks, `src/finkit/colmap.py` reads the optional column map, and `src/finkit/build.py` turns rows and the statement map into the model CSV files. `src/finkit/cli.py` only parses arguments and prints one `Error:` line on a ValueError. Options and trade-offs for money are in docs/adr/0005-integer-cents.md. The source columns and checks are listed in docs/mapping.md.

Options for the loader: read with pandas or DuckDB (a runtime dependency, rejected because the runtime keeps to the standard library plus duckdb, and duckdb is used only for the SQL reference), or the standard `csv` module in strict mode with explicit caps (chosen).

## Python reference
Module boundaries. The core modules (these seven and `model.py`) import no io, csv, pathlib, os or sys, and none of finkit.readfile, files, colmap, tables, io, build, cli or refout. tests/test_core_imports.py reads the imports of each one with `ast`, including `from finkit import io`, `import os.path` and relative imports, and tests the checker on bad snippets:

- `layout.py`: LayoutLine, Edge, Layout and `build_layout`, which checks the graph and sorts it, children first.
- `statements.py`: the map check, natural sign amounts per line and period, and `evaluate`, which walks the layout.
- `cashflow.py`: the indirect cash flow per period.
- `aging.py`: the five buckets per party and in total.
- `budget.py`: budget against actual per period and P&L line, and the basis point variance.
- `identities.py`: the accounting identities, each a Result(name, ok, detail, skipped), with a status of PASS, FAIL or SKIP.
- `reference.py`: `reference(inputs, map_rows, lines, edges, as_of)` calls the modules above and returns one frozen Reference.

Outside the core: `io.py` has `load_layout` and `load_bridge` next to the other loaders, `refout.py` turns a Reference into the six CSV files and `cli.py` has the `reference` command. Options and trade-offs for the sign rules are in docs/adr/0006-natural-sign-and-cumulative-balance.md. The output files and sign conventions are in docs/mapping.md.

Chosen design: one `evaluate` function computes every statement line, for actual and for budget, so the two cannot drift. The identities are computed from account types, roles and the journal without the layout. The layout is compared with them only on the four lines TOTAL_ASSETS, TOTAL_LIABILITIES, TOTAL_EQUITY and TOTAL_LIABILITIES_AND_EQUITY, and a layout without any of them gets a SKIP line. A check with nothing to check also reports SKIP and does not change the exit status. The aging rules are written once in `aging.py`; a property test checks that its open amounts equal the open_cents of `build-data`.

## DuckDB reference
Two modules, `src/finkit/sqlref.py` and `src/finkit/sqlcheck.py`, compute the same six outputs in SQL on an in-memory DuckDB database, with integer cents (HUGEINT columns). They share the typed inputs, the map rows and the layout (`Layout`, `Edge`, `LayoutLine`) with the Python reference and nothing else. They import none of statements, cashflow, aging, budget, identities, reference, and no io, csv, pathlib, os or sys. tests/test_core_imports.py checks both lists with `ast`, and the core modules may not import duckdb or these two modules.

Chosen design:

- Inputs are inserted into plain tables. The statement values come from a recursive query over the bridge edges that walks from every line to its leaves and multiplies the signs along each path. A balance sheet line sums the running total of its leaves, a P&L line sums the period activity. This is a different algorithm from the Python `evaluate` (children first, one value per line).
- Budget against actual runs the same query twice, once on the actual activity and once on the budget activity, over the union of the journal and budget periods.
- The variance in basis points is integer division with half away from zero, written in SQL.
- The identities are SQL aggregates. A small amount of Python formats the detail text, so the text matches the Python reference.
- `finkit reference --engine sql` runs the map and layout checks of the Python side first, then calls `sql_reference_tables`. The map check and the layout check are shared preconditions, not computed numbers.

Options: a DuckDB reference that reads CSV files itself (rejected, it would add a second loader to keep in step); pandas (rejected, the reference only needs SQL over typed rows); comparing only the totals (rejected, a wrong period or a wrong party would hide).

Agreement is checked as exact text equality of every table, so a difference of one cent, a missing row or a different detail line fails. Complexity: with p periods and P paths from lines to leaves, the path query produces P p rows before the sum, so the work grows with P p. P can grow with the number of shared children in the bridge graph; the shipped layout is a tree. Not timed against a baseline.

Golden files: `scripts/make_golden.py` writes tests/golden/seed-<seed>.json from the Python engine for synthbiz seeds 42, 101 and 102 (12 months, budget and cash flow on). tests/test_golden.py compares both engines with them, checks that the script writes the committed text, and ties the last TOTAL_ASSETS value to the raw ledger sum.

## Complexity
n journal lines, a accounts, p periods, L layout lines, E bridge edges, m invoices and settlements, q parties.

- Layout check and sort: O(L + E) for the checks and the Kahn pass, plus O(L log L) for the heap that picks the smallest line_id among the ready lines and O(a log a) to sort the map rows, so that errors are the same for any row order. Total O(L log L + a log a + E). A cycle is found by walking one stuck line to its stuck children, O(L + E).
- Natural amounts (built): O(n) with hash maps, memory O(L p) in total.
- Evaluation: O((L + E) p) for actual, the same for budget.
- Cash flow: O(n + a).
- Aging: O(m), plus O(q log q) when the files are written sorted.
- Identities: O(n + m + a + p), plus O(p) for the layout totals.

The reference was not timed and no speed claim is made. The rest of the planned algorithms are in docs/spec.md, "Complexity". The built file check reads each file once, so its cost grows with the number of files and bytes. With n rows over all source tables, the loader reads each file once and checks keys with hash maps, so its work grows linearly with n. `build-data` sorts each output table by key and computes the open amounts in one pass over the settlements and one over the invoices. Neither has been timed or compared with a baseline; no speed claim is made.
