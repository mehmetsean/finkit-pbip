# Design

Status: the file checks, the TMDL round trip, the typed inputs, the CSV loader, the column map, the statement map, `finkit build-data`, the layout graph, the Python reference, the DuckDB reference, the agreement and golden tests, `finkit reference`, the TMDL tables, partitions, parameters and relationships, the DAX measures (as text, not run on an engine), the query files, the contract with its snapshot, `finkit compare`, five shared M queries with a checker and a Python reference of their table steps (as text, not run on an engine), three security roles with their reader, contract lines and Python row reference (as text, not run on an engine), one calculation group with its grammar, reader, contract lines and Python series reference (as text, not run on an engine), one field parameter table with its row grammar, reader, contract lines and Python reference of the choices (as text, not run on an engine), one report in PBIR text with three pages, a strict reader, contract lines and a Python view of its visuals (as text, not opened in Power BI), the mutation benchmark, the timing table (docs/benchmark.md), `finkit site`, the local check page, the mapping guide with a worked example, the limits page (docs/limits.md) and the performance notes (docs/performance.md, nothing measured on an engine) are built. The hygiene layer is a manual guide (docs/best-practice-rules.md, docs/adr/0010-best-practice-rules-manual.md). Not built: `finkit mutate`, the retained earnings identity, the decision records for spec decisions 6 and 7, a workflow linter and the optional engine check (decision 7) (docs/spec.md).

## Problem
Text-only finance models need checks that cover both syntax and finance meaning.

## Constraints
- All checks are meant to run on a Linux machine with free tools. So far only the TMDL round trip has been run on Linux, in Docker (scripts/tmdl_check_docker.sh). The other recorded runs were on macOS.
- Power BI Desktop and a DAX engine are not available in CI.
- No own TMDL parser or DAX engine.

## Options
See docs/spec.md, "Design options and choice", and docs/adr/.

## Chosen design
Layers, each with its own check: files (built), parse and round trip (built), contract (built, run by pytest and by `finkit check --contract`), hygiene (manual, see docs/best-practice-rules.md, not run in CI), numbers (the Python reference, the DuckDB reference and the agreement tests are built). The Python core is pure functions over typed frozen dataclasses. File reading and the command line sit outside it.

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

Outside the core: `io.py` has `load_layout` and `load_bridge` next to the other loaders, `refout.py` turns a Reference into the seven CSV files and `cli.py` has the `reference` command. Options and trade-offs for the sign rules are in docs/adr/0006-natural-sign-and-cumulative-balance.md. The output files and sign conventions are in docs/mapping.md.

Chosen design: one `evaluate` function computes every statement line, for actual and for budget, so the two cannot drift. The identities are computed from account types, roles and the journal without the layout. The layout is compared with them only on the four lines TOTAL_ASSETS, TOTAL_LIABILITIES, TOTAL_EQUITY and TOTAL_LIABILITIES_AND_EQUITY, and a layout without any of them gets a SKIP line. A check with nothing to check also reports SKIP and does not change the exit status. The aging rules are written once in `aging.py`; a property test checks that its open amounts equal the open_cents of `build-data`.

## DuckDB reference
Two modules, `src/finkit/sqlref.py` and `src/finkit/sqlcheck.py`, compute the same seven outputs in SQL on an in-memory DuckDB database, with integer cents (HUGEINT columns). They share the typed inputs, the map rows and the layout (`Layout`, `Edge`, `LayoutLine`) with the Python reference and nothing else. They import none of statements, cashflow, aging, budget, identities, reference, and no io, csv, pathlib, os or sys. tests/test_core_imports.py checks both lists with `ast`, and the core modules may not import duckdb or these two modules.

Chosen design:

- Inputs are inserted into plain tables. The statement values come from a recursive query over the bridge edges that walks from every line to its leaves and multiplies the signs along each path. A balance sheet line sums the running total of its leaves, a P&L line sums the period activity. This is a different algorithm from the Python `evaluate` (children first, one value per line).
- Budget against actual runs the same query twice, once on the actual activity and once on the budget activity, over the union of the journal and budget periods.
- The variance in basis points is integer division with half away from zero, written in SQL.
- The identities are SQL aggregates. A small amount of Python formats the detail text, so the text matches the Python reference.
- `finkit reference --engine sql` runs the map and layout checks of the Python side first, then calls `sql_reference_tables`. The map check and the layout check are shared preconditions, not computed numbers.

