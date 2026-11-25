# finkit-pbip

A finance semantic model written as TMDL text, with a Python and a DuckDB reference that compute the numbers the model is expected to give.

A parse check says the text is valid. It does not say the balance sheet balances.

The pipeline caught 45 of 45 planted defects and the baseline caught 10 of 45. Check: `python scripts/reproduce_readme.py out --check`.

## Status

Version 0.1.0. Shipped: the file checks (`finkit check`), the CSV loader, the column map, the statement map, `finkit build-data`, the layout and bridge files, the Python reference (statements, cash flow, aging, budget against actual and accounting identities), the independent DuckDB SQL reference, the agreement and golden tests, `finkit reference`, the eleven TMDL tables with their Power Query partitions, three parameters, five shared M queries with a checker and a Python reference of their table steps, and the relationships, 24 DAX measures with 20 query files, the model contract with a snapshot of every DAX expression, `finkit compare`, three row level security roles as TMDL text with a Python reference of the rows each role is expected to see, the mutation benchmark with a timing table (docs/benchmark.md), `finkit site` with a browser page that runs the Python reference on your own CSV files, the mapping guide with a worked example (docs/mapping.md) and the limits page (docs/limits.md). The DAX, the M queries and the role filters have not been run on an engine. The hygiene layer is manual and is not run in CI (docs/best-practice-rules.md). Items in docs/spec.md that are marked planned are not built. Limits, each with a check you can run: docs/limits.md. Release notes: CHANGELOG.md.

## What is built

