# Mapping guide

Status: the loader, the column map, the statement map, `finkit build-data`, the layout and bridge files, `finkit reference` (Python and DuckDB engines) and the TMDL tables are built. Decision support only. Not legal, tax, accounting or assurance advice. Account mapping is your judgment.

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

mapping/statement_map.csv is a map for the chart of accounts of synthbiz 0.3.0. It is a starting point for that chart only. Check: `pytest tests/test_synthbiz.py` builds a fresh synthbiz sample with it and fails if any account has no row.

## build-data

    finkit build-data SOURCE --map statement_map.csv [--column-map cm.json] --out OUTDIR [--as-of YYYY-MM-DD] [--force] [--layout layout.csv --bridge bridge.csv]

It writes DimAccount.csv, FactGL.csv, FactBudget.csv, DimCustomer.csv, DimVendor.csv, FactAROpen.csv and FactAPOpen.csv (UTF-8 without BOM, LF line ends). With `--layout` and `--bridge` (both or neither) it also checks the layout against the map like `finkit reference` does, and writes DimDate.csv, DimStatementLine.csv and BridgeStatementLine.csv. Without them the seven files above are written, as before. Rows are sorted by their key, so the order of the source rows does not change the output (tests/test_properties.py).

- DimAccount.csv: the chart joined to the map.
- FactGL.csv: the journal lines with period and amount_cents (debit minus credit).
- DimDate.csv (with `--layout` and `--bridge`): one row per day for every whole calendar year from the first to the last date in the data (journal dates, budget periods, invoice and due dates, settlement dates and the as-of date), with columns date, year, quarter, month, month_name (English) and period (YYYY-MM). It is exact for leap years and century years (tests/test_datedim.py). A span of more than 100 calendar years is an error.
- DimStatementLine.csv: the layout lines with columns line_id, statement, label and sort_order (the order column of layout.csv). BridgeStatementLine.csv: the bridge edges, columns parent_id, child_id and sign. Both are sorted by key.
- FactAROpen.csv and FactAPOpen.csv: one row per invoice with amount_cents, settled_cents and open_cents as of the as-of date. The default as-of date is the last posting date in the journal.
- An existing output folder that is not empty is refused unless you give `--force`. With `--force` only the file names above are replaced and nothing else is touched or deleted.
- All the files are first written to a hidden temporary folder next to the output folder. A new output folder appears in one rename. With `--force` on an existing folder the files are moved in one by one, so a failure in that last step can leave some files new and some old. A failure while writing leaves the old files unchanged (tests/test_build.py).
- The output path must not be a symbolic link (also not a dangling one). With `--force`, every model file name in the output folder must be absent or a regular file, otherwise the command stops before it changes anything (tests/test_build.py).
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
- label: text for the output files.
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

The layout fails for: a duplicate line, an edge with an unknown line, a sign that is not 1 or -1, a duplicate edge, a map account whose line is not in the layout, a line whose statement differs from the statement map, a line that has map accounts and also children, a line with no map account and no children, a PL line with a BS child, and a cycle (the message names the lines on it). Every message names the line. Each one has a test in tests/test_layout.py, and the file errors are in tests/test_layout_files.py.

mapping/layout.csv and mapping/bridge.csv are defaults for the synthbiz 0.3.0 chart: REVENUE to NET_INCOME on the P&L, and TOTAL_ASSETS, TOTAL_LIABILITIES, CURRENT_EARNINGS, TOTAL_EQUITY and TOTAL_LIABILITIES_AND_EQUITY on the balance sheet. They fit that chart only.

## Model tables

The TMDL model in model/FinKit.SemanticModel/definition has one table file per CSV file that `finkit build-data --layout ... --bridge ...` writes, with the same names (FactGL, DimAccount, DimDate, DimStatementLine, BridgeStatementLine, FactBudget, FactAROpen, FactAPOpen, DimCustomer, DimVendor). Each partition is a Power Query step list: read the CSV from `DataFolder & "\<Table>.csv"`, promote the header row, then set a type for every CSV column (text, whole number for cents and counts, date for dates) with the en-US culture.

Parameters (expressions.tmdl):

- DataFolder: the folder that holds the ten CSV files, as a Windows style path without a trailing backslash. The committed value C:\finkit\model-data is a placeholder. Change it before you refresh.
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

The due dates and BridgeStatementLine.child_id have no relationship yet. The model has no measures. tests/test_model_tmdl.py reads the TMDL text and checks, on a synthbiz sample, that every column and its type match the CSV header, that each one side column is unique and has no blanks, and that every many side value has a match. It also checks that no table pair has more than one filter path (following the filter direction from the one side to the many side), that no many side key column has a blank, and that the DimDate fiscal formula and the FactBudget.period_start formula have the text given in the tests. tests/test_fiscal_model.py mirrors the fiscal formula in Python and checks the worked example above. Not checked: that Power BI loads the files and that the Power Query code for the added columns gives the values above, because no engine runs here.

