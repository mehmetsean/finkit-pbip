# Limits

Each limit below has a check that you can run from the repo root. Decision support only. Not legal, tax, accounting or assurance advice. No guarantee of compliance or that the statements are correct for your business. Statements are an analysis of your ledger, not audited, reviewed or compiled financial statements.

## DAX has not been run on an engine

The model was written as TMDL text. Its 24 measures were not run on a DAX engine, so no DAX result is claimed. The Python and DuckDB references compute the numbers a correct model is expected to give. `finkit compare` is the tool that compares engine output with them, and no engine output is committed.

Check: `git ls-files | grep -i dax-results` prints nothing, and `grep -ci dax .github/workflows/ci.yml` prints 0. tests/test_compare.py tests `finkit compare` on results built from the stored golden files, not from an engine.

## Engine performance was not measured

No refresh, query or visual of this model was timed on a Power BI engine. docs/performance.md is a reading of the model text, counts on synthetic data and steps that were not tried. The timings in docs/benchmark.md are of the Python, DuckDB and pandas reference.

Check: `cat .github/workflows/ci.yml` shows every command the workflow runs, on `run:` lines and in the blocks under `run: |`, and none of them times an engine. benchmarks/results/timing.json holds Python, DuckDB and pandas times only.

## The workflow runs no DAX

The workflow in .github/workflows/ci.yml has no step that runs DAX. DAX correctness rests on three things: the shared statement layout that the references and the measures both use, the snapshot gate below, and a manual run of the queries in queries/ on an engine you have, followed by `finkit compare`.

Check: `cat .github/workflows/ci.yml` shows every command the workflow runs, on `run:` lines and in the blocks under `run: |`. None of them evaluates a DAX query.

## What the snapshot gate means

contract/dax_snapshot.json holds a hash of every DAX expression. `finkit check model/FinKit.SemanticModel --contract contract` fails when an expression differs from its hash, so a changed expression is "changed, not verified" until someone checks it on an engine and updates the snapshot in the same change. The gate shows that the text changed. It does not show that the old or the new text is right. A correct edit fails the gate in the same way as a wrong one.

Check: `test_a_changed_expression_fails_until_the_snapshot_changes` in tests/test_contract.py changes an expression and expects the failure, and `test_a_change_in_white_space_is_not_a_change` shows the hash ignores white space. The mutation benchmark counts five changed expressions as caught for this reason, and docs/benchmark.md says what that means.

## Role filters were not run on an engine

The model has three security roles (Payables, Receivables and ProfitAndLoss) written as TMDL text. No engine has loaded them, so nothing here says what a signed-in user sees in Power BI. The filters are kept inside a small grammar (docs/mapping.md, "Security roles") so that plain Python can read them, and src/finkit/roleview.py gives the rows of the `build-data` tables that each role is expected to see. That reference is a statement of intent with tests, not an engine result.

Not checked on an engine:

- How an engine compares text. The reference compares exactly, so `"pl"` does not match `"PL"`. Letter case, trailing spaces and blank cells on an engine were not checked.
- How an engine passes a filter along a relationship. The reference passes it from the one side to the many side of an active, single direction relationship and refuses any other active shape.
- How an engine joins two roles. The reference joins the filters table by table with OR and then follows the relationships. That can show more rows than the two roles show apart.
- What a measure returns under a role. The reference returns rows and computes no measure.
- A key with no row in a filtered dimension. The reference stops with an error, unless the target of that link is fully visible.
- Whether the Microsoft serializer reads and writes the role files unchanged beyond the round trip itself. The role files were written by hand. `bash scripts/tmdl_check_docker.sh` printed `tmdl: PASS` with the three role files present (run locally on 2026-11-25, not in CI).

Known openings in the shipped roles: every role sees DimDate, DimStatementLine, BridgeStatementLine and BridgeLeaf in full, so it sees the label of every statement line. Payables sees every vendor and Receivables every customer. No role members are in the files.

Check: `pytest --no-cov tests/test_rolefilter.py tests/test_tmdlread_roles.py tests/test_contract_roles.py tests/test_roleview.py tests/test_docs_roles.py`. In tests/test_roleview.py, `test_the_text_compare_is_exact`, `test_two_roles_are_joined_table_by_table_which_is_wider_than_the_row_union`, `test_other_relationship_shapes_are_refused`, `test_tables_that_no_filter_reaches_are_returned_whole` and `test_a_filter_on_the_account_table_alone_leaves_the_party_tables_open` pin the rules and openings above, and `test_data_errors` pins the error for a key with no row. In tests/test_contract_roles.py, `test_a_changed_filter_fails_until_the_snapshot_changes` shows the gate. The round trip needs Docker: `bash scripts/tmdl_check_docker.sh`.

## M queries were not run on an engine

