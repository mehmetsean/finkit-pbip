# ADR 15: Calculation groups as checked text

Status: accepted. Built: model/FinKit.SemanticModel/definition/tables/TimeCalc.tmdl, src/finkit/calcgroup.py, the calculation group reader and `check_calc_groups` in src/finkit/tmdlread.py, the `calcGroups` section of contract/model.json, the item and format string hashes in contract/dax_snapshot.json and src/finkit/calcview.py. The calculation group has not been run on an engine.

Context: a finance model repeats the same time logic (year to date, prior year, change on the prior year) for many measures. A calculation group states it once as items that wrap `SELECTEDMEASURE()`, and a format string definition lets an item set its own format. Both are DAX text, and no DAX engine runs here (docs/adr/0004-dax-snapshot-gate.md). Text that only a hash protects can change meaning without any check saying what it computes.

Options:
- Add no calculation group. Nothing to check, and the time logic stays in separate measures for the statement amount only.
- Allow any DAX in an item and only hash it, as the snapshot gate does for measures. A change is seen, but nothing here can say what an item computes.
- Run the items on an engine in CI. No engine is set up for this repo.
- Keep every item and format string inside a small grammar that plain Python can read and apply to a monthly series, and refuse everything else (chosen).

Decision: the fourth option. A term is `SELECTEDMEASURE()` or `CALCULATE(SELECTEDMEASURE(), F)`, where F is `DATESYTD(Table[column])`, `SAMEPERIODLASTYEAR(Table[column])` or `DATEADD(Table[column], N, UNIT)` with N a whole number from -999 to 999 except zero and UNIT one of MONTH, QUARTER and YEAR. An item is one term, `DIVIDE(T, T)` or `DIVIDE(T - T, T)` for terms T, with single spaces. A format string definition is one of a fixed list in the module. The items are Current, YTD, PriorYear and YoYPercent, and YoYPercent has the format string definition `"0.0%"`.

Consequences:
- The strict reader refuses any other line in the table file, any other item or format form, a repeated item name, an `ordinal` line, two groups with the same precedence, a column that the model does not have or that is not a date column, extra columns, measures or partitions in the group table, and a role filter on the group table. Tests: tests/test_calcgroup.py and tests/test_tmdlread_calc.py.
- The files carry no `ordinal` line. The order of the items in the file is the order that the contract pins. In a local run (observed once, no script reruns it) the serializer wrote no `ordinal` line, also when the input had them. What an engine uses as the ordinal was not checked.
- The model sets `discourageImplicitMeasures` in model.tmdl, and the strict reader requires it when a calculation group is present. Whether an engine requires it was not checked.
- A changed, added, removed or reordered item and a changed format string fail `finkit check --contract` until contract/model.json and contract/dax_snapshot.json change in the same change. The failure line for a changed item or format string says that it was not run on an engine. Tests: tests/test_contract_calc.py.
- src/finkit/calcview.py applies an item to a monthly series of the Python reference. Tests: tests/test_calcview.py, with values written by hand, a property test against a naive reference written in the test and one statement line of a generated synthbiz ledger compared with sums from the raw journal file.
- The reference adds values for year to date, so it fits a series of monthly activity such as a profit and loss line. `test_year_to_date_adds_the_values_of_any_series` in tests/test_calcview.py pins that a cumulative series is added up too.
- The reference does not apply a format string and computes no DAX. What an engine returns for the items is listed as unchecked in docs/limits.md, "Calculation groups were not run on an engine".
- An item that needs another form (a filter on another column, a fiscal year end, another function) is outside the grammar and fails the reader until the grammar, the reference and their tests grow in the same change.
- The mutation benchmark (docs/adr/0011-mutation-benchmark.md) has no calculation group defect class. tests/test_mutants.py asserts its counts with the group in the model.
