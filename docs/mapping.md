# Mapping guide

Status: the loader, the column map, the statement map, `finkit build-data`, the layout and bridge files, `finkit reference` (Python and DuckDB engines), the TMDL tables, the DAX measures (as text, not run on an engine), the contract, `finkit compare`, five shared M queries (as text, not run on an engine), three security roles (as text, not run on an engine), one calculation group (as text, not run on an engine), one field parameter table (as text, not run on an engine) and one report in PBIR text (not opened in Power BI) are built. Decision support only. Not legal, tax, accounting or assurance advice. No guarantee of compliance or that the statements are correct for your business. Statements are an analysis of your ledger, not audited, reviewed or compiled financial statements. Account mapping is your judgment.

## Source tables

A source folder holds CSV files named `<table>.csv`. The header row is required. The files are UTF-8 (a BOM is accepted), comma separated. Only the columns listed below are read; other columns are ignored. A missing optional file is an empty table.

Required tables:

- `chart_of_accounts`: account_id, account_name, account_type, normal_balance, role
- `journal_lines`: line_id, je_id, posting_date, account_id, debit_cents, credit_cents

Optional tables:

- `customers`: customer_id, customer_name
- `vendors`: vendor_id, vendor_name
- `ar_invoices`: invoice_id, customer_id, invoice_date, due_date, amount_cents
- `ar_receipts`: receipt_id, invoice_id, receipt_date, amount_cents
- `ap_invoices`: invoice_id, vendor_id, invoice_date, due_date, amount_cents
- `ap_payments`: payment_id, invoice_id, payment_date, amount_cents
- `budget_lines`: budget_id, period, account_id, amount_cents

Rules:

- Dates are YYYY-MM-DD only. Other forms are an error.
- Amounts are integer cents. There is no dollar mode, see docs/adr/0005-integer-cents.md. Invoice, settlement and budget amounts may be negative. In journal_lines a debit or credit may be empty (read as zero) but not negative. A line with both a debit and a credit is accepted; its amount is debit minus credit.
- The period of a journal line is derived from posting_date. A period column in journal_lines is ignored. In budget_lines the period column is read and must look like YYYY-MM.
- account_type is one of ASSET, LIABILITY, EQUITY, REVENUE, EXPENSE. normal_balance is DEBIT or CREDIT. role is empty or one of CASH, AP_CONTROL, AR_CONTROL, FIXED_ASSET, ACCUM_DEPRECIATION, LOAN, EQUITY_CONTRIBUTION, DEPRECIATION.
- A receipt or payment names its invoice with invoice_id. Its customer or vendor column is not read.
- An open amount is computed per invoice: amount minus the settlements dated on or before the as-of date. An invoice dated after the as-of date is left out. A settlement larger than its invoice gives a negative open amount.

Every row error names the file, the line and the column, for example `journal_lines.csv: line 4: column account_id: account not found: '9999'`. The loader checks: a duplicate key in any table, a journal line or budget line whose account is not in the chart, an invoice whose customer or vendor is not in its master table, a receipt or payment whose invoice is not found, a negative debit or credit, a wrong date, a wrong integer, a field longer than its cap, a wrong number of fields, a duplicate or missing header, bad UTF-8 and bad CSV quoting. The line is the line where the row starts, so a quoted field that holds a newline does not shift the numbers of the rows after it. layout.csv and bridge.csv accept up to 10000 lines each. A file-level error (an empty file, a missing header) names the file. Every one of these has a test in tests/test_io.py.

## Column map

If your export uses other header names, give `--column-map map.json`. The file maps a table, then a model column, to the header in your file:

```json
{
  "journal_lines": {
    "line_id": "Entry Line",
    "posting_date": "Date",
    "debit_cents": "Debit",
    "credit_cents": "Credit"
  },
  "customers": {
    "customer_name": "Name"
  }
}
```

List only the columns that differ. The file names stay `<table>.csv`; the map does not rename files. The map is rejected with one clear error for: a repeated key at any level, a top level that is not an object, a table that is not an object, an unknown table name, an unknown column name, a source name that is empty or not text, a source name that is too long, bad JSON and non-UTF-8 bytes (tests/test_colmap.py).

## statement_map.csv

One row per account in the chart. Columns:

- account_id: an account in the chart. One row per account.
- statement: PL or BS.
- line_id: the statement line the account belongs to, any text you choose.
- cf_class: for BS rows, one of OPERATING_WC, NON_CASH, INVESTING, FINANCING, CASH. Empty for PL rows.

```csv
account_id,statement,line_id,cf_class
1000,BS,CASH,CASH
1100,BS,ACCOUNTS_RECEIVABLE,OPERATING_WC
4000,PL,REVENUE,
```

The map fails for: an unknown statement, an unknown cf_class, a BS row without cf_class, a PL row with cf_class, a duplicate account (tests/test_statement_map.py). `finkit build-data` also fails when a chart account has no row, or a row names an account that is not in the chart, and the message names the account.

mapping/statement_map.csv is a map for the chart of accounts of synthbiz 0.3.0. It is a starting point for that chart only. Check: `pytest --no-cov tests/test_synthbiz.py` builds a fresh synthbiz sample with it and fails if any account has no row.

## build-data

    finkit build-data SOURCE --map statement_map.csv [--column-map cm.json] --out OUTDIR [--as-of YYYY-MM-DD] [--force] [--layout layout.csv --bridge bridge.csv]

It writes DimAccount.csv, FactGL.csv, FactBudget.csv, DimCustomer.csv, DimVendor.csv, FactAROpen.csv and FactAPOpen.csv (UTF-8 without BOM, LF line ends). With `--layout` and `--bridge` (both or neither) it also checks the layout against the map like `finkit reference` does, and writes DimDate.csv, DimStatementLine.csv, BridgeStatementLine.csv and BridgeLeaf.csv. Without them the seven files above are written, as before. Rows are sorted by their key, so the order of the source rows does not change the output (tests/test_properties.py).

- DimAccount.csv: the chart joined to the map.
- FactGL.csv: the journal lines with period and amount_cents (debit minus credit).
- DimDate.csv (with `--layout` and `--bridge`): one row per day for every whole calendar year from the first to the last date in the data (journal dates, budget periods, invoice and due dates, settlement dates and the as-of date), with columns date, year, quarter, month, month_name (English) and period (YYYY-MM). It is exact for leap years and century years (tests/test_datedim.py). A span of more than 100 calendar years is an error.
- DimStatementLine.csv: the layout lines with columns line_id, statement, label and sort_order (the order column of layout.csv). BridgeStatementLine.csv: the bridge edges, columns parent_id, child_id and sign. BridgeLeaf.csv: for every line, the leaf lines under it and a signed factor, columns line_id, leaf_id and factor. A leaf line lists itself with factor 1. The factor is the sum, over all paths from the line down to the leaf, of the product of the edge signs, so a child that is reached by two paths counts twice. A leaf with factor 0 is left out. All three are sorted by key. Options and trade-offs are in docs/adr/0009-leaf-factor-bridge.md.
- FactAROpen.csv and FactAPOpen.csv: one row per invoice with amount_cents, settled_cents and open_cents as of the as-of date. The default as-of date is the last posting date in the journal.
- An existing output folder that is not empty is refused unless you give `--force`. NOTICE.txt is a reserved name written by the tool. With `--force` the file names above are replaced, and so is a NOTICE.txt that the tool wrote before (its text starts with "All rights reserved by Mehmet Tuzunkan."). A NOTICE.txt with any other text is not replaced: the command stops with an error and writes nothing, so move or delete that file first. Nothing else is touched or deleted (tests/test_build.py). The line `build-data: wrote N files` counts NOTICE.txt (12 with the layout and bridge, 8 without).
- All the files are first written to a hidden temporary folder next to the output folder. A new output folder appears in one rename. With `--force` on an existing folder the files are moved in one by one, so a failure in that last step can leave some files new and some old. A failure while writing leaves the old files unchanged (tests/test_build.py).
- The output path must not be a symbolic link (also not a dangling one). With `--force`, every model file name and NOTICE.txt in the output folder must be absent or a regular file, otherwise the command stops before it changes anything (tests/test_build.py).
- If the process is killed during the write, a hidden folder named like `.OUTDIR.tmp-1a2b3c4d` can stay next to the output folder. It only holds partial copies. Delete it by hand.
- The files are plain CSV. A text cell that starts with `=`, `+`, `-` or `@` (for example an account name) can be run as a formula when the file is opened in a spreadsheet program. The command does not change cell text. Open the files as text, or review such cells first.
- The loader opens source files without following links and reads only regular files. It counts bytes while reading and stops at a size and row cap (constants at the top of src/finkit/io.py).
- On a bad input the command prints one `Error:` line and exits with status 1.

