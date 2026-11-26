import ast
import re
from dataclasses import FrozenInstanceError
from datetime import date
from pathlib import Path

import pytest

from finkit.model import Inputs, JournalLine

MODEL_FILE = Path(__file__).resolve().parent.parent / "src" / "finkit" / "model.py"


def line(posting: date, debit: int, credit: int) -> JournalLine:
    return JournalLine("JL-1", "JE-1", posting, "1000", debit, credit)


def imported_modules() -> set[str]:
    tree = ast.parse(MODEL_FILE.read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        if isinstance(node, ast.ImportFrom):
            found.add(node.module or "")
    return found


def test_model_imports_no_io() -> None:
    modules = imported_modules()
    assert modules == {"dataclasses", "datetime"}
    for banned in ("csv", "pathlib", "finkit.io", "finkit.cli", "os"):
        assert banned not in modules


def test_period_is_year_and_month() -> None:
    assert line(date(2025, 1, 5), 0, 0).period == "2025-01"
    assert line(date(2025, 12, 31), 0, 0).period == "2025-12"
    assert line(date(1, 2, 3), 0, 0).period == "0001-02"


def test_amount_is_debit_minus_credit() -> None:
    assert line(date(2025, 1, 5), 10000, 0).amount_cents == 10000
    assert line(date(2025, 1, 5), 0, 4000).amount_cents == -4000
    assert line(date(2025, 1, 5), 7000, 2500).amount_cents == 4500


def test_rows_are_frozen() -> None:
    row = line(date(2025, 1, 5), 1, 0)
    with pytest.raises(
        FrozenInstanceError,
        match="^" + re.escape("cannot assign to field 'debit_cents'") + "$",
    ):
        row.debit_cents = 5  # type: ignore[misc]


def test_empty_inputs() -> None:
    inputs = Inputs()
    assert inputs.accounts == ()
    assert inputs.budget_lines == ()
