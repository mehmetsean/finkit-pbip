from dataclasses import replace

import pytest
from hypothesis import given
from hypothesis import strategies as st

from finkit.budget import BudgetRow, budget_vs_actual, variance_bp
from finkit.layout import Layout
from finkit.model import BudgetLine, Inputs, MapRow

Small = tuple[Inputs, tuple[MapRow, ...], Layout]


def test_budget_against_actual_by_hand(small: Small) -> None:
    inputs, rows, layout = small
    result = budget_vs_actual(inputs, rows, layout)
    assert [(r.period, r.line_id) for r in result] == [
        ("2025-01", "REVENUE"),
        ("2025-01", "RENT"),
        ("2025-01", "NET_INCOME"),
        ("2025-02", "REVENUE"),
        ("2025-02", "RENT"),
        ("2025-02", "NET_INCOME"),
    ]
    assert result[0] == BudgetRow(
        "2025-01", "REVENUE", "Revenue", 12500, 12000, 500, 417
    )
    assert result[1] == BudgetRow("2025-01", "RENT", "Rent", 8000, 8000, 0, 0)
    assert result[2] == BudgetRow(
        "2025-01", "NET_INCOME", "Net income", 4500, 12000 - 8000, 500, 1250
    )
    assert result[3] == BudgetRow("2025-02", "REVENUE", "Revenue", 0, 0, 0, None)


def test_budget_period_without_journal_activity_is_listed(small: Small) -> None:
    inputs, rows, layout = small
    extra = BudgetLine("B-9", "2025-03", "4000", 900)
    more = replace(inputs, budget_lines=(*inputs.budget_lines, extra))
    result = budget_vs_actual(more, rows, layout)
    march = [r for r in result if r.period == "2025-03"]
    assert march[0] == BudgetRow("2025-03", "REVENUE", "Revenue", 0, 900, -900, -10000)


def test_budget_on_a_balance_sheet_account_is_ignored(small: Small) -> None:
    inputs, rows, layout = small
    extra = BudgetLine("B-9", "2025-01", "1000", 5000)
    more = replace(inputs, budget_lines=(*inputs.budget_lines, extra))
    assert budget_vs_actual(more, rows, layout) == budget_vs_actual(
        inputs, rows, layout
    )


def test_two_budget_lines_for_one_line_add_up(small: Small) -> None:
    inputs, rows, layout = small
    extra = BudgetLine("B-9", "2025-01", "4000", 300)
    more = replace(inputs, budget_lines=(*inputs.budget_lines, extra))
    assert budget_vs_actual(more, rows, layout)[0].budget_cents == 12000 + 300


@pytest.mark.parametrize(
    ("variance", "budget", "expected"),
    [
        (1, 20000, 1),
        (-1, 20000, -1),
        (1, 30000, 0),
        (-1, 30000, 0),
        (3, 40000, 1),
        (-3, 40000, -1),
        (1, 8, 1250),
        (500, 12000, 417),
        (100, -2000, 500),
        (-100, -2000, -500),
        (7, 0, None),
        (0, 0, None),
        (0, 5, 0),
    ],
)
def test_variance_basis_points(
    variance: int, budget: int, expected: int | None
) -> None:
    assert variance_bp(variance, budget) == expected


amount = st.integers(min_value=-(10**12), max_value=10**12)


@given(amount, amount.filter(lambda x: x != 0), st.integers(min_value=1, max_value=50))
def test_scaling_all_cents_keeps_the_percent(
    variance: int, budget: int, k: int
) -> None:
    assert variance_bp(k * variance, k * budget) == variance_bp(variance, budget)


@given(amount, amount.filter(lambda x: x != 0))
def test_percent_is_within_half_a_point_of_the_exact_ratio(
    variance: int, budget: int
) -> None:
    result = variance_bp(variance, budget)
    assert result is not None
    exact_times_two = 2 * abs(variance) * 10000
    assert abs(2 * abs(result) * abs(budget) - exact_times_two) <= abs(budget)