Options: a DuckDB reference that reads CSV files itself (rejected, it would add a second loader to keep in step); pandas (rejected, the reference only needs SQL over typed rows); comparing only the totals (rejected, a wrong period or a wrong party would hide).

Agreement is checked as exact text equality of every table, so a difference of one cent, a missing row or a different detail line fails. Complexity: with p periods and P paths from lines to leaves, the path query produces P p rows before the sum, so the work grows with P p. P can grow with the number of shared children in the bridge graph; the shipped layout is a tree. Not timed against a baseline.

Golden files: `scripts/make_golden.py` writes tests/golden/seed-<seed>.json from the Python engine for synthbiz seeds 42, 101 and 102 (12 months, budget and cash flow on). tests/test_golden.py compares both engines with them, checks that the script writes the committed text, and ties the last TOTAL_ASSETS value to the raw ledger sum.

## DAX measures, queries, contract and compare
Problem: the model must give statement amounts from the layout data, in a language that no check here can run, and a reader with an engine must be able to compare the engine with the reference.

Constraints: no DAX engine on Linux, no own DAX interpreter, integer cents, one place for the rules.

Options for subtotals:
- One measure per statement line. Rejected in docs/adr/0002-data-driven-statement-layout.md.
- One measure that unrolls the bridge to a fixed number of levels. The shipped layout needs six levels (TOTAL_LIABILITIES_AND_EQUITY down to REVENUE), and a deeper layout would give wrong subtotals without an error.
- One measure over a flat table of leaf factors, written by `finkit build-data` from the same graph (chosen, docs/adr/0009-leaf-factor-bridge.md). The table has at most one row for each pair of a line and a leaf under it.

Chosen design: Statement Amount sums factor times leaf amount over the BridgeLeaf rows of the line. A leaf amount is the activity of a PL line or the balance up to the last date for a BS line, taken from the hidden helper measures. Actual, Budget, Variance and Variance Percent reuse it, YTD and Prior Year change the date filter, and the checks and the aging buckets are plain CALCULATE sums with variables. Variance Percent is written with whole number division (QUOTIENT); how an engine evaluates it was not checked. Display scaling is not applied.

Options for the numbers check: a DAX interpreter (rejected, docs/spec.md), running an engine in CI (optional, planned, needs a personal account), or shipped queries plus `finkit compare` (chosen). The queries are generated from src/finkit/daxspec.py, which keeps the query text, the measure names and the compare logic in step; tests/test_dax_measures.py checks that every committed file is what the script writes.

Options for the contract: ask the serializer to export JSON (the plan in docs/spec.md; it needs .NET in every run of the test), or read the shipped text in Python with a small reader (chosen, so that pytest runs it everywhere). The reader (src/finkit/tmdlread.py) handles only the form the serializer writes back, which the round trip keeps; any other form fails with a line number. The contract is a list of text lines per section so that a diff shows what changed. The snapshot stores one SHA-256 per expression after white space is cut to single spaces.

Complexity: with n bytes of TMDL text, reading and checking the contract is O(n) plus a sort of the contract lines. The reader makes one pass over the lines, and the checks for repeated names keep a set of the names seen and stop at the first repeat, so they are O(items) and not O(items squared); tests/test_scale.py runs 50,000 columns, measures, tables, relationships and periods against a 5 second bound (a loose bound, not a speed claim). Each file is also capped at 5 MB, and the files of the definition folder together at 20000000 bytes. `finkit compare` with r result rows and e expected values is O(r + e log e) for the sorted output; YTD and Prior Year for a line with p periods cost O(p log p) in the derivation (one sort, a running total that restarts each fiscal year, and a binary search for the balance of a prior month). build-data writes the leaf factors in O(E times the leaves under a line) per line. Nothing here was timed and no speed claim is made.

Not built: the measures were not run on an engine, so no claim is made that they give the reference numbers. The model checks and the Python mirrors listed in docs/mapping.md, "Measures", are what stands behind them.

## Security roles

Problem: the model needs row level security that a reader can check, and a role filter is DAX that nothing here can run.

Constraints: no DAX engine, no own DAX interpreter, one source for the filter text, and the same strict reading as the other model files.

