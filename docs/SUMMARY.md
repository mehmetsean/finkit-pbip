# finkit-pbip in two minutes

## What it is

A finance semantic model for Power BI kept as plain text (TMDL for the model, PBIR for the report), with two independent references in Python and DuckDB SQL that compute the numbers the model is expected to give. Everything runs on synthetic ledgers.

## Why it matters

A Power BI model saved as text can parse cleanly and still be wrong: a measure can drift, a relationship can point the wrong way, a balance sheet can stop balancing. The project shows how far such a model can be checked in a normal code review and CI pipeline without opening Power BI.

## What is in it

- `model/FinKit.SemanticModel`: eleven data tables, 24 DAX measures, three security roles, a calculation group, a field parameter and Power Query M partitions, all as TMDL text.
- `model/FinKit.Report`: a three page report as PBIR text.
- `src/finkit`: the CSV loader, `finkit build-data`, the Python reference (statements, cash flow, aging, budget against actual, accounting identities), the DuckDB reference, strict readers for the model and report text, the model contract and `finkit compare`.
- `contract/`: a pinned snapshot of every table, column, relationship and DAX expression.
- `benchmarks/`: 45 planted defects in 9 classes, used to measure which check layer catches what.
- `finkit site`: a static site that shows the reference numbers with links to each measure.

## How to run it

    python3 -m venv .venv && . .venv/bin/activate
    pip install -e ".[dev]"
    pytest
    finkit check model/FinKit.SemanticModel --contract contract

## What was checked

- CI runs ruff, mypy in strict mode, pytest with a 90 percent branch coverage gate, `finkit site`, `finkit check` with the contract, and the TMDL round trip through the Microsoft serializer. In the main run on 2026-12-06, 2459 tests passed and the round trip printed `tmdl: PASS`.
- The Python and DuckDB references are compared on generated ledgers and against stored golden files for three synthbiz seeds.
- The stored benchmark: the full pipeline caught 45 of 45 planted defects, file checks and parsing alone caught 10 of 45. Check: `python scripts/reproduce_readme.py out --check`.

## Limits

- No DAX, M or role filter has been run on a Power BI engine, and the report was never opened in Power BI Desktop.
- The planted defects were written by the author of the checks, so the catch count is not a rate for real models.
- A changed DAX expression is caught as changed, not proven wrong.
- The data is synthetic only. The full list is in docs/limits.md.
