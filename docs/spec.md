# finkit-pbip spec

Status: version 0.0.1 is a scaffold. Built today: the file checks (`finkit check`), a one-table model in TMDL, and the TMDL round trip check on Linux (`scripts/tmdl_check_docker.sh`). Everything else in this spec is planned and is not built.

## Problem
Finance models in Power BI are often rebuilt from scratch: a star schema, an account to statement map, statement lines with subtotals, a cash flow, aging and budget against actual. Power BI projects can be stored as text (PBIP with TMDL), so a model can be checked in CI. Parse and hygiene checks tell you the text is valid. They do not tell you that the balance sheet balances or that the cash flow ties to the change in cash.
finkit-pbip is planned to ship a finance semantic model written as TMDL text, plus a Python reference that recomputes every contracted measure from the same CSV inputs and checks accounting identities, all on Linux CI. It is planned to use existing tools for parsing and hygiene and to add only the finance contract.

## Planned scope (v0.1)
Model (text only, under model/FinKit.SemanticModel/definition/):
- Tables: FactGL (journal lines, integer cents), DimAccount (accounts joined to statement_map.csv), DimDate (generated CSV, fiscal year start as a parameter), DimStatementLine and BridgeStatementLine (layout lines and which lines roll into which subtotal, with sign), FactBudget, FactAROpen and FactAPOpen (invoices less receipts or payments as of a date), DimCustomer, DimVendor. Power Query reads CSVs from one folder path parameter. Relationships single direction, one to many, listed in a contract file.
- About 15 base DAX measures: Actual, Budget, Variance, Variance percent, YTD, prior year, Statement Amount (one measure that walks the layout bridge, so P&L, balance sheet and cash flow subtotals come from data, not from one measure per line), Balance Check, Cash Tie Check, AR and AP aging buckets (current, 1 to 30, 31 to 60, 61 to 90, over 90 days past due).
- Cash flow, indirect method, from the cf_class column in statement_map.csv (operating working capital, non-cash, investing, financing, cash).
- queries/*.dax: EVALUATE queries for every contracted measure, so anyone with Power BI Desktop or DAX Studio can run them and compare.
Python (3.11+, runtime standard library plus duckdb; numpy not needed). Planned CLI:
`finkit build-data data/ --out model-data/` (synthbiz or mapped GL export to the model CSVs), `finkit reference model-data/ --out expected.json`, `finkit check model/` (format and contract checks), `finkit compare expected.json dax-results.csv`, `finkit mutate --suite mutations/ --report out/`.
Planned CI layers on a Linux runner (layers 1 and 2 are built, 3 to 5 are planned):
1. Files: UTF-8 without BOM (a documented PBIP rule), no PBIX or PBIT binaries, expected folder layout.
2. Parse: a small .NET console calls the Microsoft TOM TmdlSerializer (DeserializeDatabaseFromFolder), then serializes back and diffs, so formatting drift fails. Package from NuGet at CI time, never committed.
3. Hygiene: the public Best Practice Analyzer rule set through the Tabular Editor CLI, only if its preview terms allow CI use in a public repo; otherwise this layer is a documented manual step and the README drops the hygiene claim.
4. Contract: the parse step exports the model as JSON; Python asserts every contracted table, column, relationship, measure name and format string, and snapshots each DAX expression hash. A changed expression fails until the snapshot and expected values change in the same PR.
5. Numbers: two independent reference implementations (pure Python integer cents, DuckDB SQL) must agree to the cent with each other and with golden expected.json for synthbiz seeds 42, 101, 102, and must pass the identities: assets equal liabilities plus equity plus current earnings; cash flow total equals the change in CASH role accounts; aging buckets sum to the open subledger balance; subledger open balance equals the AR and AP control account balance; P&L net income equals the change in retained earnings after close.

## Design options and choice
- (a) Baseline B, parse and hygiene checks only. Catches syntax and hygiene, not wrong numbers.
- (b) Write our own TMDL parser or linter: rejected. It duplicates the Microsoft serializer, Tabular Editor and PBIP Lens.
- (c) Write a DAX interpreter for a subset: rejected. Large, and its results would prove our interpreter, not the engine.
- (d) Run DAX in CI against a Fabric or Power BI workspace through XMLA: true end-to-end, but needs a paid or trial tenant and secrets. Kept as an optional, off-by-default workflow that needs a personal account of the owner; never an employer or school tenant.
- (e) Chosen: data-driven layout (statement_map.csv and the bridge) read by both DAX and the Python reference, so most finance logic lives in tested data, and the DAX surface stays at about 15 generic measures. Official parser for syntax, the existing Best Practice Analyzer rules for hygiene, our contract and identities for finance meaning, shipped DAX query files plus `finkit compare` for the engine check on any Windows machine or workspace.
- Python core is pure functions over typed frozen dataclasses (`reference(inputs, layout, as_of) -> StatementSet`), no file IO inside; io.py, cli.py and the .NET tool sit outside it. Layout is a DAG; cycles and orphan lines are errors.

## Complexity
n GL lines, a accounts, p periods, L layout lines, E bridge edges, m open items. Account and period aggregation O(n) with hash maps, memory O(a p). Layout rollup: topological sort O(L + E), then evaluation O((L + E) p). Aging O(m) because receipts carry invoice_id, plus O(m log m) to sort for output. Identity checks O(a p). Contract check O(size of model JSON). Mutation benchmark O(k times one CI run) for k mutants.

## Benchmark
benchmarks/mutations.py applies k = 40 planted defects, each a small text patch to the model or the map, in 8 classes: syntax error, BOM, wrong relationship direction or cardinality, missing relationship, account mapped to the wrong line, sign flip in the bridge, aging bucket boundary off by one day, renamed or deleted measure, changed DAX expression. Metric: share caught per class by baseline B (layers 1 to 3) against the chosen pipeline (layers 1 to 5), with the layer that caught it. Expected honest result: DAX expression changes are caught by the snapshot gate as "changed, not verified" on Linux; only the optional workflow (d) or a manual compare verifies them. A second, small timing table: reference run time median of 5 at 10,000, 100,000 and 1,000,000 GL lines, pure Python against DuckDB against a pandas groupby baseline (dev dependency), labeled one machine. CI runs the full mutation suite (it is the product claim) and asserts the documented catch counts; no timing limits in CI. scripts/reproduce_readme.py regenerates every README number.

## Synthetic data
All data comes from synthbiz output, labeled "synthetic data". synthbiz 0.3.0 has a budget_lines table and fixed asset, loan and equity entries, behind the `--budget-and-cash-flow` option (see its ADR 18; check: `gh release view v0.3.0 -R mehmetsean/synthbiz`). finkit-pbip never imports synthbiz at runtime; a dev dependency pins a synthbiz git tag. Optional: run ledgercheck on an input folder before `build-data` and show its summary (a combination of two existing repos).

## Non-goals
No report pages or visuals in v0.1 (Microsoft says report.json is not supported for editing outside Desktop); semantic model only. No own linter, TMDL parser or DAX engine. No ERP connectors, CSV only. No consolidation, intercompany eliminations, multi-currency or tax. No write-back. No Fabric deployment pipeline. No claim that the model opens in Power BI Desktop until a Windows check is done and its output committed. No Microsoft certification claims. No quantum or ML parts.

## Test plan
- Property tests (hypothesis) on generated ledgers: balanced entries give Balance Check 0 for every period; cash flow total equals the change in cash; aging buckets sum to the open balance and are disjoint; Python and DuckDB agree to the cent; shuffling rows or relabeling ids leaves every statement unchanged; adding an account with zero activity changes nothing; doubling all cents doubles every amount measure and leaves percent measures unchanged; the layout evaluator rejects every cycle.
- Unit and regression: each statement line on a hand-built ledger; aging at exactly 30, 31, 60, 61, 90, 91 days; credit notes and partial receipts; an unmapped account fails `build-data` with its id; fiscal year start other than January; golden expected.json for three seeds; contract fixtures for each CI layer; the .NET tool round trip on a fixture model. Boundary tests: core never imports io or cli. CI: ruff, mypy --strict, pytest with 90 percent line coverage, dotnet build, the mutation suite, actionlint.

## Demo plan
Static GitHub Pages site in site/, built by `finkit site`: P&L, balance sheet, cash flow, aging and budget against actual for synthbiz seeds, each number linked to its measure, its DAX text, its Python reference and the identity checks it passed; a model page with tables, relationships (hand-written SVG) and the mutation benchmark table. Local-first option: a page that loads Pyodide and runs the pure Python reference and map checks on the user's own GL CSV with a column mapper; files never leave the page. Banner "synthetic data" on default data. Design tokens from the synthbiz demo :root block, keyboard use, labels, tables as text, stacks on phones; tools/browser-check/check.mjs must print RESULT: PASS. Screenshots of the site only (Power BI Desktop does not run on macOS, so there are no Power BI screenshots).

## Decisions
1. Build on the Microsoft serializer and existing Best Practice Analyzer rules; no own linter or parser.
2. Data-driven statement layout (map plus bridge DAG) shared by DAX and Python.
3. Two independent references (Python and DuckDB) plus accounting identities as the numbers oracle.
4. DAX expression snapshot gate: changed means "not verified" until checked on an engine.
5. Integer cents in every table; display scaling only in format strings.
6. Semantic model only in v0.1; no report files edited outside Desktop.
7. Optional engine check through a personal workspace, off by default, no secrets in the repo.
8. Local-first demo, no server, no external data calls.

## License
All rights reserved. LICENSE is an exact copy of prompts/LICENSE_TEMPLATE.txt with the creation year. Package metadata: license = "LicenseRef-Proprietary", license-files = ["LICENSE"], no OSI classifiers. README License section with the standard text and the LinkedIn link. The TMDL files, CSVs, expected.json, site and generated outputs carry the same notice. Outside code contributions are not accepted; bug reports by issue are fine. duckdb, Pyodide, the Microsoft TOM NuGet packages (downloaded in CI, not redistributed), the Best Practice Analyzer rules file and Tabular Editor CLI (if used) and synthbiz go in THIRD_PARTY_NOTICES.md with their own licenses; pbi-tools (AGPL) is not used.

## Liability
README, site footer and every output: "Decision support only. Not legal, tax, accounting or assurance advice. No guarantee of compliance or that the statements are correct for your business. Statements are an analysis of your ledger, not audited, reviewed or compiled financial statements." State plainly that the model was written as text and its DAX was not run on the engine unless a committed compare result says so. Account mapping is the user's judgment. Synthetic data only in the repo. Low risk: read-only reporting.

## Honest limits
Linux CI cannot run DAX, so DAX correctness rests on the shared layout, the snapshot gate and a manual or optional engine compare. The Tabular Editor CLI is in limited public preview and its terms for CI use are still to be read, so the hygiene layer may change or fall back to manual. The TOM TMDL package may lag the Desktop format. Results on synthetic data show the checks work on generated ledgers, not on any real company.
