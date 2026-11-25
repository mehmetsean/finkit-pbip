# ADR 4: DAX snapshot gate

Status: accepted. Built: contract/dax_snapshot.json, `finkit check --contract` and tests/test_contract.py.

Context: a changed DAX expression cannot be verified on Linux.

Options:
- Ignore expression changes.
- Hash every expression. A change fails CI until the snapshot and the expected values change in the same change, and the result is labeled "changed, not verified" until an engine run confirms it.

Decision: the second option.

Consequences: the snapshot stores one SHA-256 for each measure expression, after each run of white space is cut to a single space. A changed expression, a renamed measure or a new measure fails the check until contract/dax_snapshot.json changes in the same change, and the failure line says that the expression is not verified on an engine. The gate only shows that an expression changed. It does not run it. A white space change inside a text literal in an expression is not seen. Run `python scripts/make_contract.py` after a change on purpose and read the diff.