- Typed inputs and a CSV loader (standard library only): a source folder of CSV files is read into frozen dataclasses with integer cents. Every row error names the file, line and column. See docs/mapping.md.
- A column map: `--column-map map.json` renames source headers to the model columns.
- `mapping/statement_map.csv`: the account to statement map for the synthbiz 0.3.0 chart of accounts.
- `finkit build-data SOURCE --map mapping/statement_map.csv --out OUTDIR`: writes DimAccount.csv, FactGL.csv, FactBudget.csv, DimCustomer.csv, DimVendor.csv, FactAROpen.csv and FactAPOpen.csv. With `--layout mapping/layout.csv --bridge mapping/bridge.csv` it also writes DimDate.csv, DimStatementLine.csv, BridgeStatementLine.csv and BridgeLeaf.csv, the eleven files the model reads. The folder also gets a NOTICE.txt with the license line and the disclaimer, and the command prints the disclaimer once.
- `mapping/layout.csv` and `mapping/bridge.csv`: the statement layout (lines and signed subtotals, a graph with no cycles) for the same chart.
- `finkit reference SOURCE --map mapping/statement_map.csv --layout mapping/layout.csv --bridge mapping/bridge.csv --out OUTDIR`: computes P&L and balance sheet lines per period, an indirect cash flow, AR and AP aging, budget against actual and up to eight accounting identities in plain Python integers (or in DuckDB SQL with `--engine sql`, see below). It writes statements.csv, cash_flow.csv, aging_ar.csv, aging_ap.csv, budget_vs_actual.csv, identities.csv and as_of.csv, prints one PASS, FAIL or SKIP line per identity (SKIP means there was nothing to check) and exits with a failing status if one fails. Sign rules and every output column are in docs/mapping.md. NOTICE.txt is written next to the seven files, for both engines.
- `finkit reference ... --engine sql`: the same seven files, computed by `src/finkit/sqlref.py` and `src/finkit/sqlcheck.py` in an in-memory DuckDB database with integer cents. These two modules do not call the Python statement, cash flow, aging, budget or identity code; they share only the typed inputs, the map rows and the layout. tests/test_core_imports.py checks that with `ast`. tests/test_sqlref_agreement.py checks that both engines give the same text for every output on generated ledgers, on edge cases and on failing identities. tests/test_golden.py checks both engines against tests/golden/seed-42.json, seed-101.json and seed-102.json (synthbiz seeds, 12 months). The golden files are a record of the current output; the raw-ledger sums in tests/test_synthbiz_reference.py and in tests/test_golden.py are the hand-derived side. Regenerate them with `python scripts/make_golden.py` with the synthbiz commit pinned in pyproject.toml, and read the diff before committing.
- `finkit check <model folder>`: file rules for a model folder (UTF-8 without BOM, no PBIX or PBIT files, required files present, no symbolic links, .tmdl files up to 5 MB, and a clear line for every file or folder it cannot read).
- The model in `model/FinKit.SemanticModel` (TMDL): eleven tables (FactGL, DimAccount, DimDate, DimStatementLine, BridgeStatementLine, BridgeLeaf, FactBudget, FactAROpen, FactAPOpen, DimCustomer, DimVendor), each with a Power Query partition that reads one CSV from the `DataFolder` parameter, a `FiscalStartMonth` parameter for the fiscal columns of DimDate, and eleven single direction, one to many relationships. Column types and relationships are checked against the CSV files by tests/test_model_tmdl.py. See docs/mapping.md, "Model tables".
- 24 DAX measures (20 public, 4 hidden helpers), integer cents, in the tables FactGL, FactBudget, DimStatementLine, FactAROpen and FactAPOpen. Statement Amount walks the BridgeLeaf table, so a subtotal comes from the layout data at any depth. Rules, one line each: docs/mapping.md, "Measures". The measures were written as text and have not been run on a DAX engine; what is checked without one is listed there.
- `queries/*.dax`: one EVALUATE query for each public measure, written by `python scripts/make_queries.py`. Each returns the columns measure, key, period and value.
- `finkit compare EXPECTED RESULTS [--allow-partial]`: compares a reference output (a JSON file such as tests/golden/seed-42.json, or the folder of `finkit reference`) with the joined CSV of the query results, to the cent. It prints one line per difference and exits with a failing status on any difference, on a measure without rows (unless `--allow-partial`), on a reference whose identities failed, on an as-of date other than the last posting date, or on bad input. The model's `--fiscal-start-month` is not read from the model, so pass the value of the FiscalStartMonth parameter. The CSV shape is in docs/mapping.md, "Query files and compare". A value cell has at most 18 digits (and an optional minus sign); larger numbers are an error. No engine result is committed.
- `contract/model.json` and `contract/dax_snapshot.json`: every table, column, relationship, measure name and format string, and a hash of every DAX expression. `finkit check model/FinKit.SemanticModel --contract contract` fails when the model differs, and a changed expression fails until the snapshot changes in the same change. The contract also pins column properties (type, format, summarizeBy, sourceColumn, hidden, key), relationship properties, the partition (a hash of its Power Query text), the shared M functions and queries (a hash of each text), the parameter names and their meta text (not their values), and the model, database and table settings. Descriptions and display folders are outside the contract. Any line the reader does not know is an error, not skipped (see docs/mapping.md, "Accepted TMDL form": no lineageTag or annotation lines, no `isHidden: true`, no `//` comments, no blank line inside an expression, no BOM; the Docker round trip is the authority on the form). The check shows that an expression changed, not that it is right.
- Three row level security roles in `model/FinKit.SemanticModel/definition/roles`: Payables, Receivables and ProfitAndLoss, each with read permission and table filters. A filter is `FALSE()` or terms of the form `[column] = "text"` joined only by `&&` or only by `||`. The strict reader refuses any other form and any table or column the model does not have, and the contract pins every role and filter, so a changed filter fails `finkit check` until the snapshot changes in the same change. `src/finkit/roleview.py` applies the same filter text to the `build-data` tables, follows the relationships and returns the rows each role is expected to see; for two roles it joins the filters table by table, which can show more rows than the union of the two roles on an engine. The filters have not been run on an engine. The TMDL round trip, run locally and not in CI, passed with the role files present. Filters, rules and the tables each role leaves open: docs/mapping.md, "Security roles". What is not checked: docs/limits.md, "Role filters were not run on an engine". Reasons: docs/adr/0013-role-filters-as-checked-text.md.
- Power Query M as text in `model/FinKit.SemanticModel/definition/expressions.tmdl`: the typed Date parameter ReportDate, the function LoadCsv (a typed CSV load), and four queries: OpenItemsAppended (append of the open receivable and payable items), ReceivablesWithCustomer (left merge of the customer name), BudgetWide (pivot of the budget by period) and BudgetLong (unpivot back). `src/finkit/mquery.py` checks every query and every partition: step names, a name used before its step, the `in` line, a list of allowed functions, parameters that exist and circles between queries. `src/finkit/mref.py` is a Python reference of append, left merge, unpivot and pivot on small tables. tests/test_mref.py has hand-derived cases and property tests (unpivot after pivot returns the same rows when no cell is null (an unpivot drops null cells), an append adds the row counts, a left merge keeps the left row count when the right keys are unique). tests/test_mref_data.py runs the reference on a generated synthbiz ledger and compares it with the raw files. No M engine ran any of it: the checks show names, structure and the stated table rules (not the M grammar: `let a = 1 + + in a` passes), not that Power BI loads the queries. contract/model.json pins each query by a hash of its text. Forms and rules: docs/mapping.md, "Power Query queries". What is not checked: docs/limits.md, "M queries were not run on an engine". Reasons: docs/adr/0014-m-queries-as-checked-text.md.
- `scripts/tmdl_check.sh`: a small .NET program reads the model with the Microsoft TMDL serializer, writes it back and compares the two folders, so a syntax error or formatting drift fails. The script also runs a broken line and a drifted file and fails if either passes.
- `finkit site [--out DIR] [--seed N]`: builds a static site (default folder `site`) from the stored reference output in tests/golden (seeds 42, 101 and 102) and the model files. Pages: profit and loss, balance sheet, cash flow, aging, budget against actual, measures, model and a local check. Each number links to its measure, the DAX text, the Python function and the identity checks. The model page has the tables, the relationships as SVG, and the mutation benchmark table read from benchmarks/results/mutations.json. Every page carries a "synthetic data" banner. See "Site" below.

