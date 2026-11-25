# Changelog

## v0.1.0

First version. Everything below was written and checked on synthetic data only. The DAX has not been run on an engine (docs/limits.md).

- Typed CSV loader with integer cents, column map, statement map, layout and bridge files, and `finkit build-data`.
- Python reference and DuckDB SQL reference (`finkit reference`, `--engine sql`): statements, cash flow, aging, budget against actual and accounting identities.
- TMDL model with eleven tables, 24 DAX measures, 20 query files, a model contract with a DAX snapshot, `finkit check` and `finkit compare`.
- Mutation benchmark and timing table (docs/benchmark.md) with `scripts/reproduce_readme.py`.
- `finkit site`: a static site from the stored reference output, with a browser page that runs the Python reference on your own files.
- Mapping guide with a worked example, and a page of limits (docs/mapping.md, docs/limits.md).
- Site writer: the marker file is written and moved first, and a write error without a message is reported cleanly.