The model has five shared Power Query M queries (a typed CSV load, an append, a merge, a pivot and an unpivot) in expressions.tmdl. No M engine ran them, so nothing here says that Power BI loads them or what rows they return. What exists is a structure check (src/finkit/mquery.py) and a Python reference of the four table steps (src/finkit/mref.py). The check shows that every name is defined before it is used, that the `in` line names the last step, that only listed functions appear and that queries do not form a circle. The reference shows what the table rules are meant to give on small tables and on a generated synthbiz ledger. Neither one executes M.

Not checked:

- Argument counts, argument types and column names inside a call. A call with a wrong column name passes the checker. tests/test_mref_data.py compares the column lists in the load calls with the headers of the CSV files, and that is the only column check.
- Whether an engine returns the rows in the order of the reference, how it handles a null join key, and what Table.Pivot does with a cell outside the pivot values. The reference refuses the last two cases, and the data test compares rows after sorting.
- Types: the typed columns, the date subtraction in days_open and the en-US culture were not run.
- A path from another system. The queries use `DataFolder & "\" & fileName` like the partitions.
- A false refusal. A record field that uses an earlier field of the same record (`[x = 1, y = x]`) is refused, because the checker has no record scopes. `test_a_record_field_cannot_use_an_earlier_field` in tests/test_mquery.py pins this.
- Expression syntax. The checker reads names and structure, not M grammar, so `let a = 1 + + in a`, `each each` and a call with the wrong number of arguments pass. `test_expression_syntax_is_not_checked` in tests/test_mquery.py pins this.
- Speed. No timing of the checker against a baseline was made. `test_a_maximum_size_query_is_checked_fast` and `test_a_long_run_of_one_character_is_fast` in tests/test_mquery.py only bound a maximum size query and long runs at 5 seconds.
- Refresh, privacy levels and query folding. The queries are not loaded into a table.
- That the Microsoft serializer reads other forms of M expression. The round trip: run `bash scripts/tmdl_check_docker.sh` in a copy of tools, model and scripts. It was run by hand on 2026-11-25 on this model with the five queries and passed; no log is stored and it is not in CI.

Check: `pytest --no-cov tests/test_mquery.py tests/test_tmdlread_queries.py tests/test_contract_queries.py tests/test_mref.py tests/test_mref_data.py tests/test_docs_queries.py`. In tests/test_mref.py, `test_unpivot_of_pivot_returns_the_same_rows`, `test_append_adds_the_row_counts_and_keeps_the_order` and `test_merge_left_keeps_the_left_rows_when_right_keys_are_unique` are the property tests. In tests/test_mref_data.py, `test_budget_unpivot_of_the_wide_table_equals_the_budget_rows` compares the reference with the raw budget file. `test_a_circle_of_queries_is_refused` in tests/test_mquery.py and `test_a_bad_query_or_partition_stops_the_reader` in tests/test_tmdlread_queries.py show the planted breaks.

## Calculation groups were not run on an engine

The model has one calculation group, TimeCalc, with the items Current, YTD, PriorYear and YoYPercent, written as TMDL text. No engine has loaded it, so nothing here says what a visual shows when an item is picked. What exists is a grammar check (src/finkit/calcgroup.py) and a Python reference that applies an item to a monthly series (src/finkit/calcview.py). Neither one executes DAX.

Not checked on an engine:

- What each item returns, and how it interacts with a measure that already changes the date filter, such as the YTD measure, or that is not an amount, such as Variance Percent.
- The year. `DATESYTD` has no year end argument here, so the reference restarts the year to date in January. The YTD measure of the model restarts at the fiscal start month, so the two differ when FiscalStartMonth is not January.
- Series that are cumulative. The reference adds the values of the series, so for a balance sheet line it does not state what an engine returns.
- Blank values. In the reference a missing prior year gives a blank percent, a zero prior year gives a blank percent and a missing current value with a prior value gives minus one. Engine blank handling was not checked.
- Dates. The reference works on whole months of a series. Partial months, days with no postings and the dates that an engine keeps in `SAMEPERIODLASTYEAR` and `DATEADD` were not checked.
- The format string. The reference applies none, and how an engine shows `"0.0%"` was not checked.
- The ordinal and precedence of the items, and whether an engine needs the `discourageImplicitMeasures` line.

Expected from the DAX text, not checked on an engine:

- The AR and AP aging measures call `REMOVEFILTERS(DimDate)`, and As Of Date calls `REMOVEFILTERS()`. So on an aging measure PriorYear and YTD likely return the current value, and YoYPercent likely shows 0.0% where that value is not zero.
- Statement Amount reads a balance sheet line through Leaf Balance, which is the balance as of the last date in the filter. So on a balance sheet line YTD likely returns that balance, while the reference adds the monthly values.
- Statement Amount ends in `+ 0`. So for a month with no postings it likely gives 0, for example under PriorYear, while the reference gives blank for a month that its series does not have.

