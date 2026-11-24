# Design

Status: the file checks, the TMDL round trip, the typed inputs, the CSV loader, the column map, the statement map and `finkit build-data` are built. The rest is planned, see docs/spec.md.

## Problem
Text-only finance models need checks that cover both syntax and finance meaning.

## Constraints
- All checks are planned to run on a Linux machine with free tools.
- Power BI Desktop and a DAX engine are not available in CI.
- No own TMDL parser or DAX engine.

## Options
See docs/spec.md, "Design options and choice", and docs/adr/.

## Chosen design
Layers, each with its own check: files (built), parse and round trip (built), hygiene, contract, numbers (planned). The Python core is planned to be pure functions over typed frozen dataclasses. File reading and the command line sit outside it.

Built data path: `src/finkit/model.py` holds the typed rows (frozen dataclasses, integer cents, no IO; a test checks that it imports no io, cli, csv or pathlib). `src/finkit/io.py` reads CSV files into those rows with caps and checks, `src/finkit/colmap.py` reads the optional column map, and `src/finkit/build.py` turns rows and the statement map into the model CSV files. `src/finkit/cli.py` only parses arguments and prints one `Error:` line on a ValueError. Options and trade-offs for money are in docs/adr/0005-integer-cents.md. The source columns and checks are listed in docs/mapping.md.

Options for the loader: read with pandas or DuckDB (a runtime dependency, rejected because the spec keeps the runtime to the standard library plus duckdb for the later reference), or the standard `csv` module in strict mode with explicit caps (chosen).

## Complexity
Planned core algorithms and their cost are in docs/spec.md, "Complexity". The built file check reads each file once, so its cost grows with the number of files and bytes. With n rows over all source tables, the loader is designed to read each file once and check keys with hash maps, so its work is designed to grow linearly with n. `build-data` is designed to sort each output table by key and to compute the open amounts in one pass over the settlements and one over the invoices. Neither has been timed or compared with a baseline; no speed claim is made.