Check it on synthetic data:

    synthbiz generate --seed 42 --months 12 --budget-and-cash-flow --out sample
    finkit build-data sample --map mapping/statement_map.csv --out model-data

## layout.csv and bridge.csv

The layout says which statement lines exist and how subtotals roll up. It is a directed acyclic graph. A leaf line gets its amount from the accounts that the statement map sends to it. A subtotal line is the signed sum of its children. A child may sit on the other statement, for example NET_INCOME feeding the balance sheet line CURRENT_EARNINGS.

Columns of layout.csv: line_id, statement, label, order.
Columns of bridge.csv: parent_id, child_id, sign.

- line_id: any text you choose. It matches the line_id column of the statement map for leaf lines.
- statement: PL or BS. A PL line cannot have a BS child.
- label: text for the output files and the report. Two lines cannot have one label, without letter case and outer spaces, because the report groups statement lines by label.
- order: an integer that sorts the lines inside one statement in the output.
- sign: 1 adds the child to the parent, -1 subtracts it. Any other value is an error.

A small example (indented, not a file):

    line_id,statement,label,order
    REVENUE,PL,Revenue,10
    COST_OF_GOODS,PL,Cost of goods,20
    GROSS_PROFIT,PL,Gross profit,30

    parent_id,child_id,sign
    GROSS_PROFIT,REVENUE,1
    GROSS_PROFIT,COST_OF_GOODS,-1

The layout fails for: a duplicate line, two lines with one label (without letter case and outer spaces), an edge with an unknown line, a sign that is not 1 or -1, a duplicate edge, a map account whose line is not in the layout, a line whose statement differs from the statement map, a line that has map accounts and also children, a line with no map account and no children, a PL line with a BS child, and a cycle (the message names the lines on it). Every message names the line. Each one has a test in tests/test_layout.py, and the file errors are in tests/test_layout_files.py.

mapping/layout.csv and mapping/bridge.csv are defaults for the synthbiz 0.3.0 chart: REVENUE to NET_INCOME on the P&L, and TOTAL_ASSETS, TOTAL_LIABILITIES, CURRENT_EARNINGS, TOTAL_EQUITY and TOTAL_LIABILITIES_AND_EQUITY on the balance sheet. They fit that chart only.

## Model tables

The TMDL model in model/FinKit.SemanticModel/definition has one table file per CSV file that `finkit build-data --layout ... --bridge ...` writes, with the same names (FactGL, DimAccount, DimDate, DimStatementLine, BridgeStatementLine, BridgeLeaf, FactBudget, FactAROpen, FactAPOpen, DimCustomer, DimVendor), and two files with no CSV: TimeCalc.tmdl for the calculation group (see "Calculation groups") and MetricSelector.tmdl for the field parameter (see "Field parameters"). Each partition of the eleven data tables is a Power Query step list: read the CSV from `DataFolder & "\<Table>.csv"`, promote the header row, then set a type for every CSV column (text, whole number for cents and counts, date for dates) with the en-US culture.

Parameters (expressions.tmdl, three, with the meta text pinned by the contract):

- DataFolder: the folder that holds the eleven CSV files, as a Windows style path without a trailing backslash. The committed value C:\finkit\model-data is a placeholder. Change it before you refresh.
- ReportDate: a date, default 2025-12-31 (`#date(2025, 12, 31)`). OpenItemsAppended uses it to add days_open. Nothing else reads it.
- FiscalStartMonth: a whole number from 1 to 12, default 1 (the M code does not check the range; tests/test_fiscal_model.py checks that the committed value is from 1 to 12). DimDate adds fiscal_month = ((month - start + 12) mod 12) + 1 and fiscal_year, which is the calendar year in which the fiscal year ends (with start 1, the calendar year). With start 7, July 2025 is fiscal month 1 of fiscal year 2026.

Columns that Power Query adds and no CSV has: fiscal_year and fiscal_month in DimDate, and period_start in FactBudget (the first day of the period, so the budget can relate to DimDate).

Relationships (relationships.tmdl), all one to many, single direction, active. The first column is the many side.

| From | To |
| --- | --- |
| FactGL.account_id | DimAccount.account_id |
| FactGL.posting_date | DimDate.date |
| FactBudget.account_id | DimAccount.account_id |
| FactBudget.period_start | DimDate.date |
| FactAROpen.party_id | DimCustomer.customer_id |
| FactAROpen.invoice_date | DimDate.date |
| FactAPOpen.party_id | DimVendor.vendor_id |
| FactAPOpen.invoice_date | DimDate.date |
| DimAccount.line_id | DimStatementLine.line_id |
| BridgeStatementLine.parent_id | DimStatementLine.line_id |
| BridgeLeaf.line_id | DimStatementLine.line_id |

The due dates, BridgeStatementLine.child_id and BridgeLeaf.leaf_id have no relationship; the leaf measures filter DimAccount[line_id] with TREATAS instead. tests/test_model_tmdl.py reads the TMDL text and checks, on a synthbiz sample, that every column and its type match the CSV header, that each one side column is unique and has no blanks, and that every many side value has a match. It also checks that no table pair has more than one filter path (following the filter direction from the one side to the many side), that no many side key column has a blank, and that the DimDate fiscal formula and the FactBudget.period_start formula have the text given in the tests. tests/test_fiscal_model.py mirrors the fiscal formula in Python and checks the worked example above. Not checked: that Power BI loads the files and that the Power Query code for the added columns gives the values above, because no engine runs here.

## Measures

The model has 24 measures: 20 public and 4 hidden helpers. Every amount is integer cents with the format string `#,0`. No measure divides money, rounds or converts to a decimal type (tests/test_dax_measures.py scans every expression). The DAX was written as text and has not been run on an engine. What is checked without one: the TMDL serializer reads the files (scripts/tmdl_check_docker.sh), every table, column and measure that an expression names exists (tests/test_dax_measures.py), the aging conditions are evaluated in Python for 200 values of days past due and must give the bucket of src/finkit/aging.py, the Variance Percent formula is mirrored in Python and compared with the reference on random integers, and the leaf factors are compared with the reference layout evaluation on random layouts (tests/test_leaf_factors.py). tests/test_dax_mirror.py also re-writes the Statement Amount walk, the budget walk, the cash flow net change, Balance Check, Cash Tie Check and the aging totals in Python over the model CSV files of `finkit build-data` for synthbiz seeds 42, 101 and 102 and compares them with the golden files, and re-writes YTD and Prior Year on a 24 month ledger with fiscal start months 1 and 7 against the values that `finkit compare` derives. That is a check of the rules and of the files, not of DAX. A real engine can still disagree with any of these.