## How to check each claim

| Claim | Check |
| --- | --- |
| The Python code is typed, linted and tested | `ruff check . && ruff format --check . && mypy --strict src && pytest` |
| The model files match the contract and the DAX snapshot | `finkit check model/FinKit.SemanticModel --contract contract` |
| The model files round trip through the Microsoft serializer | `bash scripts/tmdl_check_docker.sh` prints `tmdl: PASS` (needs Docker) |
| The M queries pass the checker, and the append, merge, pivot and unpivot reference agrees with generated data (no M engine ran) | `pytest --no-cov tests/test_mquery.py tests/test_tmdlread_queries.py tests/test_contract_queries.py tests/test_mref.py tests/test_mref_data.py tests/test_docs_queries.py` |
| The Python and DuckDB references agree | the `diff -r` step under "Quick start" prints nothing |
| The statements follow the ledger | tests/test_synthbiz_reference.py and tests/test_golden.py |
| The role filters stay inside the grammar, are pinned by the contract and keep the expected rows in the Python reference | `pytest --no-cov tests/test_rolefilter.py tests/test_tmdlread_roles.py tests/test_contract_roles.py tests/test_roleview.py` |
| The mapping guide example works | `pytest --no-cov tests/test_mapping_example.py` |
| The benchmark numbers are the stored ones | `python scripts/reproduce_readme.py out --check` |
| The site shows the stored reference output | `pytest --no-cov tests/test_site.py` |
| The counts and numbers in this README are the real ones | `pytest --no-cov tests/test_docs.py` |

## Quick start

    python3 -m venv .venv && . .venv/bin/activate
    pip install -e ".[dev]"
    ruff check . && ruff format --check . && mypy --strict src && pytest
    finkit check model/FinKit.SemanticModel --contract contract
    synthbiz generate --seed 42 --months 12 --budget-and-cash-flow --out sample
    finkit build-data sample --map mapping/statement_map.csv --layout mapping/layout.csv --bridge mapping/bridge.csv --out model-data
    finkit reference sample --map mapping/statement_map.csv --layout mapping/layout.csv --bridge mapping/bridge.csv --out reference-out
    finkit reference sample --map mapping/statement_map.csv --layout mapping/layout.csv --bridge mapping/bridge.csv --out reference-sql --engine sql
    diff -r reference-out reference-sql

The dev install pulls synthbiz, pinned to a commit (see pyproject.toml and THIRD_PARTY_NOTICES.md), because tests/test_synthbiz.py builds from a real synthbiz sample. The test fails if synthbiz is missing. tests/test_synthbiz_reference.py runs `finkit reference` on synthbiz seeds 42, 101 and 102 and checks the identities and several totals against sums read from the raw CSV files. tests/test_synthbiz.py is the check that `build-data` works on real generator output: it generates a sample, builds it with the shipped map and compares the open amounts with the control account balances. The `synthbiz` command above is installed by the same step.

The TMDL round trip needs the .NET 8 SDK. With Docker running, this runs it on Linux (the image is mcr.microsoft.com/dotnet/sdk:8.0):

    bash scripts/tmdl_check_docker.sh