## reference

    finkit reference SOURCE --map statement_map.csv --layout layout.csv --bridge bridge.csv [--column-map cm.json] [--as-of YYYY-MM-DD] --out OUTDIR [--force] [--engine python|sql]

It reads the same source folder as `build-data`, computes everything with plain Python integers (default) or with DuckDB SQL (`--engine sql`; both give the same six files, checked by `diff -r` in the README quick start and by tests/test_sqlref_agreement.py) and writes six files to OUTDIR, with the same safe write approach as `build-data` (hidden staging folder, no symbolic links, no overwrite without `--force`).

- `statements.csv`: statement, line_id, label, period, amount_cents
- `cash_flow.csv`: period, net_income_cents, non_cash_cents, operating_wc_cents, investing_cents, financing_cents, net_change_cents
- `aging_ar.csv` and `aging_ap.csv`: scope, party_id, current_cents, d1_30_cents, d31_60_cents, d61_90_cents, over_90_cents, total_cents. One PARTY row per party with an open amount, then one TOTAL row with an empty party_id.
- `budget_vs_actual.csv`: period, line_id, label, actual_cents, budget_cents, variance_cents, variance_bp. variance_bp is empty when the budget is 0.
- `identities.csv`: name, status, detail

It prints one PASS, FAIL or SKIP line per identity and exits with status 1 if any identity fails. A SKIP line means there was nothing to check, and the reason follows on the same line (no journal lines, no periods, no account with role CASH, no invoices up to the as-of date, no invoices and no postings to the control account, or none of the four total lines is in the layout). A SKIP does not change the exit status, so an empty ledger with an as-of date exits with 0 and prints only SKIP lines. In identities.csv the column status holds PASS, FAIL or SKIP. The files are written in that case too. On a bad input it prints one `Error:` line and exits with status 1. The cells of text columns (labels, names) are written as they are, see the spreadsheet note under build-data.

Check it on synthetic data:

    synthbiz generate --seed 42 --months 12 --budget-and-cash-flow --out sample
    finkit reference sample --map mapping/statement_map.csv --layout mapping/layout.csv --bridge mapping/bridge.csv --out reference-out

## Sign conventions

- Natural sign: an account whose normal_balance is DEBIT counts debit minus credit. A CREDIT account counts credit minus debit. A statement line is the sum of its accounts. Revenue, expenses, assets, liabilities and equity are all positive in their normal direction. A contra account (accumulated depreciation sits under assets with a credit normal balance) is positive too, so the bridge subtracts it with sign -1. docs/adr/0006-natural-sign-and-cumulative-balance.md has the options.
- P&L lines are the activity of each period. Balance sheet lines are the cumulative balance at the end of each period. An edge from a PL child to a BS parent adds the running total of the child, so CURRENT_EARNINGS is the net income to date. No closing entries are assumed.
- Periods are the sorted periods that appear in the journal. A month with no postings is not listed and is not filled. The running total carries over it. Budget against actual lists the periods of the journal and of the budget lines together.
- Cash flow, indirect method, per period: net income (from account types REVENUE and EXPENSE), then the cash effect of every other mapped account by its cf_class: NON_CASH, OPERATING_WC, INVESTING and FINANCING. The cash effect of a balance sheet account is minus its debit minus credit activity. CASH accounts are not a section, they are the check: the net change must equal the change in cash.
- budget_lines use the natural sign of the P&L line, as the actual does: revenue and expense budgets are both positive. Check: synthbiz 0.3.0 (the commit pinned in pyproject.toml) writes them that way, and `pytest tests/test_synthbiz_reference.py` fails if a revenue or expense budget is negative. A budget row on an account that the map sends to BS is ignored. The layout adds budget subtotals the same way as actual subtotals.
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

## Known limits of the data path

- FactGL and FactBudget are not filtered by the as-of date. Only the open amounts, the aging and the control account check use it.
- The statement map is not checked against the account type. An account of type ASSET that the map sends to PL is left out of net income and of the cash flow sections, and the cash flow identity fails when that account has activity.
- A settlement dated before its invoice is counted.
- An invoice dated after the default as-of date (the last posting date) is dropped.
- A map for a missing optional table is ignored.
- A budget period 0000-01 is accepted. The period only has to look like YYYY-MM.

Each of these six has a test in tests/test_carry_over.py.

The reference is a check on your ledger. It is decision support only. It does not say the statements are right for your business.
