# ADR 3: Two references and accounting identities

Status: accepted. The Python reference and the identities are built. The DuckDB reference and the agreement test are planned.

Context: DAX cannot run on Linux CI, so the numbers need another oracle.

Options:
- A DAX interpreter for a subset: it would prove the interpreter, not the engine.
- Two independent implementations (pure Python and DuckDB SQL) that must agree to the cent, plus identities such as assets equal liabilities plus equity.

Decision: the second option.

Consequences: both references are planned to share only the inputs and the layout. The identities run on every `finkit reference` call, and tests/test_synthbiz_reference.py runs them on synthbiz seeds 42, 101 and 102.
