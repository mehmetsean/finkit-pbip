import re
from datetime import date
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

ROOT = Path(__file__).resolve().parent.parent
DEFINITION = ROOT / "model" / "FinKit.SemanticModel" / "definition"


def fiscal_year(year: int, month: int, start: int) -> int:
    if start == 1:
        return year
    if month >= start:
        return year + 1
    return year


def fiscal_month(month: int, start: int) -> int:
    return (month - start + 12) % 12 + 1


def test_worked_example_of_the_docs() -> None:
    assert (fiscal_year(2025, 7, 7), fiscal_month(7, 7)) == (2026, 1)


@pytest.mark.parametrize(
    ("year", "month", "start", "want"),
    [
        (2025, 1, 1, (2025, 1)),
        (2025, 12, 1, (2025, 12)),
        (2025, 6, 7, (2025, 12)),
        (2025, 12, 7, (2026, 6)),
        (2025, 1, 7, (2025, 7)),
        (2025, 12, 12, (2026, 1)),
        (2025, 11, 12, (2025, 12)),
    ],
)
def test_hand_derived_months(
    year: int, month: int, start: int, want: tuple[int, int]
) -> None:
    assert (fiscal_year(year, month, start), fiscal_month(month, start)) == want


@given(st.integers(2000, 2090), st.integers(1, 12), st.integers(1, 12))
def test_months_run_in_order_and_the_year_turns_once(
    year: int, month: int, start: int
) -> None:
    now = date(year, month, 1)
    after = date(year + month // 12, month % 12 + 1, 1)
    first = fiscal_month(now.month, start)
    second = fiscal_month(after.month, start)
    assert 1 <= first <= 12
    assert second == first % 12 + 1
    step = fiscal_year(after.year, after.month, start) - fiscal_year(
        now.year, now.month, start
    )
    assert step == (1 if second == 1 else 0)


def test_model_text_has_the_mirrored_formulas() -> None:
    text = (DEFINITION / "tables" / "DimDate.tmdl").read_text(encoding="utf-8")
    year = (
        "each if FiscalStartMonth = 1 then [year] "
        "else if [month] >= FiscalStartMonth then [year] + 1 else [year]"
    )
    assert year in text
    assert "each Number.Mod([month] - FiscalStartMonth + 12, 12) + 1" in text


def test_committed_fiscal_start_month_is_from_1_to_12() -> None:
    text = (DEFINITION / "expressions.tmdl").read_text(encoding="utf-8")
    found = re.search(r"^expression FiscalStartMonth = (\d+) meta ", text, re.M)
    assert found is not None
    assert 1 <= int(found.group(1)) <= 12