| Measure | Table | Rule |
| --- | --- | --- |
| Statement Amount | DimStatementLine | For the lines in the filter, the sum over BridgeLeaf rows of factor times the leaf amount. The leaf amount is the natural sign activity of the leaf line for a PL line, and the natural sign balance up to the last date in the filter for a BS line. The reference value of the same cell is statements.csv. |
| Actual | DimStatementLine | Statement Amount for a PL line. Blank unless every line in the filter is a PL line. Reference: actual_cents of budget_vs_actual.csv. |
| Budget | DimStatementLine | The same walk over the budget lines, 0 for a PL line without budget. Blank unless every line in the filter is a PL line. Reference: budget_cents. |
| Variance | DimStatementLine | Actual minus Budget. Reference: variance_cents. |
| Variance Percent | DimStatementLine | Basis points, rounded half away from zero, as an integer: sign of the variance times (2 times the absolute variance times 10000 plus the absolute budget) divided by (2 times the absolute budget), whole part. Blank when the budget is 0 or blank. Reference: variance_bp. |
| YTD | DimStatementLine | Statement Amount over the days of the fiscal year (DimDate[fiscal_year]) up to the last date in the filter. For a BS line this is the same as Statement Amount. |
| Prior Year | DimStatementLine | Statement Amount for the same month one calendar year earlier. It uses the last month in the filter only, so it is meant for a month filter. |
| Balance Check | FactGL | Assets less liabilities less equity less earnings, by account type, from the first posting to the last date in the filter. It is 0 when the ledger balances. |
| Cash Flow Net Change | FactGL | Minus the debit minus credit amount of the accounts of type REVENUE and EXPENSE and of the balance sheet accounts with cf_class NON_CASH, OPERATING_WC, INVESTING or FINANCING, in the filter. Reference: net_change_cents of cash_flow.csv. |
| Cash Tie Check | FactGL | Cash Flow Net Change minus the debit minus credit movement of the accounts with role CASH. It is 0 when the cash flow ties to cash. |
| AR Current, AR 1 to 30, AR 31 to 60, AR 61 to 90, AR Over 90 | FactAROpen | The sum of open_cents of the invoices whose due date puts them in the bucket, with the date filter removed (an invoice date filter would otherwise cut the open items), with the as-of date taken from the measure As Of Date. Current is 0 or fewer days past due, Over 90 is 91 or more. Reference: aging_ar.csv. |
| AP Current, AP 1 to 30, AP 31 to 60, AP 61 to 90, AP Over 90 | FactAPOpen | The same for payables. Reference: aging_ap.csv. |

Hidden helpers: Leaf Activity and Leaf Balance (FactGL) and Leaf Budget (FactBudget) give the amount of one leaf line, and As Of Date (FactGL) is the last posting date. As Of Date equals the default as-of date of `finkit build-data`. A build with another `--as-of` gives open amounts that the aging measures bucket against the wrong date, and `finkit compare` shows that as differences when the reference was run with the same `--as-of`.

Other limits of the measures: Statement Amount over a filter with several lines adds the lines up, which has no meaning for a statement. The Balance Check and Cash Tie Check measures read the whole ledger of the filter, not a statement line. No amount near the limits of the number types of an engine was tried.

## Query files and compare

queries/ holds one file for each public measure, 20 in all, named after the measure in lower case with underscores (statement_amount.dax, ar_1_to_30.dax). `python scripts/make_queries.py` writes them from src/finkit/daxspec.py, and tests/test_dax_measures.py fails if a committed file differs. Each query is one EVALUATE statement that returns four columns: measure, key, period and value.

- Statement Amount, YTD and Prior Year: one row per statement line and journal period. key is the line_id, period is YYYY-MM.
- Actual, Budget, Variance and Variance Percent: one row per PL line and per period of the journal or of the PL budget lines. A Variance Percent without a result is an empty value.
- Cash Flow Net Change, Balance Check and Cash Tie Check: one row per journal period, with an empty key.
- AR and AP buckets: one row per customer or vendor with an open amount that is not 0 (key is the party id, period is empty) and one total row with an empty key.

To compare, run each query in a tool that can run DAX against the model, export each result as CSV, and join the files into one `dax-results.csv` with a single header line `measure,key,period,value`. The value is a whole number of cents, or empty for a blank result.

    finkit compare EXPECTED RESULTS [--fiscal-start-month N] [--allow-partial]

EXPECTED is a JSON file in the format of tests/golden/seed-42.json (an object with `files`, which holds statements.csv, cash_flow.csv, aging_ar.csv, aging_ap.csv, budget_vs_actual.csv, identities.csv and as_of.csv, each an object with `header` and `rows`, all text), or the folder that `finkit reference --out` wrote. RESULTS is the joined CSV (UTF-8, a BOM is accepted, blank lines are skipped).

- It prints one line per difference: `mismatch` (both have a value, the values differ), `missing` (the reference has a value, the results have no row) and `unexpected` (the results have a row that the reference has not), each with the measure, key and period. After 100 difference lines it prints the number of the rest. It then prints `compare: PASS` or `compare: FAIL` with the counts, and exits with status 1 on any difference.
- A measure that has no row at all in the results fails the run: its name is printed on a `compare: no rows in the results for:` line and the exit status is 1. With `--allow-partial` those measures are skipped and only the others decide the exit status, for a run of a few queries.
- The reference must have been run without `--as-of`, or with an `--as-of` equal to the last posting date. The aging measures take the last posting date as their as-of date, so compare stops with an `Error:` line when as_of.csv says otherwise (and `finkit build-data` should use the same date for the open amounts).
- Balance Check and Cash Tie Check are expected to be 0 for every journal period when the matching identity row in identities.csv is PASS (assets equal liabilities plus equity plus current earnings, and cash flow equals the change in cash). When the row is FAIL compare stops with an `Error:` line, because no expected value exists; when it is SKIP those two measures have no expected rows. YTD and Prior Year are derived from statements.csv: YTD of a PL line adds the periods of the same fiscal year up to the period, Prior Year takes the amount of the same month one year earlier (for a BS line the balance of the last period at or before that month, 0 if none, for a PL line 0 if the month has no postings). `--fiscal-start-month` (1 to 12, default 1) is not read from the model: it must be given the same value as the FiscalStartMonth parameter that was set in the model when the queries were run, otherwise YTD differs.
- A bad input prints one `Error:` line and exits with status 1: a header other than `measure,key,period,value`, a row with another number of columns, an unknown measure, a value that is not an integer of at most 18 digits, a repeated row, an empty file, a bad CSV, a file that is not UTF-8 or too large (100 MB), a failed identity, an as-of date other than the last posting date, and every shape problem in EXPECTED.

The reference side of this check is built and tested (tests/test_compare.py builds the results from the golden files by a separate small converter). No result file from an engine is committed, so nothing here says that the DAX gives these numbers.

## Contract

contract/model.json lists every table, column (with type and format string), relationship (with both cardinalities, the filter direction and whether it is active, defaults written out) and measure (table, name, format string, hidden or visible) as one line of text each. contract/dax_snapshot.json holds the SHA-256 of every measure expression, with each run of white space cut to one space first (a white space change inside a text literal is not seen). `finkit check model/FinKit.SemanticModel --contract contract` and tests/test_contract.py compare both files with the shipped TMDL text and print one line per difference, at most 100 and then the number of the rest. `finkit check` prints file problems the same way. A changed expression is reported as not verified on an engine until the snapshot changes in the same change. model.json also has a `roles` section with one line for each security role and one for each table it filters, and dax_snapshot.json holds the SHA-256 of every role filter under `role_filters`, so a changed, added or deleted role or filter fails the same way (tests/test_contract_roles.py). model.json has a `calcGroups` section with the precedence of the group and the position and format kind of each item, and dax_snapshot.json holds the SHA-256 of every item expression under `calc_items` and of every format string under `calc_formats` (tests/test_contract_calc.py). model.json has a `fieldParameters` section with the three columns of each field parameter table and each of its rows in order, and dax_snapshot.json holds the SHA-256 of every row under `field_rows`; a difference in either is reported with the words that it was not run on an engine (tests/test_contract_fields.py). To update these files and contract/report.json (see "Report") after a change on purpose, run `python scripts/make_contract.py` and read the diff. The script writes nothing when `finkit check` would refuse the new files (a contract line over 2000 characters, more than 10000 lines in a section or a file over 1000000 bytes). A contract folder that is a symbolic link is refused by the check and by the script (tests/test_reader_limits.py).

