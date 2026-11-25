# finkit-pbip

A finance semantic model written as TMDL text, with a Python reference and checks. Status: version 0.0.1. Built: the file checks, the CSV loader, the column map, the statement map, `finkit build-data`, the layout and bridge files, the Python reference (statements, cash flow, aging, budget against actual and accounting identities) and `finkit reference`. The model tables, the DAX measures, the DuckDB reference and the other layers in docs/spec.md are planned and not built.

## What is built

- Typed inputs and a CSV loader (standard library only): a source folder of CSV files is read into frozen dataclasses with integer cents. Every row error names the file, line and column. See docs/mapping.md.
- A column map: `--column-map map.json` renames source headers to the model columns.
- `mapping/statement_map.csv`: the account to statement map for the synthbiz 0.3.0 chart of accounts.
- `finkit build-data SOURCE --map mapping/statement_map.csv --out OUTDIR`: writes DimAccount.csv, FactGL.csv, FactBudget.csv, DimCustomer.csv, DimVendor.csv, FactAROpen.csv and FactAPOpen.csv.
- `mapping/layout.csv` and `mapping/bridge.csv`: the statement layout (lines and signed subtotals, a graph with no cycles) for the same chart.
- `finkit reference SOURCE --map mapping/statement_map.csv --layout mapping/layout.csv --bridge mapping/bridge.csv --out OUTDIR`: computes P&L and balance sheet lines per period, an indirect cash flow, AR and AP aging, budget against actual and up to eight accounting identities in plain Python integers. It writes statements.csv, cash_flow.csv, aging_ar.csv, aging_ap.csv, budget_vs_actual.csv and identities.csv, prints one PASS, FAIL or SKIP line per identity (SKIP means there was nothing to check) and exits with status 1 if one fails. Sign rules and every output column are in docs/mapping.md.
- `finkit check <model folder>`: file rules for a model folder (UTF-8 without BOM, no PBIX or PBIT files, required files present, no symbolic links, .tmdl files up to 5 MB, and a clear line for every file or folder it cannot read).
- A one-table model in `model/FinKit.SemanticModel` (TMDL).
- `scripts/tmdl_check.sh`: a small .NET program reads the model with the Microsoft TMDL serializer, writes it back and compares the two folders, so a syntax error or formatting drift fails. The script also runs a broken line and a drifted file and fails if either passes.

## Check the results yourself

    python3 -m venv .venv && . .venv/bin/activate
    pip install -e ".[dev]"
    ruff check . && ruff format --check . && mypy --strict src && pytest
    finkit check model/FinKit.SemanticModel
    synthbiz generate --seed 42 --months 12 --budget-and-cash-flow --out sample
    finkit build-data sample --map mapping/statement_map.csv --out model-data
    finkit reference sample --map mapping/statement_map.csv --layout mapping/layout.csv --bridge mapping/bridge.csv --out reference-out

The dev install pulls synthbiz, pinned to a commit (see pyproject.toml and THIRD_PARTY_NOTICES.md), because tests/test_synthbiz.py builds from a real synthbiz sample. The test fails if synthbiz is missing. tests/test_synthbiz_reference.py runs `finkit reference` on synthbiz seeds 42, 101 and 102 and checks the identities and several totals against sums read from the raw CSV files. tests/test_synthbiz.py is the check that `build-data` works on real generator output: it generates a sample, builds it with the shipped map and compares the open amounts with the control account balances. The `synthbiz` command above is installed by the same step.

The TMDL round trip needs the .NET 8 SDK. With Docker running, this runs it on Linux (the image is mcr.microsoft.com/dotnet/sdk:8.0):

    bash scripts/tmdl_check_docker.sh

The image is pinned by digest. The NuGet restore uses the lock file (`--locked-mode`). It prints `tmdl: PASS`. On a machine with .NET 8, run `bash scripts/tmdl_check.sh`. docs/spike.md has the result of the first run, including what was and was not tested.

## Mapping your own export

Put your CSV files in one folder, write a statement map with one row per account, and add a column map if your headers differ:

    {"journal_lines": {"debit_cents": "Debit", "credit_cents": "Credit"}}

    finkit build-data my-export --map my_map.csv --column-map cm.json --out model-data

For the reference, add a layout.csv and a bridge.csv for your own lines (start from mapping/layout.csv and mapping/bridge.csv) and run `finkit reference` with the same source folder. docs/mapping.md lists every table and column and every check.

## Checks run locally

ruff, mypy --strict, pytest with the coverage gate (branch coverage), `finkit check` and the TMDL round trip in Docker. pytest covers the `finkit build-data` and `finkit reference` runs on synthbiz samples through tests/test_synthbiz.py and tests/test_synthbiz_reference.py. The TMDL round trip needs Docker, so run the Docker command above.

## Limits

- The model has one table and one measure. No DAX has been run on a real engine.
- The TMDL check ran on Linux aarch64 in Docker. It has not been run on Linux x64.
- Power BI Desktop was not used.
- The reference computes the numbers in Python only. The model has no DAX that uses them yet, and the DuckDB reference is planned. The identity net income equals the change in retained earnings after close is not built. The reference assumes the journal has no closing entries, so current earnings are cumulative net income.
- Balance sheet lines are cumulative from the first period in the journal, with no opening balances and no closing entries. A month with no postings is not listed.
- The shipped statement map, layout and bridge fit the synthbiz 0.3.0 chart of accounts only. Another chart needs its own map.
- The loader reads whole files into memory and caps the rows and bytes it accepts (see the constants at the top of src/finkit/io.py). Files are opened without following links, only regular files are read, and bytes are counted while reading.

Decision support only. Not legal, tax, accounting or assurance advice. No guarantee of compliance. The output of `finkit reference` is an analysis of your ledger, not audited, reviewed or compiled financial statements. Synthetic data only.

## License

All rights reserved. You may view the code and run it to evaluate it. Commercial use needs a paid license from Mehmet Tuzunkan: https://www.linkedin.com/in/mstuzunkan

Third-party parts keep their own licenses, see THIRD_PARTY_NOTICES.md. Outside code contributions are not accepted. Bug reports by issue are fine.
