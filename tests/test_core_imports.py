import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "src" / "finkit"
CORE = [
    "layout",
    "statements",
    "cashflow",
    "aging",
    "budget",
    "identities",
    "reference",
]
BANNED = {
    "io",
    "csv",
    "pathlib",
    "os",
    "sys",
    "finkit.io",
    "finkit.cli",
    "finkit.build",
    "finkit.refout",
}


@pytest.mark.parametrize("name", CORE)
def test_core_module_imports_no_io(name: str) -> None:
    tree = ast.parse((SRC / f"{name}.py").read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(a.name for a in node.names)
        if isinstance(node, ast.ImportFrom):
            found.add(node.module or "")
    assert found.isdisjoint(BANNED)
    assert len(found) > 0
