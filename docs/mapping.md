# Mapping guide

Status: the loader, the column map, the statement map and `finkit build-data` are built. The cash flow statement that reads cf_class is planned. Decision support only. Not legal, tax, accounting or assurance advice. Account mapping is your judgment.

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

Every row error names the file, the line and the column, for example `journal_lines.csv: line 4: column account_id: account not found: '9999'`. The loader checks: a duplicate key in any table, a journal line or budget line whose account is not in the chart, an invoice whose customer or vendor is not in its master table, a receipt or payment whose invoice is not found, a negative debit or credit, a wrong date, a wrong integer, a field longer than its cap, a wrong number of fields, a duplicate or missing header, bad UTF-8 and bad CSV quoting. A file-level error (an empty file, a missing header) names the file. Every one of these has a test in tests/test_io.py.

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

    finkit build-data SOURCE --map statement_map.csv [--column-map cm.json] --out OUTDIR [--as-of YYYY-MM-DD] [--force]

It writes DimAccount.csv, FactGL.csv, FactBudget.csv, DimCustomer.csv, DimVendor.csv, FactAROpen.csv and FactAPOpen.csv (UTF-8 without BOM, LF line ends). Rows are sorted by their key, so the order of the source rows does not change the output (tests/test_properties.py).

- DimAccount.csv: the chart joined to the map.
- FactGL.csv: the journal lines with period and amount_cents (debit minus credit).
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
