# Limits

Each limit below has a check that you can run from the repo root. Decision support only. Not legal, tax, accounting or assurance advice. No guarantee of compliance or that the statements are correct for your business. Statements are an analysis of your ledger, not audited, reviewed or compiled financial statements.

## DAX has not been run on an engine

The model was written as TMDL text. Its 24 measures were not run on a DAX engine, so no DAX result is claimed. The Python and DuckDB references compute the numbers a correct model is expected to give. `finkit compare` is the tool that compares engine output with them, and no engine output is committed.

Check: `git ls-files | grep -i dax-results` prints nothing, and `grep -ci dax .github/workflows/ci.yml` prints 0. tests/test_compare.py tests `finkit compare` on results built from the stored golden files, not from an engine.

## The workflow runs no DAX

The workflow in .github/workflows/ci.yml has no step that runs DAX. DAX correctness rests on three things: the shared statement layout that the references and the measures both use, the snapshot gate below, and a manual run of the queries in queries/ on an engine you have, followed by `finkit compare`.

Check: `grep -n "run:" .github/workflows/ci.yml` lists every command the workflow runs. None of them evaluates a DAX query.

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

## No model hygiene analyzer is run in CI

No model hygiene analyzer is run in CI. The manual steps, which use your own install, are in docs/best-practice-rules.md, and the reasons are in docs/adr/0010-best-practice-rules-manual.md. No result from one is claimed.

Check: `grep -n "run:" .github/workflows/ci.yml` lists every command the workflow runs: ruff, ruff format, mypy, pytest, `finkit site`, `finkit check` and the TMDL round trip when the tmdl job is enabled. None of them is a hygiene tool.

## The serializer package may lag Power BI Desktop

The TMDL round trip reads and writes the model with the Microsoft package pinned in tools/tmdlcheck/tmdlcheck.csproj and tools/tmdlcheck/packages.lock.json. The package version may lag the TMDL format that the current Power BI Desktop writes, so a model saved by Desktop may not read with it. A passing round trip shows that this package version reads the files. It does not show that Power BI Desktop loads the model or that the CSV partitions refresh.

Check: `grep -n Version tools/tmdlcheck/tmdlcheck.csproj` shows the pinned version. The round trip needs Docker: `bash scripts/tmdl_check_docker.sh`. It was run on Linux aarch64 only (docs/spike.md).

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

Check: `pytest --no-cov tests/test_localcheck.py tests/test_carry_over.py` runs the tests of the reference rules, and `pytest --no-cov tests/test_synthbiz.py` builds a synthbiz sample with the shipped map.
