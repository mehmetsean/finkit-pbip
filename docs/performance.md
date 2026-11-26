# Performance notes

These notes are for a reader who knows Power BI. Nothing here was measured on a Power BI engine: no DAX, Power Query or visual of this model has been run. The only timings in the repo are of the Python, DuckDB and pandas reference (docs/benchmark.md), and they say nothing about engine speed. Decision support only. Not legal, tax, accounting or assurance advice. No guarantee of compliance or that the statements are correct for your business. Statements are an analysis of your ledger, not audited, reviewed or compiled financial statements. Synthetic data only.

Facts about Power BI below come from the Microsoft Learn pages linked next to them, read on 2026-11-25. Facts about the model come from its text. `pytest --no-cov tests/test_docs_performance.py tests/test_cardinality.py` builds sentences about modes, relationships, the date table, parameters, unused columns, as-of columns and measure patterns from the model and the code, and fails if this note does not hold them word for word or if a measure list below differs. Not every sentence of this note has such a test.

## Storage mode

As written, every partition is `mode: import`: the eleven data tables load CSV files with Power Query, and the field parameter table MetricSelector is a calculated table. An Import model holds its own compressed copy of the data, is loaded into memory to be queried and is only as current as its last refresh ([semantic model modes](https://learn.microsoft.com/en-us/power-bi/connect-data/service-dataset-modes-understand)). Import is kept here because the source is CSV files and the sample is small (row counts below).

What DirectQuery would change, and what blocks it here:

- The Text/CSV connector lists Import as its only supported capability ([Text/CSV connector](https://learn.microsoft.com/en-us/power-query/connectors/text-csv)). The data would have to move to a source that supports DirectQuery.
- An Import model cannot be switched to DirectQuery as a whole, and transformations have to fold into a native query ([DirectQuery in Power BI](https://learn.microsoft.com/en-us/power-bi/connect-data/desktop-directquery-about)). The partitions would be rebuilt, and fiscal_year, fiscal_month and period_start, which Power Query adds, would have to fold or exist in the source.
- Visuals would query the source at report time, and a query or intermediate step over 1,000,000 rows fails unless a Premium capacity raises the limit (same page).
- MetricSelector would stay an Import table, as calculated tables do ([storage mode comparison](https://learn.microsoft.com/en-us/fabric/fundamentals/direct-lake-overview)).

What Direct Lake would change, and what blocks it here ([Direct Lake overview](https://learn.microsoft.com/en-us/fabric/fundamentals/direct-lake-overview)):

- It reads Delta tables in OneLake and needs a Fabric capacity. This repo writes CSV files and has neither.
- Data preparation moves upstream, so the CSV load steps, the typed columns and the three added columns would be made when the Delta tables are written.
- A refresh copies metadata only (framing). Model table partitions are not available, so partitioning would be done on the Delta tables.
- The page lists calculation groups and field parameters as supported, and row level security in the semantic model too. It also requires matching data types on both ends of a relationship and unique values on the one side. The one side is unique in the sample (table below). None of this was tried.

## Incremental refresh

The candidate is FactGL on posting_date: it holds ledger lines with a date and has the most rows in the sample. These parts are missing:

1. Two date/time parameters named RangeStart and RangeEnd ([overview](https://learn.microsoft.com/en-us/power-bi/connect-data/incremental-refresh-overview)). The model has DataFolder, FiscalStartMonth and ReportDate only.
2. A filter step in the FactGL partition that uses them, with the equals sign on one side only ([configure](https://learn.microsoft.com/en-us/power-bi/connect-data/incremental-refresh-configure)). posting_date is typed as a date, so the comparison with date/time parameters needs a conversion.
3. Query folding. CSV files do not support it ([query folding](https://learn.microsoft.com/en-us/power-query/query-folding-basics)). The overview page says that a pure Import policy without folding may filter locally after reading all rows, which can defeat the purpose. It describes filtering files that are organized by date, while `finkit build-data` writes one FactGL.csv. The source would have to be split by date or moved to a database.
4. The policy itself, set per table in Power BI Desktop and applied by the service after publishing.

One constraint comes from this model. Leaf Balance and Balance Check add all lines up to the last date in the filter, and there are no opening balances. A policy that stores less than the whole journal is therefore expected to change balance sheet amounts. FactAROpen and FactAPOpen are poor candidates by invoice_date: settled_cents and open_cents depend on the as-of date, so a later settlement changes the row of an old invoice.

## Date table and relationships

All eleven relationships are active, many to one and single direction. There is no inactive relationship and no USERELATIONSHIP call, so the model has no role playing date relationship. DimDate (`dataCategory: Time`, key column date) has one relationship from each fact table: FactGL.posting_date, FactBudget.period_start, FactAROpen.invoice_date and FactAPOpen.invoice_date. due_date has no relationship. The aging measures filter it directly.

To report by due date as well, Microsoft's [active and inactive relationship guidance](https://learn.microsoft.com/en-us/power-bi/guidance/relationships-active-inactive) prefers one date table per role over an inactive relationship, and notes that row level security filters do not pass through inactive relationships. That is not built.

## Cardinality

The two tables below come from synthbiz seed 42, 12 months, with budget and cash flow data, run through the `build-data` functions with the shipped mapping. The script adds fiscal_year, fiscal_month and period_start by the rule of the M text at FiscalStartMonth 1; no M engine ran. Check: `python scripts/reproduce_performance.py out --check`, which writes cardinality.md and NOTICE.txt into out and stops if out holds a NOTICE.txt that this tool did not write. TimeCalc and MetricSelector have no CSV and are not counted; each is written with four rows in TMDL.

Reading of the counts: line_id has one value per FactGL row. No measure, query file, role filter, calculation item, field parameter row, relationship or report visual uses FactGL line_id, je_id, period, debit_cents or credit_cents. Removing unused columns is a [data reduction step for Import models](https://learn.microsoft.com/en-us/power-bi/guidance/import-modeling-data-reduction). They are kept, because a report author may want journal detail, and the contract pins them. No size was measured. DimDate runs to the end of the last year that any date in the input reaches, due dates included (tests/test_build_model_files.py).

| Table | Rows | Distinct values per column |
| --- | --- | --- |
| BridgeLeaf | 49 | line_id 21, leaf_id 13, factor 2 |
| BridgeStatementLine | 19 | parent_id 8, child_id 19, sign 2 |
| DimAccount | 16 | account_id 16, account_name 16, account_type 5, normal_balance 2, role 9, statement 2, line_id 13, cf_class 6 |
| DimCustomer | 6 | customer_id 6, customer_name 6 |
| DimDate | 730 | date 730, year 2, quarter 4, month 12, month_name 12, period 24, fiscal_year 2, fiscal_month 12 |
| DimStatementLine | 21 | line_id 21, statement 2, label 21, sort_order 14 |
| DimVendor | 9 | vendor_id 9, vendor_name 9 |
| FactAPOpen | 217 | invoice_id 217, party_id 9, invoice_date 150, due_date 148, amount_cents 152, settled_cents 128, open_cents 29 |
| FactAROpen | 120 | invoice_id 120, party_id 6, invoice_date 95, due_date 101, amount_cents 120, settled_cents 93, open_cents 29 |
| FactBudget | 84 | budget_id 84, period 12, account_id 7, amount_cents 73, period_start 12 |
| FactGL | 1490 | line_id 1490, je_id 745, posting_date 264, period 12, account_id 16, debit_cents 375, credit_cents 375, amount_cents 748 |

| Many side | One side | Many rows | Keys used | One rows | One distinct | Keys with no match |
| --- | --- | --- | --- | --- | --- | --- |
| FactGL.account_id | DimAccount.account_id | 1490 | 16 | 16 | 16 | 0 |
| FactGL.posting_date | DimDate.date | 1490 | 264 | 730 | 730 | 0 |
| FactBudget.account_id | DimAccount.account_id | 84 | 7 | 16 | 16 | 0 |
| FactBudget.period_start | DimDate.date | 84 | 12 | 730 | 730 | 0 |
| FactAROpen.party_id | DimCustomer.customer_id | 120 | 6 | 6 | 6 | 0 |
| FactAROpen.invoice_date | DimDate.date | 120 | 95 | 730 | 730 | 0 |
| FactAPOpen.party_id | DimVendor.vendor_id | 217 | 9 | 9 | 9 | 0 |
| FactAPOpen.invoice_date | DimDate.date | 217 | 150 | 730 | 730 | 0 |
| DimAccount.line_id | DimStatementLine.line_id | 16 | 13 | 21 | 21 | 0 |
| BridgeStatementLine.parent_id | DimStatementLine.line_id | 19 | 8 | 21 | 21 | 0 |
| BridgeLeaf.line_id | DimStatementLine.line_id | 49 | 21 | 21 | 21 | 0 |

## DAX cost points

This is a reading of the measure text. No query plan or duration was seen, so none of these is shown to be slow.

| Pattern in the text | Measures | Why to look at it |
| --- | --- | --- |
| `SUMX` over FactGL with `IF` and `RELATED` | Leaf Activity | An [iterator](https://learn.microsoft.com/en-us/dax/sumx-function-dax) written over the fact table, with a test per row |
| `SUMX` over BridgeLeaf that calls measures | Statement Amount, Budget | A measure used in row context gets [context transition](https://learn.microsoft.com/en-us/dax/calculate-function-dax), here once per bridge row in the filter, and the helpers it calls read the fact tables |
| `TREATAS` from BridgeLeaf to DimAccount | Leaf Activity, Leaf Budget | The measure builds this filter, because the model has no relationship between the two columns |
| All dates up to the last date | Leaf Balance, Balance Check | The range grows with the history; Balance Check repeats it in four `CALCULATE` calls |
| `[As Of Date]`, then a filter on due_date | AP 1 to 30, AP 31 to 60, AP 61 to 90, AP Current, AP Over 90, AR 1 to 30, AR 31 to 60, AR 61 to 90, AR Current, AR Over 90 | One pattern written ten times; a visual with five buckets asks for five measures |
| Adds `+ 0` | AP 1 to 30, AP 31 to 60, AP 61 to 90, AP Current, AP Over 90, AR 1 to 30, AR 31 to 60, AR 61 to 90, AR Current, AR Over 90, Balance Check, Budget, Cash Flow Net Change, Leaf Budget, Statement Amount | Blank becomes zero, so a visual is expected to keep rows that have no data |

The calculation item YoYPercent writes the `SAMEPERIODLASTYEAR` expression twice and holds no variable.

## How to measure on Windows

Not done here. The steps have not been tried on Windows.

1. Install Power BI Desktop, Python and Git.
2. Open Command Prompt. Run `git clone https://github.com/mehmetsean/finkit-pbip`.
3. Run `cd finkit-pbip`. This is the repo folder. Run every command below in it.
4. Run `python -m venv .venv`.
5. Run `.venv\Scripts\activate`.
6. Run `pip install -e ".[dev]"`.
7. Run `mkdir C:\finkit`.
8. Run `synthbiz generate --seed 42 --months 12 --budget-and-cash-flow --out sample`.
9. Run `finkit build-data sample --map mapping/statement_map.csv --layout mapping/layout.csv --bridge mapping/bridge.csv --out C:\finkit\model-data`. This is the committed DataFolder value.
10. In Power BI Desktop, open model\FinKit.Report\definition.pbir. Desktop can [open that file with its model](https://learn.microsoft.com/en-us/power-bi/developer/projects/projects-report). Whether it opens this one is not known.
11. Select Refresh.
12. Select the Optimize ribbon, then [Performance Analyzer](https://learn.microsoft.com/en-us/power-bi/create-reports/performance-analyzer).
13. Select Start recording, then Refresh visuals. Do this on each of the three pages.
14. Select Stop, then Export. The JSON file holds the durations, split into parts such as DAX query, visual display and other.
15. For a slow visual, select Copy query or Run in DAX query view.
16. To run a query file, open [DAX query view](https://learn.microsoft.com/en-us/power-bi/transform-model/dax-query-view), paste the text of queries/statement_amount.dax and select Run.
17. Copy all result rows without the header row and paste them into Notepad. Replace each tab with a comma (copy one tab into the "Find what" box). The columns must be in the order measure, key, period, value, and each value a whole number without thousands separators.
18. Add `measure,key,period,value` as the first line. Save the file as dax-results.csv in the repo folder, with the encoding UTF-8.
19. Run `finkit reference sample --map mapping/statement_map.csv --layout mapping/layout.csv --bridge mapping/bridge.csv --out reference-out`.
20. Run `finkit compare reference-out dax-results.csv --allow-partial`. The option skips the measures you did not run. Look for `compare: PASS` before you trust a timing. If you changed FiscalStartMonth, see docs/mapping.md, "Query files and compare".
21. Write down the Desktop version, the machine and the row counts next to every duration. The sample is small, so repeat with your own larger ledger before you draw a conclusion.