The TMDL round trip: `bash scripts/tmdl_check_docker.sh` printed `tmdl: PASS` with the TimeCalc table present (run locally on 2026-11-25 in a copy of tools, model and scripts, not in CI, no log stored). It shows that the serializer reads the files and writes the same text, not that an engine runs them.

Check: `pytest --no-cov tests/test_calcgroup.py tests/test_tmdlread_calc.py tests/test_contract_calc.py tests/test_calcview.py tests/test_docs_calc.py`. In tests/test_calcview.py, `test_year_to_date_restarts_in_january_by_hand`, `test_year_to_date_adds_the_values_of_any_series`, `test_a_zero_prior_year_gives_blank` and `test_a_blank_current_with_a_prior_value_is_minus_one` pin the rules above. In tests/test_contract_calc.py, `test_a_changed_item_fails_until_the_snapshot_changes` shows the gate. The round trip needs Docker: `bash scripts/tmdl_check_docker.sh`.

## Field parameters were not run on an engine

The model has one field parameter table, MetricSelector, with the labels Actual, Budget, Variance percent and Prior year, written as TMDL text. No engine has loaded it, so nothing here says that Power BI treats it as a field parameter or what a visual shows when a label is picked. What exists is a strict reader (src/finkit/fieldparam.py and src/finkit/tmdlread.py) and a Python reference that names the measure behind a label and returns the series of the reference output (src/finkit/fieldview.py). Neither one executes DAX.

Not checked on an engine:

- That `NAMEOF` and the calculated table evaluate, and which data types the three columns get. The file states no data type.
- That the extended property, the group by column and the sort by columns make a report use the table as a field parameter.
- Slicers, visuals, saved selections and reports. No visual of the report in this repo uses the field parameter.
- What a picked measure shows. The series of the reference is what the Python reference states for that measure, not a result of the field parameter.
- Column references. The grammar accepts measures only.

The TMDL round trip: `bash scripts/tmdl_check_docker.sh` printed `tmdl: PASS` with the MetricSelector table present (run locally on 2026-11-25 in a copy of tools, model and scripts, not in CI, no log stored). It shows that the serializer reads the files and writes the same text, not that an engine runs them.

Check: `pytest --no-cov tests/test_fieldparam.py tests/test_tmdlread_fields.py tests/test_contract_fields.py tests/test_fieldview.py tests/test_docs_fields.py`. In tests/test_fieldview.py, `test_a_measure_without_a_reference_says_so` and `test_prior_year_is_derived_by_hand` pin the rules above. In tests/test_contract_fields.py, `test_a_changed_row_fails_with_the_not_run_line` shows the gate. The round trip needs Docker: `bash scripts/tmdl_check_docker.sh`.

## The report was not opened in Power BI

The folder model/FinKit.Report was written as text. It was not opened in Power BI Desktop or the service. What exists is a strict reader, a check of every name against the model, contract lines and a Python view of the visuals. None of them renders a page or executes DAX.

Not checked:

- That Power BI opens the report or the model. definition.pbism, which Microsoft Learn lists as required, was written from its published schema, and no program of Microsoft has read it here.
- The visual type names and query role names, the empty `themeCollection` and the way titles and alt text are written.
- That a screen reader reads the alt text, that the tab key follows the tab order and that the drillthrough works.
- What the total rows show. By the DAX text, Actual and Budget are blank unless every statement line in the filter is a profit and loss line, so in the budget table the balance sheet rows and the total row are expected to be blank. By the same text, the total row of the amounts table adds statement lines up, which has no meaning.
- That a table is readable: the lines are not sorted by sort_order, and amounts show as integer cents.
- Which rows a table leaves out. A table visual normally leaves out a row where every measure is blank, so in the budget table the balance sheet rows may not appear.
- The aging rows. build-data writes every customer to DimCustomer and every vendor to DimVendor, and each bucket measure ends in `+ 0`, so by the DAX text a customer or vendor with nothing open is expected to show a row of zeros, not to be left out.
- Rows of one name. The aging tables group by DimCustomer[customer_name] and DimVendor[vendor_name]. Names need not be unique in the input, so two customers or two vendors with one name are expected to show as one row with their amounts added. Statement labels cannot repeat: the layout check refuses two lines with one label, without letter case and outer spaces, because the statement tables and the drillthrough use DimStatementLine[label].
- Which rows a visual shows. The Python view prints whole series, not what a slicer or a drillthrough leaves.
- A slicer on the field parameter and a bookmark are not built.
- No check in this repo validates the files against the published JSON schemas.

