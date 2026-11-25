# Design

Status: the file checks, the TMDL round trip, the typed inputs, the CSV loader, the column map, the statement map, `finkit build-data`, the layout graph, the Python reference and `finkit reference` are built. The rest is planned, see docs/spec.md.

## Problem
Text-only finance models need checks that cover both syntax and finance meaning.

## Constraints
- All checks are planned to run on a Linux machine with free tools.
- Power BI Desktop and a DAX engine are not available in CI.
- No own TMDL parser or DAX engine.

## Options
See docs/spec.md, "Design options and choice", and docs/adr/.

## Chosen design
Layers, each with its own check: files (built), parse and round trip (built), hygiene and contract (planned), numbers (the Python reference is built, the DuckDB reference and the agreement tests are planned). The Python core is pure functions over typed frozen dataclasses. File reading and the command line sit outside it.

Built data path: `src/finkit/model.py` holds the typed rows (frozen dataclasses, integer cents, no IO; a test checks that it imports no io, cli, csv or pathlib). `src/finkit/io.py` reads CSV files into those rows with caps and checks, `src/finkit/colmap.py` reads the optional column map, and `src/finkit/build.py` turns rows and the statement map into the model CSV files. `src/finkit/cli.py` only parses arguments and prints one `Error:` line on a ValueError. Options and trade-offs for money are in docs/adr/0005-integer-cents.md. The source columns and checks are listed in docs/mapping.md.

Options for the loader: read with pandas or DuckDB (a runtime dependency, rejected because the spec keeps the runtime to the standard library plus duckdb for the later reference), or the standard `csv` module in strict mode with explicit caps (chosen).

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

## Complexity
n journal lines, a accounts, p periods, L layout lines, E bridge edges, m invoices and settlements, q parties.

- Layout check and sort: O(L + E) for the checks and the Kahn pass, plus O(L log L) for the heap that picks the smallest line_id among the ready lines and O(a log a) to sort the map rows, so that errors are the same for any row order. Total O(L log L + a log a + E). A cycle is found by walking one stuck line to its stuck children, O(L + E).
- Natural amounts (built): O(n) with hash maps, memory O(L p) in total.
- Evaluation: O((L + E) p) for actual, the same for budget.
- Cash flow: O(n + a).
- Aging: O(m), plus O(q log q) when the files are written sorted.
- Identities: O(n + m + a + p), plus O(p) for the layout totals.

The reference was not timed and no speed claim is made. The rest of the planned algorithms are in docs/spec.md, "Complexity". The built file check reads each file once, so its cost grows with the number of files and bytes. With n rows over all source tables, the loader reads each file once and checks keys with hash maps, so its work grows linearly with n. `build-data` sorts each output table by key and computes the open amounts in one pass over the settlements and one over the invoices. Neither has been timed or compared with a baseline; no speed claim is made.
