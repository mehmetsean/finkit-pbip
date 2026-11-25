# finkit-pbip spec

Status: version 0.1.0. Built today: the mapping guide with a worked example (docs/mapping.md), the limits page (docs/limits.md), the file checks (`finkit check`), the eleven TMDL tables with Power Query partitions, three parameters, five shared M queries and relationships, 24 DAX measures (20 public and 4 hidden helpers) and the 20 query files in queries/, the contract file and DAX snapshot in contract/ (`finkit check --contract`), `finkit compare`, the TMDL round trip check (`scripts/tmdl_check_docker.sh`), the data path (typed inputs, the CSV loader, the column map, the statement map and `finkit build-data`) and the Python reference (the layout graph with layout.csv and bridge.csv, statement amounts, indirect cash flow, aging, budget against actual, accounting identities and `finkit reference`), see docs/mapping.md. The DuckDB reference and its agreement and golden tests are built. The mutation benchmark, the timing table and `scripts/reproduce_readme.py` are built (docs/benchmark.md); `finkit site` is built, and the local check page is built and checked by hand (docs/design.md, "Static site and local check"); `finkit mutate` is not built (docs/adr/0011-mutation-benchmark.md). Three security roles are built as TMDL text with a reader, contract lines and a Python reference of the rows each role is expected to see (docs/adr/0013-role-filters-as-checked-text.md); they have not been run on an engine. The five shared Power Query M queries (a typed load, append, merge, pivot and unpivot) are built as text with a checker and a Python reference of their table steps (docs/adr/0014-m-queries-as-checked-text.md); no M engine ran them, and the checker does not read the M grammar. No DAX has been run on an engine: the measures are checked as text, against the contract and against Python mirrors of their rules. Planned and not built: the command `finkit mutate`, the identity that net income equals the change in retained earnings after close, the decision records for spec decisions 6 and 7, a workflow linter and the optional engine check (decision 7). Everything else in this spec is built unless it says planned.

## Problem
Finance models in Power BI are rebuilt for each project: a star schema, an account to statement map, statement lines with subtotals, a cash flow, aging and budget against actual. Power BI projects can be stored as text (PBIP with TMDL), so a model can be parsed in CI. A parse check says the text is valid. It does not say that the balance sheet balances or that the cash flow ties to the change in cash.
finkit-pbip ships a finance semantic model written as TMDL text, plus a Python reference that recomputes the statements, cash flow, aging and budget numbers from the same CSV inputs and checks accounting identities. It uses the Microsoft TMDL serializer for parsing and adds the finance contract (both built).