Check: `pytest --no-cov tests/test_pbirread.py tests/test_pbircontract.py tests/test_reportview.py tests/test_docs_report.py`. In tests/test_pbircontract.py, `test_a_changed_report_fails_and_says_it_was_not_opened` shows the contract gate and `test_a_broken_reference_fails_the_check` the reference check.

## No model hygiene analyzer is run in CI

No model hygiene analyzer is run in CI. The manual steps, which use your own install, are in docs/best-practice-rules.md, and the reasons are in docs/adr/0010-best-practice-rules-manual.md. No result from one is claimed.

Check: `cat .github/workflows/ci.yml` shows every command the workflow runs, on `run:` lines and in the blocks under `run: |`: the Python setup, ruff, ruff format, mypy, pytest, `finkit site`, `finkit check`, the TMDL round trip when the tmdl job is enabled and the test of the job results. None of them is a hygiene tool.

## The serializer package may lag Power BI Desktop

The TMDL round trip reads and writes the model with the Microsoft package pinned in tools/tmdlcheck/tmdlcheck.csproj and tools/tmdlcheck/packages.lock.json. The package version may lag the TMDL format that the current Power BI Desktop writes, so a model saved by Desktop may not read with it. A passing round trip shows that this package version reads the files. It does not show that Power BI Desktop loads the model or that the CSV partitions refresh.

Check: `grep -n Version tools/tmdlcheck/tmdlcheck.csproj` shows the pinned version. The round trip runs in Docker with `bash scripts/tmdl_check_docker.sh` (run locally on Linux aarch64, docs/spike.md), and the tmdl job in .github/workflows/ci.yml runs `bash scripts/tmdl_check.sh` on the ubuntu-latest runner (Linux x64) with that image's .NET SDK.

## Synthetic data only

Every ledger in the repo comes from synthbiz or is written by hand in a test or in docs/mapping.md. No real company data is in the repo. The checks show that the pipeline works on generated ledgers and on small hand-written ones, not on any real company.

Check: `git ls-files '*.csv'` lists mapping/statement_map.csv, mapping/layout.csv and mapping/bridge.csv, which are mapping files for the synthbiz chart of accounts. The test data is generated at test time by tests/test_synthbiz.py and tests/test_synthbiz_reference.py.

## No browser test runs in this repo

The site pages were opened by hand once in headless Chromium, at a desktop size and at a phone size, and looked at for console errors, sideways overflow and accessibility findings. No browser test is in this repo or in the workflow, so nothing is claimed for the current head. In that check the Pyodide download button was not pressed.

Check: `grep -ci playwright .github/workflows/ci.yml` prints 0 and `git ls-files | grep -c "\.mjs$"` prints 0.

## The site move is not atomic

`finkit site` writes the files into a hidden temp folder next to the output folder and then moves them in one by one. A failure while writing leaves the output folder as it was. A crash between two moves can leave a mix of old and new files in the output folder. The marker file `.finkit-site` is written first and moved first, so a folder left in that state is still accepted as a site folder. Run the command again and it replaces every file.

`finkit build-data --force` moves files into an existing folder the same way (docs/mapping.md, "build-data").

Check: tests/test_site.py has `test_the_marker_is_written_and_moved_first` and `test_a_crash_after_the_first_move_leaves_a_folder_that_a_rerun_replaces`.

## What the benchmark does and does not show

The mutation suite plants 45 defects of nine kinds and records which layer catches each one. The pipeline caught all 45 and a baseline of the file check plus the strict parse caught 10. The defects were chosen by the author of the checks. The result is not a catch rate for real models, and the DAX-related defects are caught as "changed", not as "wrong". The timing table is one run on one machine, and no speed claim is made for other machines.

Check: `python scripts/reproduce_readme.py out --check` reruns the mutation suite and compares it with docs/benchmark.md and the README. tests/test_mutants.py asserts the counts.

## Other limits

The shipped statement map, layout and bridge fit the synthbiz 0.3.0 chart of accounts only. Another chart needs its own map (docs/mapping.md, "Mapping a real export"). Balance sheet lines are cumulative from the first journal period, with no opening balances and no closing entries. The local check page runs the Python reference only and was tried in Chromium only. The README "Limits" section lists more.

The strict reader accepts a table name in single quotes that does not need them, for example `table 'FactGL'`. Whether the Microsoft serializer reads that form is not checked by a script in this repo. To check it, copy the folders model, scripts and tools into an empty folder, change the first line of model/FinKit.SemanticModel/definition/tables/FactGL.tmdl in the copy to `table 'FactGL'` and run `bash scripts/tmdl_check_docker.sh` in the copy (needs Docker). The round trip fails if the serializer cannot read the line or writes it back in another form.

Check: `pytest --no-cov tests/test_localcheck.py tests/test_carry_over.py` runs the tests of the reference rules, and `pytest --no-cov tests/test_synthbiz.py` builds a synthbiz sample with the shipped map.