Options: no roles; any DAX in a filter with only a hash to see changes; filters that compare a column with the signed-in user; or a small grammar that plain Python reads and applies (chosen, docs/adr/0013-role-filters-as-checked-text.md).

Chosen design:

- `src/finkit/rolefilter.py` holds the grammar: `parse_filter` turns the text into a joiner and a tuple of (column, text) terms and refuses everything else, and `matches` applies it to one row. It imports nothing from the rest of the package.
- `src/finkit/tmdlread.py` reads `roles/*.tmdl` into Role and Permission values, keeps the filter as text, and checks every named table and column against the model (`check_roles`). The role names must match the file names and the `ref role` lines of model.tmdl.
- `src/finkit/contract.py` adds one line for each role and each filtered table to contract/model.json and one hash for each filter to contract/dax_snapshot.json.
- `src/finkit/roleview.py` has `visible`, which returns the rows of the `build-data` tables that one or more roles are expected to see, and `reach`, which says for each table whether a role filters it, reaches it through a relationship or leaves it open. Both parse the filter text of the model again, so the TMDL text is the one source.

`visible` first applies the filters table by table (for several roles, a row stays when at least one role lets it pass), then removes rows on the many side of a relationship whose row on the one side is gone, and repeats until nothing changes. Rules, the two tables of filters and reach, and the openings are in docs/mapping.md, "Security roles".

Complexity: reading a filter is linear in its length. With R rows over all tables, k relationships and d the longest chain of relationships, `visible` is O(R) for the filters plus O(R + k) for each pass, and it needs at most d + 1 passes when the relationships have no cycle, so O(d (R + k)). With a cycle the passes are bounded by R, because every pass but the last removes a row. `reach` is O(d k). tests/test_roleview.py runs a chain of 200 tables listed in the worst order against a 5 second bound (a loose bound, not a speed claim). Nothing here was timed against a baseline; the naive reference in the property tests is a check of the rows, not of speed.

Not built: no engine has applied the roles, the reference computes no measure under a role, there is no command for it, and the site does not show the roles. docs/limits.md, "Role filters were not run on an engine", lists what is unchecked.

## Power Query queries

Problem: the model needs shared Power Query M (a parameter, a typed load, append, merge, pivot and unpivot) that a reader can check, and nothing here runs M.

Constraints: no M engine, no own M parser for the whole language, the same strict reading as the other model files, and no change to the eleven data tables or the measures.

Options: keep M in the partitions with a hash only; run an engine; write a full parser; or keep the queries as text in the serialized form, check their structure with a small checker and state the table rules in Python (chosen, docs/adr/0014-m-queries-as-checked-text.md).

Chosen design:

- `src/finkit/mquery.py` holds the checker. `tokens` splits the text into words, marks, text and numbers, `check_query` finds the `let` steps and the `in` name and walks every word, and `check_queries` adds the circle check across queries. It imports nothing from the rest of the package.
- `src/finkit/tmdlread.py` reads `expression Name =` blocks into Query values next to the parameters, and `check_expressions` runs the checker on every query and every M partition.
- `src/finkit/contract.py` adds one line for each query (name, function or query, hash of the text) to contract/model.json.
- `src/finkit/mref.py` has `append`, `merge_left`, `unpivot_other` and `pivot` on a small table type.

Complexity: with n the characters of a text and s its steps, `tokens` and `check_query` are O(n + s): each token is read once, an open bracket stack tells record fields from other commas, and the sets of earlier steps are built step by step. The circle check visits each query once, so with q queries and u uses in all it is O(q + u), not counting the look-up in the current path, which is bounded by the cap of 200 queries. `append` is O(r) for r cells, `unpivot_other` is O(r), `pivot` and `merge_left` use a dictionary and are O(r) in the number of rows. tests/test_mquery.py runs long runs of one character as a check that the tokenizer does not stall. No timing against a baseline was made (docs/limits.md, "M queries were not run on an engine").

Not built: no engine ran the queries, the checker looks at names and structure only, and there is no command for it beyond `finkit check`. docs/limits.md, "M queries were not run on an engine", lists what is unchecked.

## Calculation groups

Problem: time logic (year to date, prior year, change on the prior year) should be stated once, and calculation items and format strings are DAX that nothing here can run.

Constraints: no DAX engine, no own DAX interpreter, one source for the item text, and the same strict reading as the other model files.

