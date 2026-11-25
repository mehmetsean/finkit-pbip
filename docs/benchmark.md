# Benchmark

All numbers on this page are printed by `python scripts/reproduce_readme.py OUT_DIR --check`, which also compares them with this page and with the README. The check covers the tables, the machine line, the counts in the method sentence, the ratio sentence, and three claims derived from the stored results: 5 mutants in each of 9 classes, pure Python faster than DuckDB at every size with a growing ratio, and DuckDB runs of 5, 5 and 1. The data is synthetic (synthbiz seed 42, 12 months). Decision support only. Not legal, tax, accounting or assurance advice.

## Mutation suite

The pipeline caught 45 of 45 planted defects and the baseline caught 10 of 45.

Method. `benchmarks/mutations.py` applies 45 planted defects, 5 in each of 9 classes. Each defect is one exact text replacement on a copy of the model folder or of the mapping folder (src/finkit/mutants.py). A patch stops with an error if its text is not found exactly once, so a mutant cannot turn into a no-op after the model changes. Each mutant then runs through the layers in order and the first layer that reports a problem is recorded.

- files: `finkit check` without a contract (BOM, binary files, links, folder layout).
- parse: the strict Python TMDL reader in src/finkit/tmdlread.py. This benchmark did not run the Microsoft serializer round trip, which needs Docker (scripts/tmdl_check_docker.sh). The strict reader is a local stand-in and says nothing about what the serializer accepts.
- contract: the model contract and the DAX snapshot (`finkit check --contract`).
- numbers: the Python reference on the changed mapping files, compared with tests/golden/seed-42.json and the accounting identities. Only the map and bridge classes run this layer. A model mutant has no numbers layer, because no DAX engine is run.

Baseline B is files plus parse. The pipeline is all four layers. The hygiene step is manual (docs/adr/0010-best-practice-rules-manual.md) and cannot be automated here, so it is in neither setup. The choice of 45 and the classes is in docs/adr/0011-mutation-benchmark.md.

| Class | Mutants | Baseline B | Pipeline | Layer that caught them |
| --- | --- | --- | --- | --- |
| syntax error | 5 | 5 | 5 | parse 5 |
| BOM | 5 | 5 | 5 | files 5 |
| relationship direction or cardinality | 5 | 0 | 5 | contract 5 |
| missing relationship | 5 | 0 | 5 | contract 5 |
| account mapped to the wrong line | 5 | 0 | 5 | numbers 5 |
| sign flip in the bridge | 5 | 0 | 5 | numbers 5 |
| aging bucket boundary | 5 | 0 | 5 | contract 5 |
| renamed or deleted measure | 5 | 0 | 5 | contract 5 |
| changed DAX expression | 5 | 0 | 5 | contract 5 |
| all | 45 | 10 | 45 | |

Reading the table.

- Baseline B catches the syntax error and BOM classes and nothing else. The relationship, measure, aging and DAX classes are well formed text, so only the contract sees them.
- The five changed DAX expressions and the five aging boundary changes are caught by the snapshot gate as "changed, not verified". That says the text changed. It does not say the new expression is wrong, and a correct change fails the same way until the snapshot changes. No DAX was run on an engine.
- The five account mapping mutants pass every accounting identity. Only the comparison with the golden file catches them. The five bridge sign flips fail the identity "layout totals equal the account type totals". The five direction or cardinality mutants and the five missing relationship mutants both fail the contract, and their messages differ. A missing relationship gives one message, "in the contract, not in the model". A direction or cardinality change gives that message and a second one, "in the model, not in the contract", with the changed relationship. `python benchmarks/mutations.py OUT.json` prints the start of the messages for each mutant, and the stored results file holds them in full.

## Timing

Reference run time for n journal lines, median of the runs in the table (the size column is the exact line count). The ledger is the synthbiz seed 42 journal plus balanced generated entries on non-control accounts, made by benchmarks/timing.py with a fixed seed. Python is `finkit.reference.reference`, which does the whole reference. DuckDB is the same work in `finkit.sqlref`, including the load of the rows into an in-memory database. The pandas column is only a groupby of cents by period and account on a DataFrame built from the same rows. It does not compute the statements, cash flow, aging, budget or identities, so it is a lower bound for one step and not a full reference.

| GL lines | Pure Python (s) | DuckDB (s) | DuckDB runs | pandas groupby (s) |
| --- | --- | --- | --- | --- |
| 10,000 | 0.268 | 7.930 | 5 | 0.009 |
| 100,000 | 1.111 | 63.909 | 5 | 0.158 |
| 1,000,000 | 4.875 | 606.886 | 1 | 0.589 |

CPU Apple M4, 10 cores, OS macOS-27.2.1-arm64-arm-64bit-Mach-O, Python 3.13.13, duckdb 2.0.1, pandas 3.1.1. 5 runs for Python and pandas, median. DuckDB threads limited to 2. One minute load average at the start: 32.4.

In this run the pure Python reference took less time than the DuckDB reference at every size, and the gap grew with the number of lines. DuckDB took 30, 58 and 124 times as long as pure Python at 10,000, 100,000 and 1,000,000 lines. The SQL engine loads the rows with `executemany` (src/finkit/sqlref.py, `_insert`). How much of its time is that load was not measured. DuckDB ran once at the largest size because one run took about 10 minutes and five runs would take about 50 minutes on this machine, so that cell is a single measurement, not a median. The SQL engine exists as an independent check of the Python engine (docs/adr/0003-two-references-and-identities.md), not as the fast path.

## Limits

- The DAX was not run on an engine. No mutant of the DAX text was checked for its numbers, and the numbers layer covers only the map and bridge files.
- The parse layer is the strict Python reader, not the Microsoft serializer.
- The defects were planted by the author of the checks. The catch counts show what the checks see for these 45 defects. They are not a rate for defects in real models.
- The model mutants are one change each. Two defects in one file, or a defect that changes a description or a display folder, were not tried. Descriptions and display folders are outside the contract (docs/adr/0004-dax-snapshot-gate.md).
- The timing is one machine, shared with other jobs, with the load shown above. Treat the sizes of the differences, not the exact seconds, as the result. The pandas column is not the same work as the other two. No timing limit is set in the tests.

## Reproduce

    python3 -m venv .venv && . .venv/bin/activate
    pip install -e ".[dev]"
    python scripts/reproduce_readme.py out --check

This runs the 45 mutants and takes the timing from benchmarks/results/timing.json. Add `--timing` to run benchmarks/timing.py again and print the new run; the check still compares this page with the stored timing, because reruns differ by noise and are not compared with it; set `TZ_SCRATCH` to a folder with free space, because the script writes a generated sample there. The timing run is long (see the table). tests/test_mutants.py asserts the catch counts and the layer of each class, and checks that this page and the README contain the stored numbers.