The image is pinned by digest. The NuGet restore uses the lock file (`--locked-mode`). It prints `tmdl: PASS`. On a machine with .NET 8, run `bash scripts/tmdl_check.sh`. docs/spike.md has the result of the first run, including what was and was not tested.

## Site

    finkit site --out site
    python3 -m http.server 8000 --directory site

Open http://localhost:8000/. The site is plain HTML, one CSS file and one script, with no build tool. The pages are the same for the same inputs (tests/test_site.py builds twice and compares the bytes).

The numbers on the pages are the stored output of the Python reference, not DAX results. tests/test_site.py reads every number cell from the built pages and compares it with the golden file of its seed (tests/golden/seed-42.json, seed-101.json and seed-102.json, one build per seed), checks that every link and anchor resolves, that no file has a dash character or a non-ASCII character, that only text files are written, that a failed write leaves the old site and no temp folder, and that no page except the local check loads a script.

The local check page runs `src/finkit/localcheck.py` in Pyodide, a Python runtime for the browser. It reads your chart of accounts and journal lines (and the optional invoice, receipt, payment and budget files), lets you pick your own column for each model column, checks the account map and prints the accounting identities, the statement lines and the net change in cash. Your files stay in the tab: the script has one same-origin request for the Python bundle and none that carry file contents (tests/test_site.py scans the script). The Python runtime itself, Pyodide 0.29.5, is downloaded from cdn.jsdelivr.net after you press the button, with a pinned address and an integrity hash. The rest of the site works without it. The page runs the pure Python reference only: no DuckDB, no DAX.

The workflow in .github/workflows/ci.yml builds the site and runs the tests. The pages were looked at once by hand in a browser. The Pyodide download button was not pressed in that check, so no run of the local check page with the real Pyodide is recorded. No browser test is in CI or in this repo (docs/limits.md, "No browser test runs in this repo").

## Benchmark

The pipeline caught 45 of 45 planted defects and the baseline caught 10 of 45. The baseline is the file check plus the strict parse. The 45 defects are planted by the author of the checks, so this is not a catch rate for real models, and no DAX was run on an engine. A changed DAX expression is caught as "changed, not verified", which is not proof that it is wrong. Method, tables, a timing table of the Python, DuckDB and pandas references on one machine, and limits: docs/benchmark.md. Check: `python scripts/reproduce_readme.py out --check`.

## Mapping your own export

Put your CSV files in one folder, write a statement map with one row per account, and add a column map if your headers differ:

    {"journal_lines": {"debit_cents": "Debit", "credit_cents": "Credit"}}

    finkit build-data my-export --map my_map.csv --column-map cm.json --layout layout.csv --bridge bridge.csv --out model-data

For the reference, add a layout.csv and a bridge.csv for your own lines (start from mapping/layout.csv and mapping/bridge.csv) and run `finkit reference` with the same source folder. docs/mapping.md lists every table and column and every check, and its section "Mapping a real export" walks through a worked example on synthetic data that tests/test_mapping_example.py runs.

## Checks run locally

Run the commands in the table above on version 0.1.0 to repeat each check. All of them ran locally on the author's machine. The test job in .github/workflows/ci.yml runs ruff, ruff format, mypy --strict, pytest, `finkit site` and `finkit check` with the contract. `scripts/reproduce_readme.py --check` and the Docker TMDL round trip are not in CI. The tmdl job in the same file runs the round trip when it is enabled (see ci.yml). The test job has run on pull requests of this repository. The tmdl job is enabled only when the repository is public, so the round trip is a local run until then.

These checks were run locally: ruff, ruff format, mypy --strict, pytest with the coverage gate (branch coverage) and `finkit check model/FinKit.SemanticModel --contract contract`. The TMDL round trip was run locally in Docker with `bash scripts/tmdl_check_docker.sh` and printed `tmdl: PASS` on the model with the measures; it was not run in CI, and it printed the same result with the three role files present. The same command was run by hand on the model with the five shared M queries and passed; no log of that run is stored, so rerun it to check. tests/test_dax_measures.py checks the measure text, not results from an engine; tests/test_docs.py is the check for the counts in this README (24 measures, 20 public, 20 query files, eleven tables), and tests/test_mutants.py runs the mutation suite, asserts its catch counts and checks that docs/benchmark.md and this README hold the stored numbers (the mutation run and the reproduce script were run locally; the timing run was done by hand and no test reruns it). pytest runs the contract check, the query file check, the `finkit compare` tests and the Python mirrors of the DAX rules (tests/test_contract.py, tests/test_dax_measures.py, tests/test_leaf_factors.py, tests/test_compare.py). pytest covers the `finkit build-data` and `finkit reference` runs on synthbiz samples through tests/test_synthbiz.py and tests/test_synthbiz_reference.py, and the SQL engine through tests/test_sqlref_agreement.py, tests/test_cli_engine.py and tests/test_golden.py. The test job in the workflow runs pytest, so it runs these tests too. The TMDL round trip is separate, see the Docker command above.