Options: no group; any DAX with only a hash; an engine in CI; or a small grammar that plain Python reads and applies to a monthly series (chosen, docs/adr/0015-calculation-groups-as-checked-text.md).

Chosen design:

- `src/finkit/calcgroup.py` holds the grammar: `parse_calculation` turns the text into a first term, an optional subtracted term and an optional divisor, and refuses everything else; `check_format_string` accepts a fixed list. It imports nothing from the rest of the package.
- `src/finkit/tmdlread.py` reads the `calculationGroup` block of a table into CalcGroup and CalcItem values and runs both checks with the file path and line number. `check_calc_groups` checks the columns of the group table, the precedence values, the `discourageImplicitMeasures` line and every column that an item names.
- `src/finkit/contract.py` adds one line for the group and one for each item to contract/model.json, and one hash for each item and each format string to contract/dax_snapshot.json.
- `src/finkit/calcview.py` has `apply_item`, which parses the text of the model again and applies it to a series keyed by month.

Rules and the item table are in docs/mapping.md, "Calculation groups".

Complexity: with n the characters of an expression, `parse_calculation` is O(n): it reads from left to right, and each pattern is anchored at the current position and has no repeated groups next to each other. n is capped at 1000. With k items in a table file (at most 50 in a file), c columns and r relationships in the model, and K items over all groups (at most 10 groups, so at most 500), the reader finds repeated item names in O(k * k). `check_calc_groups` builds the table and column lookup once, looks at each relationship once and parses each item again, O(c + r + K * n). With m series entries and p output months, `apply_calc` is O(m + p), because year to date looks at no more than twelve months for each output month. tests/test_calcgroup.py bounds long hostile text at 5 seconds (a loose bound, not a speed claim). Nothing here was timed against a baseline; the naive reference in the property test is a check of the values, not of speed.

Not built: no engine has applied the group, the reference applies no format string, there is no command for it, and the site lists the table but not the items. docs/limits.md, "Calculation groups were not run on an engine", lists what is unchecked.

## Field parameters

Problem: a reader of a report should be able to pick which measure a visual shows, and the rows that do this are DAX that nothing here can run.

Constraints: no DAX engine, no own DAX interpreter, one source for the row text, and the same strict reading as the other model files.

Options: no field parameter; a measure that switches between measures; any calculated table with only a hash; or one fixed table form with a row grammar that plain Python reads (chosen, docs/adr/0016-field-parameters-as-checked-text.md).

Chosen design:

- `src/finkit/fieldparam.py` holds the row grammar: `parse_rows` turns the partition text into FieldRow values and refuses everything else, including a repeated label, order number or measure. It imports nothing from the rest of the package.
- `src/finkit/tmdlread.py` reads the `relatedColumnDetails` and `extendedProperty` blocks of a column and keeps the lines of a calculated partition. `check_field_parameters` checks the three columns, the partition, every `NAMEOF` target against the measures of the model, and that no relationship touches the table. `check_roles` refuses a filter on it.
- `src/finkit/contract.py` adds the table, its columns and its rows to contract/model.json and one hash for each row to contract/dax_snapshot.json.
- `src/finkit/fieldview.py` has `choose`, which parses the text of the model again, resolves a label to a measure and takes its series from `expected_values` of `src/finkit/compare.py`.

Rules and the row table are in docs/mapping.md, "Field parameters".

Complexity: with n the characters of a partition text, `parse_rows` is O(n): one split into lines, then one anchored pattern for each of at most 50 lines of at most 400 characters, with sets for the repeats. With c columns and partitions over all tables, M measures and r relationships in the model, `check_field_parameters` finds the field parameter tables in O(c), builds the sets of measure names in O(M), reads each relationship once and looks up each target in a set, O(c + M + r + n) for at most 10 tables. `choose` adds a pass over the measures, O(M), and `expected_values` over the e rows of the reference output, which sorts them, O(e log e). It computes every measure and returns one. tests/test_fieldparam.py bounds long hostile rows at 5 seconds (a loose bound, not a speed claim). Nothing here was timed against a baseline.

Not built: no engine has loaded the table, there is no command for the reference, and the site lists the table but not the rows. docs/limits.md, "Field parameters were not run on an engine", lists what is unchecked.

## Report pages

Problem: a report names columns and measures as text, so a rename in the model can break a visual with no check failing.