The contract lines of columns also carry summarizeBy, sourceColumn, hidden and key and, when set, the sort by column. A property that is not set is written as `no type`, `no format`, `no summarize` or `no source`, so it differs from a property with that word as its value. A table name with a dot is written in single quotes before the dot and the column name. A problem line is cut after 4000 characters and then ends in `...`. Also, the partitions carry the type, the mode and a hash of the Power Query text, the parameters carry the name and the meta text (not the value, which a user changes), the shared M functions and queries carry the name, the kind (function or query) and a hash of the text, and settings carry the model and database properties and the table properties such as dataCategory. Descriptions and display folders are outside the contract (see docs/adr/0004-dax-snapshot-gate.md).

The check reads the TMDL text with src/finkit/tmdlread.py. It handles only the form that the serializer writes back (the round trip keeps the files in that form), not general TMDL. A line that the reader does not know, a repeated name (table, column, measure, partition, relationship, role, parameter, query, calculation item, field parameter label; letter case does not make two names different), a property line that appears twice in model.tmdl, database.tmdl or a table file and a model.tmdl whose `ref table` or `ref role` lines differ from the table and role files are errors. Line ends CRLF are read as LF. In the compare input a repeated row, a line that is both PL and BS and a statement other than PL or BS are errors.

A value cell of the query results has at most 18 digits, with an optional minus sign.

## Accepted TMDL form

The contract check reads the model files with a strict reader (src/finkit/tmdlread.py) that accepts only the form the serializer writes back for this model. The Docker round trip (`bash scripts/tmdl_check_docker.sh`) is the authority on that form; the reader is not a general TMDL parser. It refuses these, with the file path and line number, and this is by design:

- `lineageTag` and annotation lines (the round trip writes none for this model).
- A flag written with a value, such as `isHidden: true` (the form is the bare word `isHidden`).
- `//` comment lines. A `///` description line is read and ignored only directly before a column, measure or partition line of a table file (or before another `///` line that is). Anywhere else it is refused.
- A partition of a kind other than `m` or `calculated`, in lower case, and a partition without a `mode` line before its `source` line.
- Except on the first line of model.tmdl and database.tmdl: a name with a dot, equals sign, colon, single quote or white space that is not in single quotes (the quoting rule of the TMDL overview, https://learn.microsoft.com/en-us/analysis-services/tmdl/tmdl-overview, read 2026-11-25), and any name that is not printable ASCII, holds `|`, has a space at either end or is longer than 100 characters. A quoted name that holds a single quote, and a quoted expression name, are refused too.
- A relationship end that is not exactly a table name, a dot and a column name. Either name can be in single quotes, so `'Dim Date'.Date` is read; a space outside the quotes is refused (tests/test_tmdlread.py).
- A dataType, formatString, summarizeBy, sourceColumn, dataCategory, partition mode, model or database value or model or database key over 100 characters, a parameter meta text over 300 characters, and `|` in a dataType, formatString, summarizeBy or sourceColumn value.
- More than 20000000 bytes over all files of the definition folder.
- A blank line inside a multi-line measure expression.
- A byte order mark at the start of a file.
- Any property, line or indentation that the reader does not know.
- A definition folder that is a symbolic link, and more than 200 files in the tables folder or in the roles folder.
- A relationship name that appears twice.
- Any file or folder under definition/ other than database.tmdl, expressions.tmdl, model.tmdl, relationships.tmdl and the folders tables and roles, and in those two folders any name that does not end in `.tmdl` in lower case. A subfolder, a file such as `.DS_Store` and a linked tables or roles folder are refused (tests/test_tmdlread_files.py).
- In expressions.tmdl, anything but a parameter line (one line, `expression Name = value meta [...]`; a one-line expression with no `meta [` is refused) or a query (`expression Name =` alone on its line, then every line of the text indented with exactly two tabs and no blank line inside). `lineageTag`, `queryGroup` and annotation lines are not read.
- In a role file, anything but the role line, `modelPermission: read` on the second line and one-line `tablePermission` filters inside the grammar in "Security roles" below.
- In a calculation group table, anything but `calculationGroup`, one `precedence` line before the items, one-line `calculationItem` lines with at most one `formatStringDefinition` line each, and the columns Name and Ordinal as written in the file. An `ordinal` line is refused. A calculation group also needs the line `discourageImplicitMeasures` in model.tmdl.
- A calculated partition or a `relatedColumnDetails` or `extendedProperty` line anywhere but in a field parameter table in the form described in "Field parameters" below.

A change that makes the reader refuse a file is fixed by writing the file in the serialized form, or, if the serializer starts to write a new line for the model, by teaching the reader that line in the same change.

## Security roles

Status: built as text and checked in Python. The role filters have not been run on an engine (docs/limits.md, "Role filters were not run on an engine").

The model has three row level security roles, one file each under model/FinKit.SemanticModel/definition/roles. Every role has `modelPermission: read` and these table filters:

| Role | Table | Filter |
| --- | --- | --- |
| Payables | DimAccount | `[role] = "AP_CONTROL"` |
| Payables | DimCustomer | `FALSE()` |
| Payables | FactAROpen | `FALSE()` |
| ProfitAndLoss | DimAccount | `[statement] = "PL"` |
| ProfitAndLoss | DimCustomer | `FALSE()` |
| ProfitAndLoss | DimVendor | `FALSE()` |
| ProfitAndLoss | FactAPOpen | `FALSE()` |
| ProfitAndLoss | FactAROpen | `FALSE()` |
| Receivables | DimAccount | `[role] = "AR_CONTROL"` |
| Receivables | DimVendor | `FALSE()` |
| Receivables | FactAPOpen | `FALSE()` |

In the filters, `[role]` is the account role column of DimAccount, not a security role.

Filter grammar. A filter is `FALSE()` (no rows), or one or more terms of the form `[column] = "text"`, joined only by `&&` or only by `||`, with single spaces as shown. A column name is ASCII letters, digits and underscores and does not start with a digit. The text is one or more ASCII letters, digits and underscores. The reader refuses everything else with the file path and line number: mixed `&&` and `||`, brackets, `NOT`, other operators, functions, numbers, an empty text, a table name before the column, a filter spread over several lines, a `member` line, an annotation, and a model permission other than read. It also refuses a filter on a table or column the model does not have, a column that is not a text column, two filters on one table in one role, a role file whose name differs from the role, and a model.tmdl whose `ref role` lines differ from the role files. Tests: tests/test_rolefilter.py and tests/test_tmdlread_roles.py.

Reference. `visible(model, tables, names)` in src/finkit/roleview.py takes the model read by the strict reader, the tables of `finkit build-data` and one or more role names, and returns the rows of every table that the roles are expected to see. Its rules:

- A row passes a filter when its cells equal the texts exactly (`&&`: every term, `||`: at least one term).
- A table without a filter in a role is open in that role.
- With several roles, a row passes when it passes the filter of at least one role for its table, and a table that is open in one of the roles is open. The join is made table by table, before the relationships are followed.
- A filter is passed from the one side of an active, single direction, many to one relationship to the many side: a row on the many side stays only if the row it points to stays. This repeats until nothing changes, so a filter on DimStatementLine reaches DimAccount and then FactGL. An inactive relationship is not followed. Any other active relationship shape is an error.
- When rows of a table on the one side are hidden, a key on the many side with no row on the one side is an error, and so is a repeated key on the one side.

What each role filters, reaches through a relationship, or leaves open:

| Role | Filtered | Through a relationship | Open |
| --- | --- | --- | --- |
| Payables | DimAccount, DimCustomer, FactAROpen | FactBudget, FactGL | BridgeLeaf, BridgeStatementLine, DimDate, DimStatementLine, DimVendor, FactAPOpen |
| ProfitAndLoss | DimAccount, DimCustomer, DimVendor, FactAPOpen, FactAROpen | FactBudget, FactGL | BridgeLeaf, BridgeStatementLine, DimDate, DimStatementLine |
| Receivables | DimAccount, DimVendor, FactAPOpen | FactBudget, FactGL | BridgeLeaf, BridgeStatementLine, DimCustomer, DimDate, DimStatementLine, FactAROpen |

No relationship joins DimAccount to FactAROpen, FactAPOpen, DimCustomer or DimVendor, so a filter on DimAccount alone leaves them open. Each role closes the ones it must not see with `FALSE()`. DimDate, DimStatementLine, BridgeStatementLine and BridgeLeaf are open in every role, so every role sees the calendar and the whole statement layout, including the labels of lines whose amounts it cannot see. Payables sees every vendor and every open payable, and Receivables every customer and every open receivable: there is no filter per party.

tests/test_roleview.py checks the rows of each role by hand on a small ledger, on a synthbiz ledger against the raw CSV files, and against a naive reference in property tests. tests/test_docs_roles.py compares the two tables above with the model. The reference returns rows. It does not compute any measure under a role.

## Power Query queries

Status: built as text and checked in Python. No M engine ran the queries (docs/limits.md, "M queries were not run on an engine"). The queries are shared expressions in expressions.tmdl. They are not loaded as tables, so none of them changes the eleven data tables or the 24 measures.

| Name | Kind | What it does | Reference |
| --- | --- | --- | --- |
| LoadCsv | function | Loads `DataFolder & "\" & fileName`, promotes the header row and sets the types in the list `columnTypes`. | none (no table step to state) |
| OpenItemsAppended | query | Loads FactAROpen.csv and FactAPOpen.csv, adds a `side` column (AR or AP) to each, appends them with Table.Combine and adds days_open (ReportDate minus invoice_date). | `append` |
| ReceivablesWithCustomer | query | Joins FactAROpen to DimCustomer on party_id = customer_id (Table.NestedJoin, JoinKind.LeftOuter) and expands customer_name. | `merge_left` |
| BudgetWide | query | Drops budget_id, takes the sorted distinct periods and pivots period into columns with List.Sum (Table.Pivot), one row for each account. | `pivot` |
| BudgetLong | query | Takes BudgetWide and unpivots every column but account_id back into period and amount_cents (Table.UnpivotOtherColumns). | `unpivot_other` |

What the checker (src/finkit/mquery.py) accepts. The text is one optional function head, `(name as type, ...) as type =>`, then one `let` with steps `Name = expression` separated by commas, then `in` and the name of the last step. The type words are text, number, date, table, list, logical and any. A name in an expression must be a parameter, another query, a parameter of the function or an earlier step; the error says "is not defined" or "is used before it is defined". A word with a dot must be in the `FUNCTIONS` set of the module (the functions and constants of the eleven partitions and the queries above, for example Table.Pivot and JoinKind.LeftOuter). Field names inside `[...]` are not looked up. The checker refuses: comments, a nested `let` (a `let` anywhere after the first word), `in` inside brackets, quoted names (`#"..."`), any `#` word but `#date`, brackets that do not match, text in double quotes that is not closed, a repeated step name, a step or function parameter that has the name of a query or parameter, a query that has the name of a parameter (two query names, or a query and a parameter name, that differ only in letter case count as the same), and queries that use each other in a circle. A text is at most 20000 characters with at most 200 steps, and a model has at most 200 queries. White space is read as single spaces. Every error names the query, and for a partition the table and the partition (for example `DimDate.DimDate`). A record field cannot use another field of the same record, so `[x = 1, y = x]` is refused with "'x' is not defined" (a safe false refusal: write the value again or use a step). A function with no parameters is refused ("a function with no parameters is not accepted"); a function head is read after white space is cut to single spaces, so the same holds for a head that has extra indent. What it does not check: the M grammar (`let a = 1 + + in a` passes), argument counts, types, column names and results, which are listed in docs/limits.md.

What the reference (src/finkit/mref.py) states, on a table of columns and rows whose cells are text, whole numbers or null:

- `append(tables)` (Table.Combine): the columns are the union in order of first appearance, a missing cell is null, the rows keep their order.
- `merge_left(left, left_key, right, right_key, expand, names)` (Table.NestedJoin with JoinKind.LeftOuter, then Table.ExpandTableColumn): every left row stays. A left row with no match gets null cells. A left row with n matches appears n times. A null key on either side is an error, and so is a new column name that already exists.
- `unpivot_other(table, keep, attribute, value)` (Table.UnpivotOtherColumns): for each row and each column that is not kept, one row of the kept cells, the column name and the cell. A null cell makes no row. A zero does.
- `pivot(table, values, attribute, value)` (Table.Pivot with List.Sum): one row for each distinct combination of the other columns, in order of first appearance, one column for each pivot value, a sum of whole numbers, null where no row had a value. A cell of the attribute column that is not in the pivot values is an error.

The reference is a statement of the rules with tests, not an engine result. In particular, row order, null keys and the handling of a value outside the pivot values on an engine were not checked: the reference refuses the last two and the tests compare rows after sorting where the order is not the point.

Tests: tests/test_mquery.py, tests/test_tmdlread_queries.py, tests/test_contract_queries.py, tests/test_mref.py and tests/test_mref_data.py.

## Calculation groups

Status: built as text and checked in Python. The calculation group has not been run on an engine (docs/limits.md, "Calculation groups were not run on an engine").

The table TimeCalc holds one calculation group with precedence 10. Its columns are Name and the hidden Ordinal. The items, in file order:

| Item | Expression | Format string |
| --- | --- | --- |
| Current | `SELECTEDMEASURE()` | none |
| YTD | `CALCULATE(SELECTEDMEASURE(), DATESYTD(DimDate[date]))` | none |
| PriorYear | `CALCULATE(SELECTEDMEASURE(), SAMEPERIODLASTYEAR(DimDate[date]))` | none |
| YoYPercent | `DIVIDE(SELECTEDMEASURE() - CALCULATE(SELECTEDMEASURE(), SAMEPERIODLASTYEAR(DimDate[date])), CALCULATE(SELECTEDMEASURE(), SAMEPERIODLASTYEAR(DimDate[date])))` | `"0.0%"` |

The grammar (src/finkit/calcgroup.py): a term is `SELECTEDMEASURE()` or `CALCULATE(SELECTEDMEASURE(), F)`; F is `DATESYTD(Table[column])`, `SAMEPERIODLASTYEAR(Table[column])` or `DATEADD(Table[column], N, UNIT)`, N a whole number from -999 to 999 except zero, UNIT one of MONTH, QUARTER and YEAR; an item is a term, `DIVIDE(T, T)` or `DIVIDE(T - T, T)`. Spaces are exactly as shown. A format string definition is one of `"0%"`, `"0.0%"`, `"0.00%"`, `"#,0"`, `"#,0.00"` and `SELECTEDMEASUREFORMATSTRING()`. An item expression has at most 1000 characters, a format string at most 100, and a group at most 50 items. An item name has at most 100 characters, and a model at most 10 calculation groups. Item names that differ only in letter case count as the same name. A column in an item must exist in the model and be a date column. A relationship cannot touch a calculation group table.

What the reference (src/finkit/calcview.py) states, on a series of whole numbers keyed by month (YYYY-MM), where a missing month is blank. It reads `DimDate[date]` only and refuses an item that names another column.

- Current: the value of the month.
- Year to date: the sum of the values from January of the year to the month; blank when there are none.
- A shift (prior year or `DATEADD`): the value of the month that many months away; blank when missing.
- `DIVIDE(T - T, T)` and `DIVIDE(T, T)`: blank when the divisor is blank or zero, and blank when the numerator is blank; a difference with one blank side counts that side as zero. The result is an exact fraction.

Tests: tests/test_calcgroup.py, tests/test_tmdlread_calc.py, tests/test_contract_calc.py and tests/test_calcview.py.

## Field parameters

Status: built as text and checked in Python. The field parameter has not been run on an engine (docs/limits.md, "Field parameters were not run on an engine").

The table MetricSelector is a calculated table with three columns. The rows, in file order:

| Label | Measure | Order | Python reference |
| --- | --- | --- | --- |
| Actual | `DimStatementLine[Actual]` | 0 | stored in the reference output |
| Budget | `DimStatementLine[Budget]` | 1 | stored in the reference output |
| Variance percent | `DimStatementLine[Variance Percent]` | 2 | stored in the reference output |
| Prior year | `DimStatementLine[Prior Year]` | 3 | derived from the reference output |

| Column | Source | Sort by | Settings |
| --- | --- | --- | --- |
| MetricSelector | `[Value1]` | MetricSelector Order | visible, groups by MetricSelector Fields |
| MetricSelector Fields | `[Value2]` | MetricSelector Order | hidden, `ParameterMetadata` version 3 and kind 2 |
| MetricSelector Order | `[Value3]` | none | hidden, format string 0, summarizeBy sum |

The grammar (src/finkit/fieldparam.py): the partition text is a line `{`, one line for each row and a line `}`. A row is four spaces and `("Label", NAMEOF('Table'[Measure]), N)`, with a comma after every row but the last. The table and measure names in `NAMEOF` are printable ASCII. A label is ASCII letters, digits and single spaces, starts with a letter and has at most 60 characters. N is a whole number from 0 to 999 with no leading zero. A row line has at most 400 characters, a table at most 50 rows and a model at most 10 field parameter tables. Labels, order numbers and measures must not repeat. Each target must be a measure of the model in the named table, with names compared without letter case. No relationship and no role filter may touch the table.

What the reference (src/finkit/fieldview.py) states for a field parameter, a label and a reference output (a golden file or the folder of `finkit reference`):

- The label, written exactly as in the row, resolves to one table and measure of the model.
- A series keyed by (key, period), as in "Query files and compare". Statement amounts, budget values, cash flow and aging are stored in the reference output. YTD, Prior Year, Balance Check and Cash Tie Check are derived from it the way `finkit compare` derives them, with the fiscal start month you pass.
- A measure that `finkit compare` has no expected values for, such as a hidden helper, has no series, and the answer says: the Python reference has no value for this measure.
- When the identity behind Balance Check or Cash Tie Check is SKIP, that measure has an empty series: it is still reported as derived from the reference output, with no values.

Tests: tests/test_fieldparam.py, tests/test_tmdlread_fields.py, tests/test_contract_fields.py and tests/test_fieldview.py.

## Report

Status: one report in PBIR text with three pages, a strict reader, contract lines and a Python view of its visuals is built. It was not opened in Power BI Desktop or the service (docs/limits.md, "The report was not opened in Power BI"). Reasons: docs/adr/0017-report-pages-as-checked-text.md.

The file model/FinKit.SemanticModel/definition.pbism sits beside definition/ and holds the schema address and the version 4.0. The folder model/FinKit.Report holds definition.pbir, NOTICE.txt and definition/ with version.json, report.json, pages/pages.json, one folder for each page with page.json, and one folder for each visual with visual.json. definition.pbir points to `../FinKit.SemanticModel`.

| Page | Visual | Type | Fields |
| --- | --- | --- | --- |
| statements | periodSlicer | slicer | DimDate[period] |
| statements | amounts | tableEx | DimStatementLine[label], DimStatementLine[Statement Amount] |
| statements | budget | tableEx | DimStatementLine[label], DimStatementLine[Actual], DimStatementLine[Budget], DimStatementLine[Variance], DimStatementLine[Variance Percent] |
| aging | receivables | tableEx | DimCustomer[customer_name], FactAROpen[AR Current], FactAROpen[AR 1 to 30], FactAROpen[AR 31 to 60], FactAROpen[AR 61 to 90], FactAROpen[AR Over 90] |
| aging | payables | tableEx | DimVendor[vendor_name], FactAPOpen[AP Current], FactAPOpen[AP 1 to 30], FactAPOpen[AP 31 to 60], FactAPOpen[AP 61 to 90], FactAPOpen[AP Over 90] |
| lineDetail | trend | clusteredColumnChart | DimDate[period], DimStatementLine[Statement Amount] |
| lineDetail | history | tableEx | DimDate[period], DimStatementLine[Statement Amount], DimStatementLine[YTD], DimStatementLine[Prior Year] |

The page lineDetail is a drillthrough page on DimStatementLine[label], hidden in view mode.

The reader (src/finkit/pbirread.py) accepts these forms only. It refuses:

- A file or folder it does not expect, in any letter case (a .DS_Store file that macOS Finder writes counts, in the report folder and under definition/ in the model folder, so delete it before the check), a symbolic link, a file that is not a regular file, a file over 50000 bytes, more than 500000 bytes in total, more than 10 pages and more than 20 visuals on a page.
- A JSON key it does not know or a missing one, a repeated key, a number that is not a whole number where one is expected, and another schema address or version.
- A page or visual name that is not an ASCII letter followed by at most 49 letters, digits or underscores, a folder name that differs from the name, and a page name, visual name (over all pages), page title, filter name, binding name or parameter name that appears twice, without letter case.
- A visual of another type, a visual without a title or alt text, a title over 80 characters or alt text over 250, and a title or alt text that is not printable ASCII or holds a quote or `|`.
- A tab order that does not count from 0 from top to bottom and then left to right, a `z` value that differs from it, visuals that overlap and a visual that leaves the page.
- A table role with more than 20 fields, a chart without exactly one category column or with more than 5 measures, a page with no visual, a `themeCollection` that is not empty, a slicer without exactly one column, a field repeated in one role and a queryRef or nativeQueryRef that appears twice in one visual, without letter case.
- A table, column or measure that the model does not have (names are compared without letter case, as the model reader does), a hidden column or measure, and a field parameter or calculation group table.
- A drillthrough page whose column is used by no visual on a page that is not a drillthrough page, and an active page that is a drillthrough page.
- A definition.pbir path that is not `../` and the name of the checked model folder, and a model folder name that is not 1 to 81 ASCII letters, digits, underscores or hyphens (starting with a letter or digit) followed by `.SemanticModel`, a report folder that is not beside that folder (both paths are resolved through links first), and a definition.pbism that is missing or has another key, schema address or version.

The report is checked only with `--contract` or `--report`. With neither option, `finkit check` prints `report: not checked`. With `--contract`, it reads the folder that has the same name as the model folder with `.Report` in place of `.SemanticModel`; `--report DIR` names another folder. contract/report.json must match: one line for the definition, the active page, the semantic model file, each page, each visual, each alt text and each field. `python scripts/make_contract.py` writes it. The check fails when contract/report.json is there and the report folder is not. When neither the folder nor the file is there, or the model folder name has another ending and the contract has no report.json, it prints `report: not checked`. At most 100 difference lines are printed, then the number of the rest; a long line is cut and still says that the report was not opened.

`python -m finkit.reportview tests/golden/seed-42.json` lists each visual with its fields. For a measure it prints the whole series of the reference output, stored or derived as for the field parameter, not filtered the way the visual filters. For a column it prints no values. It makes the same definition.pbir and definition.pbism checks as `finkit check` and ends with the disclaimer.

Tests: tests/test_pbirread.py, tests/test_pbircontract.py, tests/test_reportview.py and tests/test_docs_report.py.

## reference

    finkit reference SOURCE --map statement_map.csv --layout layout.csv --bridge bridge.csv [--column-map cm.json] [--as-of YYYY-MM-DD] --out OUTDIR [--force] [--engine python|sql]

It reads the same source folder as `build-data`, computes everything with plain Python integers (default) or with DuckDB SQL (`--engine sql`; both give the same seven files, checked by `diff -r` in the README quick start and by tests/test_sqlref_agreement.py) and writes seven files and NOTICE.txt to OUTDIR (the line `reference: wrote 8 files` counts NOTICE.txt), with the same safe write approach as `build-data` (hidden staging folder, no symbolic links, no overwrite without `--force`).

- `statements.csv`: statement, line_id, label, period, amount_cents
- `cash_flow.csv`: period, net_income_cents, non_cash_cents, operating_wc_cents, investing_cents, financing_cents, net_change_cents
- `aging_ar.csv` and `aging_ap.csv`: scope, party_id, current_cents, d1_30_cents, d31_60_cents, d61_90_cents, over_90_cents, total_cents. One PARTY row per party with an open amount, then one TOTAL row with an empty party_id.
- `budget_vs_actual.csv`: period, line_id, label, actual_cents, budget_cents, variance_cents, variance_bp. variance_bp is empty when the budget is 0.
- `identities.csv`: name, status, detail
- `as_of.csv`: as_of, last_posting_date. One row: the as-of date the aging used, and the last posting date of the journal (empty without journal lines). `finkit compare` needs both to be equal, because the aging measures take the last posting date as their as-of date.

It prints one PASS, FAIL or SKIP line per identity and exits with status 1 if any identity fails. A SKIP line means there was nothing to check, and the reason follows on the same line (no journal lines, no periods, no account with role CASH, no invoices up to the as-of date, no invoices and no postings to the control account, or none of the four total lines is in the layout). A SKIP does not change the exit status, so an empty ledger with an as-of date exits with 0 and prints only SKIP lines. In identities.csv the column status holds PASS, FAIL or SKIP. The files are written in that case too. On a bad input it prints one `Error:` line and exits with status 1. The cells of text columns (labels, names) are written as they are, see the spreadsheet note under build-data.

Check it on synthetic data:

    synthbiz generate --seed 42 --months 12 --budget-and-cash-flow --out sample
    finkit reference sample --map mapping/statement_map.csv --layout mapping/layout.csv --bridge mapping/bridge.csv --out reference-out

## Sign conventions

- Natural sign: an account whose normal_balance is DEBIT counts debit minus credit. A CREDIT account counts credit minus debit. A statement line is the sum of its accounts. Revenue, expenses, assets, liabilities and equity are all positive in their normal direction. A contra account (accumulated depreciation sits under assets with a credit normal balance) is positive too, so the bridge subtracts it with sign -1. docs/adr/0006-natural-sign-and-cumulative-balance.md has the options.
- P&L lines are the activity of each period. Balance sheet lines are the cumulative balance at the end of each period. An edge from a PL child to a BS parent adds the running total of the child, so CURRENT_EARNINGS is the net income to date. No closing entries are assumed.
- Periods are the sorted periods that appear in the journal. A month with no postings is not listed and is not filled. The running total carries over it. Budget against actual lists the periods of the journal and of the budget lines together.
- Cash flow, indirect method, per period: net income (from account types REVENUE and EXPENSE), then the cash effect of every other mapped account by its cf_class: NON_CASH, OPERATING_WC, INVESTING and FINANCING. The cash effect of a balance sheet account is minus its debit minus credit activity. CASH accounts are not a section, they are the check: the net change must equal the change in cash.
- budget_lines use the natural sign of the P&L line, as the actual does: revenue and expense budgets are both positive. Check: synthbiz 0.3.0 (the commit pinned in pyproject.toml) writes them that way, and `pytest --no-cov tests/test_synthbiz_reference.py` fails if a revenue or expense budget is negative. A budget row on an account that the map sends to BS is ignored. The layout adds budget subtotals the same way as actual subtotals.
- variance = actual minus budget. variance_bp = variance divided by the absolute budget, in basis points (1 percent is 100), as an integer, rounded half away from zero. It is empty when the budget is 0.
- Aging: days past due = as-of date minus due date. CURRENT is 0 or fewer days, D1_30 is 1 to 30, D31_60 is 31 to 60, D61_90 is 61 to 90, OVER_90 is 91 or more. The open amount per invoice follows the rules of build-data: settlements dated after the as-of date are ignored and invoices dated after it are left out. An invoice with an open amount of 0 is not listed. A credit note (negative amount) and an overpayment give a negative open amount in the bucket of their due date.

## Identities

`finkit reference` checks these and prints one line each:

- journal entries balance: debit minus credit is 0 for every je_id.
- assets equal liabilities plus equity plus current earnings: for every period, from the account types, without the layout.
- layout totals equal the account type totals: only for the lines TOTAL_ASSETS, TOTAL_LIABILITIES, TOTAL_EQUITY and TOTAL_LIABILITIES_AND_EQUITY that exist in your layout. Any other line is not checked against the ledger. When none of the four exists the result is SKIP.
- cash flow equals the change in cash: net change against the movement of the accounts with role CASH, every period.
- aging buckets equal open receivables: the bucket total against the sum of invoices less receipts at the as-of date.
- aging buckets equal open payables: the same for payables. These two aging checks prove that the buckets lose no cents against a second computation of the open total (billed less settled, written without the per invoice code of the aging). They do not prove that the settlement rule is right.
- open receivables equal the control account: the subledger against the AR_CONTROL accounts, with postings up to the as-of date.
- open payables equal the control account: the same for AP_CONTROL.

All of them hold on the synthbiz 0.3.0 samples for seeds 42, 101 and 102 (tests/test_synthbiz_reference.py). The identity "net income equals the change in retained earnings after close" is not built. The reference assumes the journal has no closing entries, so current earnings are cumulative net income.

## Mapping a real export

This is the path from a general ledger export to the model files. The example is synthetic: five accounts and five journal entries over two months, with headers that differ from the model names. tests/test_mapping_example.py takes every file below out of this page, runs `finkit build-data` and `finkit reference` on it and compares the result with the output printed here.

Steps.

1. Export two tables from your ledger system: the chart of accounts and the journal lines (one row per debit or credit line). Optional tables are listed under "Source tables".
2. Save each as UTF-8 CSV named `chart_of_accounts.csv` and `journal_lines.csv`, one folder. The file names are fixed.
3. Fix the values the loader needs. Amounts are integer cents: 1234.56 becomes 123456. There is no dollar mode, and a cell such as `1234.56` is an error. Dates are YYYY-MM-DD. If your export has one signed amount column, split it into a debit column and a credit column: a positive amount goes to debit, the absolute value of a negative amount goes to credit. Each journal entry must have the same id on all its lines and its debits must equal its credits.
4. Write the column map for the headers that differ. List only those. The loader needs all five chart columns (account_id, account_name, account_type, normal_balance and role); a source with no role column needs an empty one added. account_type must be one of ASSET, LIABILITY, EQUITY, REVENUE, EXPENSE and normal_balance one of DEBIT or CREDIT, so a source that uses other words needs them changed first.
5. Write the statement map: one row per account. Choose the statement (PL for REVENUE and EXPENSE accounts, BS for the others), a line_id of your own, and for BS rows a cf_class from the list below. This is your judgment, and the tool does not check it against account_type (see "Known limits of the data path").
6. Write layout.csv and bridge.csv for your lines, or start from mapping/layout.csv and mapping/bridge.csv if your chart is close to the synthbiz one. Every leaf line needs at least one account in the map, otherwise the layout is refused.
7. Run `finkit build-data` to write the model files, and `finkit reference` to read the result as text. Fix the errors one at a time: each names the file, the line and the column, and with a column map the column is your own header.
8. Read the identity lines. PASS means the check held on your data. SKIP means there was nothing to check, for example no invoices. FAIL means a mapping or data problem, and the detail on the line names the period or entry.

Choosing cf_class for a balance sheet account:

| cf_class | Use it for |
| --- | --- |
| CASH | the accounts that hold cash, the same accounts that have role CASH in the chart |
| OPERATING_WC | receivables, payables, accruals, prepaid items, inventory |
| NON_CASH | accumulated depreciation and other accounts that move without cash |
| INVESTING | equipment and other long term assets |
| FINANCING | loans and equity accounts |

Worked example. The source folder holds two files.

```example chart_of_accounts.csv
Account No,Account Name,Account Type,Normal Side,Role
1000,Bank,ASSET,DEBIT,CASH
1100,Trade receivables,ASSET,DEBIT,
3000,Owner equity,EQUITY,CREDIT,
4000,Sales,REVENUE,CREDIT,
6100,Rent,EXPENSE,DEBIT,
```

```example journal_lines.csv
Line No,Entry No,Date,Account No,Debit,Credit
1,JE1,2025-01-02,1000,100000,
2,JE1,2025-01-02,3000,,100000
3,JE2,2025-01-15,1100,50000,
4,JE2,2025-01-15,4000,,50000
5,JE3,2025-01-20,6100,20000,
6,JE3,2025-01-20,1000,,20000
7,JE4,2025-02-03,1000,30000,
8,JE4,2025-02-03,1100,,30000
9,JE5,2025-02-10,1100,40000,
10,JE5,2025-02-10,4000,,40000
```

The column map, cm.json:

```example cm.json
{
  "chart_of_accounts": {
    "account_id": "Account No",
    "account_name": "Account Name",
    "account_type": "Account Type",
    "normal_balance": "Normal Side",
    "role": "Role"
  },
  "journal_lines": {
    "line_id": "Line No",
    "je_id": "Entry No",
    "posting_date": "Date",
    "account_id": "Account No",
    "debit_cents": "Debit",
    "credit_cents": "Credit"
  }
}
```

The statement map, map.csv. Sales and rent go to the P&L. Bank is cash, receivables are working capital and owner equity is financing:

```example map.csv
account_id,statement,line_id,cf_class
1000,BS,CASH,CASH
1100,BS,ACCOUNTS_RECEIVABLE,OPERATING_WC
3000,BS,OWNER_EQUITY,FINANCING
4000,PL,REVENUE,
6100,PL,OPERATING_EXPENSE,
```

The layout and the bridge. Net income is revenue less operating expense. Total assets is cash plus receivables. Total equity is owner equity plus current earnings, and current earnings is the running total of net income:

```example layout.csv
line_id,statement,label,order
REVENUE,PL,Revenue,10
OPERATING_EXPENSE,PL,Operating expense,20
NET_INCOME,PL,Net income,30
CASH,BS,Cash,10
ACCOUNTS_RECEIVABLE,BS,Accounts receivable,20
TOTAL_ASSETS,BS,Total assets,30
OWNER_EQUITY,BS,Owner equity,40
CURRENT_EARNINGS,BS,Current earnings,50
TOTAL_EQUITY,BS,Total equity,60
```

```example bridge.csv
parent_id,child_id,sign
NET_INCOME,REVENUE,1
NET_INCOME,OPERATING_EXPENSE,-1
TOTAL_ASSETS,CASH,1
TOTAL_ASSETS,ACCOUNTS_RECEIVABLE,1
CURRENT_EARNINGS,NET_INCOME,1
TOTAL_EQUITY,OWNER_EQUITY,1
TOTAL_EQUITY,CURRENT_EARNINGS,1
```

Run it:

    finkit build-data src --map map.csv --column-map cm.json --layout layout.csv --bridge bridge.csv --out model-data
    finkit reference src --map map.csv --column-map cm.json --layout layout.csv --bridge bridge.csv --out reference-out

The reference prints four PASS lines (entries balance, assets equal liabilities plus equity plus current earnings, layout totals, cash flow) and four SKIP lines (no invoices). statements.csv is this:

```example expected_statements.csv
statement,line_id,label,period,amount_cents
PL,REVENUE,Revenue,2025-01,50000
PL,REVENUE,Revenue,2025-02,40000
PL,OPERATING_EXPENSE,Operating expense,2025-01,20000
PL,OPERATING_EXPENSE,Operating expense,2025-02,0
PL,NET_INCOME,Net income,2025-01,30000
PL,NET_INCOME,Net income,2025-02,40000
BS,CASH,Cash,2025-01,80000
BS,CASH,Cash,2025-02,110000
BS,ACCOUNTS_RECEIVABLE,Accounts receivable,2025-01,50000
BS,ACCOUNTS_RECEIVABLE,Accounts receivable,2025-02,60000
BS,TOTAL_ASSETS,Total assets,2025-01,130000
BS,TOTAL_ASSETS,Total assets,2025-02,170000
BS,OWNER_EQUITY,Owner equity,2025-01,100000
BS,OWNER_EQUITY,Owner equity,2025-02,100000
BS,CURRENT_EARNINGS,Current earnings,2025-01,30000
BS,CURRENT_EARNINGS,Current earnings,2025-02,70000
BS,TOTAL_EQUITY,Total equity,2025-01,130000
BS,TOTAL_EQUITY,Total equity,2025-02,170000
```

Read it by hand to see why. January: sales 50000 less rent 20000 is net income 30000. Cash is 100000 in less 20000 out, 80000. Receivables are 50000. Assets are 130000, and equity is 100000 plus 30000. February: sales 40000, no rent, net income 40000. Cash is 80000 plus 30000 collected, 110000. Receivables are 50000 less 30000 plus 40000, 60000. Assets are 170000, and equity is 100000 plus 70000. The test holds these sums as literals and does not read them from the output.

Common mistakes, each with a test in tests/test_mapping_example.py: an amount with a decimal point, an account in the journal that is missing from the chart, and an account in the chart that has no row in the map.

## Known limits of the data path

- FactGL and FactBudget are not filtered by the as-of date. Only the open amounts, the aging and the control account check use it.
- The statement map is not checked against the account type. An account of type ASSET that the map sends to PL is left out of net income and of the cash flow sections, and the cash flow identity fails when that account has activity.
- A settlement dated before its invoice is counted.
- An invoice dated after the default as-of date (the last posting date) is dropped.
- A map for a missing optional table is ignored.
- A budget period 0000-01 is accepted. The period only has to look like YYYY-MM.

Each of these six has a test in tests/test_carry_over.py.

The reference is a check on your ledger. It is decision support only. It does not say the statements are right for your business.
