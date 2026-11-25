# ADR 3: Two references and accounting identities

Status: accepted. The Python reference, the identities, the DuckDB reference and the agreement tests are built.

Context: DAX cannot run on Linux CI, so the numbers need another oracle.

Options:
- A DAX interpreter for a subset: it would prove the interpreter, not the engine.
- Two independent implementations (pure Python and DuckDB SQL) that must agree to the cent, plus identities such as assets equal liabilities plus equity.

Decision: the second option.

Consequences: both references share only the inputs, the map rows and the layout. tests/test_core_imports.py checks that the SQL modules do not import the Python reference code. tests/test_sqlref_agreement.py compares every output as exact text. The identities run on every `finkit reference` call, and tests/test_synthbiz_reference.py runs them on synthbiz seeds 42, 101 and 102.