Constraints: no Power BI here, no new dependency, and nothing that is not stated by the pages named in docs/adr/0017-report-pages-as-checked-text.md or by the published schemas may be called correct.

Options: no report; copied schemas with a schema library (a wider set of forms, and no check of names against the model); a strict reader for the forms this report uses, with a name check against the model (chosen).

Chosen design: `pbirread.py` turns the folder into frozen dataclasses and checks names against the model, `pbircontract.py` turns them into sorted contract lines and runs the check, `reportview.py` joins each measure field with the series that src/finkit/fieldview.py returns. Rules are in docs/mapping.md, "Report".

Complexity: reading is linear in the bytes read (at most 500000). With v visuals on a page, the overlap check compares each pair, O(v^2) with v at most 20. With F fields in the report and c columns or measures in the largest table, the name check builds one table lookup and scans one table for each field, O(F c). The contract sorts its L lines, O(L log L). The view derives the expected values once, O(e log e) for e reference rows, copies one series for each measure field and sorts it for printing. Nothing was timed against a baseline.

## Static site and local check

Problem: show the reference numbers with the chain behind each one (measure, DAX text, Python function, identity checks), and let a visitor run the Python reference on their own ledger without sending it anywhere.

Constraints: no server, no build tool, no external data calls, readable without a script, usable on a phone and with a keyboard.

Options:

- A single page app that computes in the browser. It needs a script for every page, so the numbers are not readable without it.
- Pages generated in Python from stored reference output (chosen). The numbers are plain table cells, and a test can read them back and compare them with the stored file.
- A server that runs the reference. It would see the user's files, so it is rejected.

Chosen design: `src/finkit/site.py` builds the pages as strings from the files in `tests/golden` (the stored output that tests/test_golden.py compares with both references), the TMDL files read by `tmdlread.py` and `benchmarks/results/mutations.json`. `siteentries.py` is the one table that says which measure, Python function and identity checks stand behind each kind of number; a missing measure or check name is an error at build time. The relationship drawing is SVG text with fixed box positions in `sitesvg.py`, and the same relationships are listed in a table. The local check page is the only page with a script. `localcheck.py` is the Python entry point; the build copies it and the modules it needs into `finkit_bundle.json`, and a test runs that copy alone in a fresh interpreter. Pyodide is pinned to one version with an integrity hash and starts only when the visitor presses a button; a content security policy in a meta tag on every page lists the allowed hosts (the local page allows the whole cdn.jsdelivr.net host for scripts and connections, and a meta tag cannot set frame-ancestors). The integrity hash covers pyodide.js only; the other runtime files load from the same CDN version path without integrity checks. Results are built with DOM text nodes, never with HTML strings from the user's files.

Complexity: building is linear in the number of stored rows. The local check is the same as the Python reference (see "Complexity" below), plus linear copying of the files into the runtime.

Limits: the stored output is for three synthbiz seeds. The page shows no DAX results. The Pyodide run happens on the main thread of the tab. Each file is capped at 20 MB, with no cap on the total size or the row count beyond that.

No browser test is in this repo (docs/limits.md, "No browser test runs in this repo").

## Complexity
n journal lines, a accounts, p periods, L layout lines, E bridge edges, m invoices and settlements, q parties.

- Layout check and sort: O(L + E) for the checks and the Kahn pass, plus O(L log L) for the heap that picks the smallest line_id among the ready lines and O(a log a) to sort the map rows, so that errors are the same for any row order. Total O(L log L + a log a + E). A cycle is found by walking one stuck line to its stuck children, O(L + E).
- Natural amounts (built): O(n) with hash maps, memory O(L p) in total.
- Evaluation: O((L + E) p) for actual, the same for budget.
- Cash flow: O(n + a).
- Aging: O(m), plus O(q log q) when the files are written sorted.
- Identities: O(n + m + a + p), plus O(p) for the layout totals.

The reference run time is in the table in docs/benchmark.md. It was measured on one machine and is not a claim for other machines. The other algorithms are in docs/spec.md, "Complexity". The built file check reads each file once, so its cost grows with the number of files and bytes. With n rows over all source tables, the loader reads each file once and checks keys with hash maps, so its work grows linearly with n. `build-data` sorts each output table by key and computes the open amounts in one pass over the settlements and one over the invoices. Neither has been timed or compared with a baseline; no speed claim is made.
