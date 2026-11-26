# ADR 4: DAX snapshot gate

Status: accepted. Built: contract/dax_snapshot.json, `finkit check --contract` and tests/test_contract.py.

Context: a changed DAX expression cannot be verified on Linux.

Options:
- Ignore expression changes.
- Hash every expression. A change fails CI until the snapshot and the expected values change in the same change, and the result is labeled "changed, not verified" until an engine run confirms it.

Decision: the second option.

Consequences: the snapshot stores one SHA-256 for each measure expression, after each run of white space is cut to a single space. A changed expression, a renamed measure or a new measure fails the check until the matching contract files change in the same change, and the failure line says that the expression is not verified on an engine. The gate only shows that an expression changed. It does not run it. A white space change inside a text literal in an expression is not seen. Descriptions and display folders on measures and columns are outside the contract and the snapshot: a change there is neither seen nor blocked. The reader refuses any line it does not know, so text cannot be added after a measure header without the check failing. The snapshot also stores one SHA-256 for each role filter, under the same gate (docs/adr/0013-role-filters-as-checked-text.md), and one for each calculation item, format string and field parameter row (docs/adr/0015-calculation-groups-as-checked-text.md, docs/adr/0016-field-parameters-as-checked-text.md). Run `python scripts/make_contract.py` after a change on purpose and read the diff.
