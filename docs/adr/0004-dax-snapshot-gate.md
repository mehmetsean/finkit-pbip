# ADR 4: DAX snapshot gate

Status: accepted. Not built yet.

Context: a changed DAX expression cannot be verified on Linux.

Options:
- Ignore expression changes.
- Hash every expression. A change fails CI until the snapshot and the expected values change in the same PR, and the result is labeled "changed, not verified" until an engine run confirms it.

Decision: the second option.

Consequences: a reader is planned to see which numbers were checked by an engine and which were not.