## Scope (v0.1)
Model (text only, under model/FinKit.SemanticModel/definition/):
- Tables: FactGL (journal lines, integer cents), DimAccount (accounts joined to statement_map.csv), DimDate (generated CSV, fiscal year start as a parameter), DimStatementLine, BridgeStatementLine and BridgeLeaf (layout lines, which lines roll into which subtotal with sign, and the signed leaf lines under every line), FactBudget, FactAROpen and FactAPOpen (invoices less receipts or payments as of a date), DimCustomer, DimVendor.
- The CSV files for FactGL, DimAccount, FactBudget, FactAROpen, FactAPOpen, DimCustomer and DimVendor are written by `finkit build-data` (built), and so are DimDate, DimStatementLine, BridgeStatementLine and BridgeLeaf when `--layout` and `--bridge` are given (built). The TMDL tables that read them are built.
- Power Query reads the CSVs from one folder path parameter (built). Shared M queries for append, merge, pivot and unpivot are built as text, with a checker and a Python reference of their table steps, and not run on an engine (docs/mapping.md, "Power Query queries"). Relationships are single direction, one to many (built). The contract file lists them (built).
- 20 public DAX measures (built, not run on an engine): Actual, Budget, Variance, Variance percent, YTD, prior year, Statement Amount (one measure that walks the layout bridge, so statement subtotals come from data, not from one measure per line), Balance Check, Cash Tie Check, AR and AP aging buckets (current, 1 to 30, 31 to 60, 61 to 90, over 90 days past due), and four hidden helper measures. Display scaling is not applied: every amount measure returns integer cents.
- Three row level security roles, Payables, Receivables and ProfitAndLoss (built as text, not run on an engine): read permission with table filters inside a small grammar. src/finkit/roleview.py applies the same filter text to the `build-data` tables. See docs/mapping.md, "Security roles".
- Cash flow, indirect method, from a cf_class column in statement_map.csv (operating working capital, non-cash, investing, financing, cash).
- queries/*.dax: one EVALUATE query for each public measure (built), so anyone with a DAX engine can run them and compare with `finkit compare` (built).

Python (3.11 or newer, standard library plus duckdb). Built commands: `finkit build-data`, `finkit reference` (with `--engine python` or `--engine sql`) and `finkit check` (files, and the contract with `--contract`) and `finkit compare`. `finkit mutate` is planned and not built.

Check layers:
1. Files (built): UTF-8 without BOM, no PBIX or PBIT binaries, expected folder layout.
2. Parse (built): a small .NET console calls the Microsoft TOM TmdlSerializer (DeserializeDatabaseFromFolder), serializes back and diffs, so formatting drift fails. The package comes from NuGet at check time and is not committed.
3. Hygiene (manual, not run in CI): the steps are in docs/best-practice-rules.md and the reason is in docs/adr/0010-best-practice-rules-manual.md.
4. Contract (built): Python reads the shipped TMDL text with a small reader that handles only the form the serializer writes back (layer 2 keeps the files in that form) and asserts every contracted table, column, relationship, measure name and format string. It also snapshots a hash of each DAX expression and of each role filter. A changed expression or filter fails until the snapshot changes in the same change. The check runs in pytest and as its own step in .github/workflows/ci.yml.
5. Numbers (the two references, the agreement tests, the golden files and all identities below except the last are built): two independent reference implementations (pure Python integer cents, DuckDB SQL) agree to the cent with each other and with the golden files tests/golden/seed-42.json, seed-101.json and seed-102.json for synthbiz seeds 42, 101 and 102. Both must pass these identities: assets equal liabilities plus equity plus current earnings; cash flow total equals the change in cash accounts; aging buckets sum to the open subledger balance; subledger open balance equals the control account balance; net income equals the change in retained earnings after close (not built: the reference assumes the journal has no closing entries, so current earnings are cumulative net income).

## Design options and choice
- (a) Parse and hygiene checks only. They catch syntax and hygiene problems, not wrong numbers.
- (b) Write an own TMDL parser or linter: rejected, because the Microsoft serializer already parses TMDL.
- (c) Write a DAX interpreter for a subset: rejected, because its results would prove the interpreter, not the engine.
- (d) Run DAX in CI against a Fabric or Power BI workspace through XMLA: end to end, but it needs a tenant and secrets. Planned as an optional workflow, off by default, with no secrets in the repo. Not built.
- (e) Chosen: a data-driven layout (statement_map.csv and the bridge) read by both DAX and the Python reference, so most finance logic lives in tested data. The DAX surface is 24 measures (20 public, 4 hidden helpers). The serializer checks syntax; the contract and identities check finance meaning (built); shipped DAX query files plus `finkit compare` are built to check the engine result on any machine that has one, and no engine result exists yet.
- The Python core is pure functions over typed frozen dataclasses, with no file IO inside (built, see docs/design.md). The layout is a directed acyclic graph where cycles and orphan lines are errors (built).

## Complexity
Built parts are marked (built) and have their cost in docs/design.md. Planned parts are marked (planned).
n GL lines, a accounts, p periods, L layout lines, E bridge edges, m open items. Account and period aggregation (built) O(n) with hash maps, memory O(L p) in total. Layout rollup (built): topological sort O(L log L + E), where a heap breaks ties by line_id, then evaluation O((L + E) p). Aging (built) O(m) when receipts carry invoice_id, plus a sort of the parties for output. Identity checks (built) O(n + m + a + p), see docs/design.md. Contract check (built) O(size of the model text). Mutation benchmark (built) O(k times one check run) for k mutants.

## Benchmark (built)
benchmarks/mutations.py applies 45 planted defects, each a small text patch to a copy of the model or the map, in 9 classes of 5: syntax error, BOM, relationship direction or cardinality, missing relationship, account mapped to the wrong line, sign flip in the bridge, aging bucket boundary off by one day, renamed or deleted measure, changed DAX expression. The metric is the share caught per class by layers 1 and 2 (files, parse) against all layers that run locally, with the layer that caught each. A changed DAX expression is reported as "changed, not verified" on Linux. A second table gives reference run time at 10,000, 100,000 and 1,000,000 GL lines, pure Python against DuckDB against a pandas groupby, on one labeled machine. scripts/reproduce_readme.py reruns the mutation suite, reads the stored timing and compares both with the docs. Method, tables and limits: docs/benchmark.md. The choice of 45 and the layers: docs/adr/0011-mutation-benchmark.md.

## Synthetic data (built)
All data comes from synthbiz output, labeled "synthetic data". synthbiz 0.3.0 has a budget_lines table and fixed asset, loan and equity entries behind the `--budget-and-cash-flow` option. Check: `gh release view v0.3.0 -R mehmetsean/synthbiz`. finkit-pbip does not import synthbiz at runtime; synthbiz is a dev dependency. Check: `grep -rnE "import synthbiz|from synthbiz" src` prints nothing.

## Non-goals
No report pages or visuals in v0.1, semantic model only. No own linter, TMDL parser or DAX engine. No ERP connectors, CSV only. No consolidation, intercompany eliminations, multi-currency or tax. No write-back. No deployment pipeline. No claim that the model opens in Power BI Desktop until a check on Windows is done and its output is committed.

## Test plan (built, except the workflow linter)
- Property tests (hypothesis) on generated ledgers: balanced entries give Balance Check 0 for every period; cash flow total equals the change in cash; aging buckets sum to the open balance and are disjoint; Python and DuckDB agree to the cent; shuffling rows or relabeling ids leaves every statement unchanged; an account with zero activity changes nothing; doubling all cents doubles every amount measure and leaves percent measures unchanged; the layout evaluator rejects every cycle.
- Unit and regression: each statement line on a hand-built ledger; aging at exactly 30, 31, 60, 61, 90 and 91 days; credit notes and partial receipts; an unmapped account fails with its id; a fiscal year start other than January; golden files (tests/golden/seed-N.json) for three seeds.
- Built in the Python reference: tests/test_layout.py (every error branch and a planted cycle property), tests/test_statements.py, tests/test_cashflow.py, tests/test_aging.py (boundaries at 30, 31, 60, 61, 90 and 91 days, credit notes, partial receipts), tests/test_budget.py, tests/test_identities.py, tests/test_reference_properties.py (balanced entries, shuffled rows, a zero activity account, doubled cents), tests/test_cli_reference.py and tests/test_synthbiz_reference.py (seeds 42, 101 and 102). Hand-derived values are written as sums in the tests.
- Built for the DuckDB reference: tests/test_sqlref_agreement.py (property test of exact text agreement on generated ledgers, planted failures, bucket edges at -1 to 91 days, a budget-only period, rounding of the variance), tests/test_cli_engine.py, tests/test_golden.py (golden files for seeds 42, 101 and 102) and the import boundary in tests/test_core_imports.py.
- Built so far: the loader, the column map, the statement map and `finkit build-data` have a test for every error branch, property tests (tests/test_properties.py) and a test on a real synthbiz sample (tests/test_synthbiz.py).
- Built for the DAX side (no engine): tests/test_dax_measures.py (every name an expression uses exists, no division or rounding of money, the aging conditions against aging.py for 200 values of days past due, the Variance Percent formula against the reference on random integers, the query files), tests/test_leaf_factors.py (the leaf factors against `evaluate` on random layouts), tests/test_dax_mirror.py (the measure rules written again in Python over the model CSV files, against the golden files), tests/test_tmdlread.py, tests/test_contract.py (the contract, the snapshot and a changed expression) and tests/test_compare.py (good, bad and malformed files, a property test of the round trip).
- Built for the security roles (no engine): tests/test_rolefilter.py (the filter grammar), tests/test_tmdlread_roles.py (the role reader and its errors), tests/test_contract_roles.py (a changed, added or deleted role or filter) and tests/test_roleview.py (the rows each role is expected to see: hand cases, a synthbiz ledger against the raw CSV files and property tests against a naive reference).
- Built for the site: tests/test_site.py (every number cell equals the golden file of each of the three seeds, every link and anchor resolves, no dash or non-ASCII character, byte equal output for two builds, no script outside the local check page, the script scanned for network calls, the Python bundle run alone in a fresh interpreter without duckdb), tests/test_sitedata.py (every loader error) and tests/test_localcheck.py (the browser entry point against the golden files, a column map, a property test that it never raises). No browser test is in CI or in this repo; what was done by hand is in docs/limits.md, "No browser test runs in this repo".
- Run by .github/workflows/ci.yml today: ruff, ruff format, mypy --strict, pytest with a 90 percent coverage gate and branch coverage, `finkit check model/FinKit.SemanticModel --contract contract` and a build of the site. The tmdl job runs the TMDL round trip when it is enabled (see ci.yml); locally it is `bash scripts/tmdl_check_docker.sh`. A workflow linter is planned.

## Demo plan (built, checked by hand)
`finkit site` builds a static site that shows P&L, balance sheet, cash flow, aging and budget against actual for the synthbiz seeds 42, 101 and 102, each number linked to its measure, its DAX text, its Python reference and the identity checks it passed. A local-first page runs the Python reference on the user's own CSV files in the browser through Pyodide, with a column mapper; the files stay in the tab and the runtime is downloaded from a CDN on request. Default data carries a "synthetic data" banner. Screenshots of the site are not taken, and no Power BI screenshots exist because Power BI Desktop does not run on macOS.

## Decisions
Status of each: 1 is built. 2 is built on the Python side and in the DAX text (the DAX is not run on an engine). 3 is built for both references and the identities. 4 is built. 5 is built for the loader, the CSV files, the reference files and the model, except that no display scaling is applied (see docs/adr/0005-integer-cents.md). 8 is built and checked by hand (the files stay in the tab; the runtime comes from a CDN). 6 and 7 are planned.
1. Build on the Microsoft serializer, no own parser.
2. Data-driven statement layout (map plus bridge graph) shared by DAX and Python.
3. Two independent references (Python and DuckDB) plus accounting identities as the numbers oracle.
4. DAX expression snapshot gate: changed means "not verified" until checked on an engine.
5. Integer cents in every table and every measure, no display scaling.
6. Semantic model only in v0.1.
7. An optional engine check through a personal workspace, off by default, no secrets in the repo.
8. A local-first demo with no server: user files never leave the page, and the only external request is the runtime download. Built and checked by hand.
9. A flat table of leaf factors (BridgeLeaf) so that one measure walks the layout at any depth (docs/adr/0009-leaf-factor-bridge.md). Built.

## Decision numbers and ADR files
The numbers in the list above are spec numbers. The files in docs/adr/ have their own numbers, so the two do not match everywhere.

- Spec 1 is docs/adr/0001-build-on-microsoft-serializer.md.
- Spec 2 is docs/adr/0002-data-driven-statement-layout.md.
- Spec 3 is docs/adr/0003-two-references-and-identities.md.
- Spec 4 is docs/adr/0004-dax-snapshot-gate.md.
- Spec 5 is docs/adr/0005-integer-cents.md.
- Spec 6 has no ADR file (planned).
- Spec 7 has no ADR file (planned).
- Spec 8 is docs/adr/0012-static-site-from-stored-output.md.
- Spec 9 is docs/adr/0009-leaf-factor-bridge.md.
- ADR files with no spec number: docs/adr/0006-natural-sign-and-cumulative-balance.md, docs/adr/0010-best-practice-rules-manual.md, docs/adr/0011-mutation-benchmark.md, docs/adr/0013-role-filters-as-checked-text.md and docs/adr/0014-m-queries-as-checked-text.md. ADR 6 in docs/adr/ is not spec decision 6.
- docs/adr/ has no files numbered 0007 and 0008.

## License
All rights reserved. See LICENSE. Outside code contributions are not accepted; bug reports by issue are fine. Third-party parts keep their own licenses and are listed in THIRD_PARTY_NOTICES.md.

## Liability
Every output folder of `finkit reference` and `finkit build-data` carries a NOTICE.txt with the license line and this text, and the command line prints the disclaimer once (built): "Decision support only. Not legal, tax, accounting or assurance advice. No guarantee of compliance or that the statements are correct for your business. Statements are an analysis of your ledger, not audited, reviewed or compiled financial statements." The README says that the model was written as text and its DAX was not run on an engine (built); that changes only with a committed compare result. Account mapping is the user's judgment. Synthetic data only in the repo.

## Honest limits
The checked list of limits is docs/limits.md.

A Linux machine cannot run DAX, so DAX correctness rests on the shared layout, the snapshot gate and a manual or optional engine compare (`finkit compare`, with no engine result yet). The same holds for the role filters and the shared M queries: they are checked as text and against a Python reference, not on an engine. Results on synthetic data show that the checks work on generated ledgers, not on any real company.
