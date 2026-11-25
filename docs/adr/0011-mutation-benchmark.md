# ADR 11: Planted defects as the measure of the checks

Status: accepted. Built: src/finkit/mutants.py, benchmarks/mutations.py, benchmarks/results/mutations.json and tests/test_mutants.py.

Context: the checks (files, parse, contract, numbers) need a measurement that a reader can repeat. A count of tests says little about what the checks catch.

Options:
- Random text edits of the model folder. The result varies with the seed, many edits only make noise (a changed comment), and a failure is hard to explain.
- A corpus of real defects from other models. None is available here, and real models cannot be copied into this repo.
- Defects planted by hand as small text patches, in named classes, with the same number in each class (chosen).

Decision: the third option. Each mutant is one exact text replacement on a copy of the model folder or of the mapping folder. A patch fails with a clear error if its text is not found exactly once, so a changed model cannot silently turn a mutant into a no-op.

Classes and size: the spec text names eight classes and k = 40, but its list holds nine items once relationship direction and cardinality count as one class: syntax error, BOM, relationship direction or cardinality, missing relationship, account mapped to the wrong line, sign flip in the bridge, aging bucket boundary off by one day, renamed or deleted measure and changed DAX expression. Five mutants for each of nine classes gives k = 45. The count is fixed so that every class weighs the same and the total is stated exactly.

Layers and the two setups:
- files: `finkit check` without a contract (BOM, binary files, links).
- parse: the strict Python TMDL reader in src/finkit/tmdlread.py. The benchmark does not run the Microsoft serializer round trip, which needs Docker. The strict reader is a local stand-in, so the parse result says nothing about what the serializer accepts.
- contract: `check_contract` (model contract and DAX snapshot).
- numbers: the Python reference on the changed mapping files against tests/golden/seed-42.json and the accounting identities. Only mapping mutants run this layer. A model mutant has no numbers layer, because no DAX engine is run.
- Baseline B is files plus parse. The pipeline is all four layers. The hygiene step is manual (docs/adr/0010-best-practice-rules-manual.md) and cannot be automated here, so it is in neither setup.

Consequences:
- The catch counts per class are asserted in tests/test_mutants.py, and docs/benchmark.md is compared with the stored results in benchmarks/results/mutations.json.
- A changed DAX expression is caught by the snapshot gate as "changed, not verified". That is not proof that the expression is wrong, and a correct change also fails until the snapshot changes.
- Mutants are written by the author of the checks, so the catch rate is not a rate for defects found in real models.
- `finkit mutate --suite mutations/ --report out/` from the spec is not built. The numbers layer needs a generated ledger from synthbiz, a development dependency, and the installed command should not need it. The script `python benchmarks/mutations.py OUT.json` is the entry point.
- The timing table in docs/benchmark.md compares the Python reference, the DuckDB reference and a pandas groupby on one machine. pandas is a development dependency used only by benchmarks/timing.py.