## Limits

The checked list is docs/limits.md. The list below adds detail.

- No model hygiene analyzer is run in CI. docs/best-practice-rules.md has the manual steps and the reason. No result from one is claimed.
- The model has eleven tables and 24 measures. No Power Query or DAX has been run on a real engine, and that includes the shared M queries and their reference: the round trip (run locally with scripts/tmdl_check_docker.sh, and by the tmdl job when it is enabled) shows that the serializer reads the files, not that Power BI loads the CSV files. The M partitions use a Windows style path (`DataFolder & "\X.csv"`), so they have not been tried with a path from another system. The fiscal columns of DimDate and the period_start column of FactBudget are Power Query code that no test runs.
- The security roles are text. No engine has applied them, so what a signed-in user sees in Power BI was not checked, and neither was how an engine compares text, follows relationships or joins two roles. Every role sees the calendar and the whole statement layout. The list is in docs/limits.md, "Role filters were not run on an engine".
- The TMDL check ran on Linux aarch64 in Docker. It has not been run on Linux x64.
- Power BI Desktop was not used.
- The reference computes the numbers in Python and in DuckDB SQL. No DAX has been run, so neither reference has been compared with a DAX engine; `finkit compare` is the tool for that and nobody has used it on engine output yet. Prior Year looks at the last month in the filter only, and the aging measures take the last posting date as the as-of date (docs/mapping.md, "Measures"). The SQL engine reads whole inputs into an in-memory database; its run time against the Python engine is in docs/benchmark.md for one machine, and no speed claim is made for other machines. The SQL engine does not check the map or the layout itself. `finkit reference --engine sql` runs the same map and layout checks as the Python engine first. The identity net income equals the change in retained earnings after close is not built. The reference assumes the journal has no closing entries, so current earnings are cumulative net income.
- The local check page freezes the tab while Python runs, so a very large ledger is slow, and it refuses a file over 20 MB. It uses the shipped account map, layout and bridge unless you give your own, and the shipped ones fit the synthbiz chart of accounts only. It was tried in Chromium only.
- `finkit site` writes into a temp folder next to the target and then moves the files in, so a failure while writing leaves the target as it was. The final moves are not atomic: a crash between two moves can leave a mix of old and new files, and the marker is moved first so a rerun replaces them (docs/limits.md). It replaces a folder only when the folder is empty or holds only site files and a `.finkit-site` marker file that it wrote itself; any other folder is refused. A symbolic link as the output folder is refused, but a link further up the path is followed.
- An empty debit or credit cell counts as zero, and a line with both a debit and a credit is accepted with its amount as debit minus credit; only the accounting identities show an entry that does not balance. A `period` column in journal_lines is ignored, so a period that disagrees with posting_date is not checked. The local check page loads the same way. These rules are tested in tests/test_localcheck.py.
- Balance sheet lines are cumulative from the first period in the journal, with no opening balances and no closing entries. A month with no postings is not listed.
- The shipped statement map, layout and bridge fit the synthbiz 0.3.0 chart of accounts only. Another chart needs its own map.
- The loader reads whole files into memory and caps the rows and bytes it accepts (see the constants at the top of src/finkit/io.py). Files are opened without following links, only regular files are read, and bytes are counted while reading.

Decision support only. Not legal, tax, accounting or assurance advice. No guarantee of compliance or that the statements are correct for your business. Statements are an analysis of your ledger, not audited, reviewed or compiled financial statements. Synthetic data only.

## License

All rights reserved. You may view the code and run it to evaluate it. Commercial use needs a paid license from Mehmet Tuzunkan: https://www.linkedin.com/in/mstuzunkan

Third-party parts keep their own licenses, see THIRD_PARTY_NOTICES.md. Where the data comes from: DATA.md. Outside code contributions are not accepted. Bug reports by issue are fine.
