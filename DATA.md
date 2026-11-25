# Data

Synthetic data only. No real company data is in this repo.

- Every generated ledger comes from synthbiz, a sample generator that is a development dependency. It is pinned in pyproject.toml to commit 5ce1ee1e0b555e52c168f271303bb99308a3eaa7 (version 0.3.0). Its package metadata gives the license as LicenseRef-Proprietary, all rights reserved by its author. Checks: `grep -n synthbiz pyproject.toml` shows the pinned commit, and `python -c "from importlib.metadata import metadata, version; print(version('synthbiz'), metadata('synthbiz')['License-Expression'])"` prints `0.3.0 LicenseRef-Proprietary`.
- tests/golden/seed-42.json, seed-101.json and seed-102.json are the stored reference output for synthbiz seeds 42, 101 and 102 (12 months). `python scripts/make_golden.py` writes them, and tests/test_golden.py checks that.
- benchmarks/results/ holds the stored results of the mutation suite and the timing runs, made on the seed 42 ledger (docs/benchmark.md).
- mapping/statement_map.csv, mapping/layout.csv and mapping/bridge.csv are mapping files written for the synthbiz 0.3.0 chart of accounts. They hold account ids and line names, no ledger rows.
- The other ledgers are a few rows written by hand in the tests and in docs/mapping.md.
- The ledgers themselves are generated at test time and are not committed. Check: `git ls-files '*.csv'` lists only the three mapping files.

## License

All rights reserved. You may view the code and run it to evaluate it. Commercial use needs a paid license from Mehmet Tuzunkan: https://www.linkedin.com/in/mstuzunkan

This covers the stored output and the mapping files above. synthbiz keeps its own license (THIRD_PARTY_NOTICES.md).
