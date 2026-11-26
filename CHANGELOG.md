# Changelog

## Unreleased

- `scripts/reproduce_readme.py`, `scripts/reproduce_performance.py`, `benchmarks/mutations.py` and `benchmarks/timing.py` write a NOTICE.txt with the synthetic data line next to their output, replace only a NOTICE.txt that this tool wrote, and print one line instead of a traceback when the output cannot be written.
- Performance notes (docs/performance.md): storage mode, incremental refresh, date relationships, cardinality counts from `python scripts/reproduce_performance.py OUT_DIR --check`, DAX cost points read from the measure text and untried steps to measure on Windows. Nothing was measured on a Power BI engine.
- `finkit check` and `finkit compare` print at most 100 problem or difference lines and then the number of the rest.
- The layout check refuses two lines with one label, without letter case and outer spaces, because the report groups statement lines by label.
- `finkit` and `python -m finkit.reportview` end with status 1 and no traceback when the reader of their output closes the pipe early, for example `head`. This also holds when the error output goes to the same closed pipe (`2>&1`).
- A name or message that an error cuts short ends in ` ...`, with no full stop after the mark. The strict model reader names a file by its path inside the definition folder, such as `tables/DimDate.tmdl`.
- One report in PBIR text (model/FinKit.Report) with three pages, one of them a drillthrough page. With `--contract` or `--report DIR`, `finkit check` reads it with a strict reader, fails on a name the model does not have and, with a contract, compares it with the new file contract/report.json; with neither option it prints `report: not checked`. `python -m finkit.reportview tests/golden/seed-42.json` lists each visual with its fields. The model folder has a new definition.pbism file. The report was not opened in Power BI Desktop or the service (docs/limits.md, docs/adr/0017-report-pages-as-checked-text.md).
- The strict reader now reads a relationship end with a quoted name that holds a space, such as `'Dim Date'.Date`.
- `finkit reference` and `finkit build-data` write a NOTICE.txt (license line and disclaimer) into the output folder and print the disclaimer once. The notice says that it covers finkit-pbip, its file layout and its sample data, and that data you supply stays yours. mapping/, model/FinKit.SemanticModel/, contract/, queries/, tests/golden/ and benchmarks/results/ carry a NOTICE.txt (`python scripts/make_notices.py` writes them).
- With `--force`, a NOTICE.txt that the tool did not write is not replaced: the command stops with an error and writes nothing.
- DATA.md says where the data comes from. The timing script reads the folder for its sample from `FINKIT_SCRATCH`.
- The DuckDB reference loads rows in one bulk insert instead of one row at a time. The output is the same (agreement and golden tests), and the timing table in docs/benchmark.md is measured again.
- README and spec: the CI text matches the workflow, and the spec marks built parts as built.
- Three row level security roles in the model (Payables, Receivables and ProfitAndLoss) with filters inside a small grammar. The strict reader reads role files, the contract and the snapshot pin every role and filter, and src/finkit/roleview.py gives the rows of the `build-data` tables each role is expected to see. contract/dax_snapshot.json has a new `role_filters` key and contract/model.json a new `roles` key. The role filters have not been run on an engine (docs/limits.md).
- Power Query M as checked text. expressions.tmdl has a typed Date parameter (ReportDate), a function that loads a typed CSV file and four queries: an append of the open receivable and payable items, a merge that adds the customer name, a pivot of the budget by period and an unpivot back. `src/finkit/mquery.py` checks every query and partition (names, step order, the `in` line, an allowed function list, circles). `src/finkit/mref.py` is a Python reference of append, left merge, unpivot and pivot, checked against synthbiz data. contract/model.json has a new `queries` section. No M engine ran any of it (docs/limits.md, docs/adr/0014-m-queries-as-checked-text.md).
- One calculation group in the model (TimeCalc, with the items Current, YTD, PriorYear and YoYPercent and a format string definition on YoYPercent) with items inside a small grammar. The strict reader reads the group, the contract and the snapshot pin every item and format string, and src/finkit/calcview.py applies an item to a monthly series of the Python reference. contract/dax_snapshot.json has new `calc_items` and `calc_formats` keys and contract/model.json a new `calcGroups` key. model.tmdl sets `discourageImplicitMeasures`. The calculation group has not been run on an engine (docs/limits.md, docs/adr/0015-calculation-groups-as-checked-text.md).
- One field parameter table in the model (MetricSelector, with the labels Actual, Budget, Variance percent and Prior year) in a fixed form with a small grammar for the rows. The strict reader reads it, the contract pins the column settings and every row, the snapshot pins every row, and src/finkit/fieldview.py returns the measure behind a label and its series from the reference output. contract/dax_snapshot.json has a new `field_rows` key and contract/model.json a new `fieldParameters` key. The field parameter has not been run on an engine (docs/limits.md, docs/adr/0016-field-parameters-as-checked-text.md).
- The strict reader now refuses a `///` line that is not directly before a column, measure or partition line, a partition kind other than `m` or `calculated`, a source before its mode, a name that needs quotes and has none, a name that is not printable ASCII or is over 100 characters, long property values, a relationship end that is not table.column, more than 20000000 bytes in the definition folder and a contract folder that is a symbolic link. Contract column lines write `type` before the data type and `no format` and similar words for a missing property, contract lines can be up to 2000 characters and problem lines up to 4000, and `python scripts/make_contract.py` writes nothing that the check would refuse.
- The strict reader also refuses a repeated relationship name, more than 200 files in tables/ or roles/ and a definition folder that is a symbolic link. A relationship end is split at the dot between the table and the column name, so a quoted name with a dot is read as one name. A repeated key in model.tmdl or database.tmdl is cut and escaped in the error.
- The strict reader refuses any unexpected file or folder under definition/, a repeated property line, and names that differ only in letter case.
- The README sentence about CI matches what ran. A test now fails if the role rows reference stops running the model checks.

## v0.1.0

First version. Everything below was written and checked on synthetic data only. The DAX has not been run on an engine (docs/limits.md).

- Typed CSV loader with integer cents, column map, statement map, layout and bridge files, and `finkit build-data`.
- Python reference and DuckDB SQL reference (`finkit reference`, `--engine sql`): statements, cash flow, aging, budget against actual and accounting identities.
- TMDL model with eleven tables, 24 DAX measures, 20 query files, a model contract with a DAX snapshot, `finkit check` and `finkit compare`.
- Mutation benchmark and timing table (docs/benchmark.md) with `scripts/reproduce_readme.py`.
- `finkit site`: a static site from the stored reference output, with a browser page that runs the Python reference on your own files.
- Mapping guide with a worked example, and a page of limits (docs/mapping.md, docs/limits.md).
- Site writer: the marker file is written and moved first, and a write error without a message is reported cleanly.

## Not built in v0.1

These are in docs/spec.md and do not exist yet.

- The command `finkit mutate`. The mutation suite runs through `python benchmarks/mutations.py` and `scripts/reproduce_readme.py` (docs/adr/0011-mutation-benchmark.md).
- The accounting identity that net income equals the change in retained earnings after close. The reference assumes the journal has no closing entries.
- The optional engine check through a personal workspace (spec decision 7). No DAX has been run on an engine.
- A workflow linter.
- Decision records for spec decisions 6 and 7. docs/spec.md, "Decision numbers and ADR files", maps the numbers.
- A check on Windows with Power BI Desktop.
