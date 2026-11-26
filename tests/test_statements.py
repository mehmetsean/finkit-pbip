import re
from dataclasses import replace

import pytest

from finkit.layout import Layout
from finkit.model import Account, Inputs, MapRow
from finkit.statements import (
    check_map,
    evaluate,
    journal_periods,
    natural_activity,
    running_total,
    statements,
)

Small = tuple[Inputs, tuple[MapRow, ...], Layout]


def test_periods_are_the_sorted_periods_in_the_journal(small: Small) -> None:
    inputs, _, _ = small
    assert journal_periods(inputs) == ("2025-01", "2025-02")
    assert journal_periods(Inputs()) == ()


def test_natural_activity_by_hand(small: Small) -> None:
    inputs, rows, _ = small
    activity = natural_activity(inputs, rows)
    assert activity == {
        "REVENUE": {"2025-01": 12500},
        "RENT": {"2025-01": 8000},
        "AR": {"2025-01": 8500, "2025-02": -3000},
        "CASH": {"2025-01": 4000, "2025-02": -5000},
        "AP": {"2025-01": 8000, "2025-02": -8000},
    }


def test_statement_amounts_by_hand(small: Small) -> None:
    inputs, rows, layout = small
    periods, amounts = statements(inputs, rows, layout)
    assert periods == ("2025-01", "2025-02")
    revenue = 10000 + 2500
    assert amounts["REVENUE"] == {"2025-01": revenue, "2025-02": 0}
    assert amounts["RENT"] == {"2025-01": 8000, "2025-02": 0}
    assert amounts["NET_INCOME"] == {"2025-01": revenue - 8000, "2025-02": 0}
    cash = 4000 + 3000 - 8000
    assert amounts["CASH"] == {"2025-01": 4000, "2025-02": cash}
    receivables = 10000 - 4000 + 2500
    assert amounts["AR"] == {"2025-01": receivables, "2025-02": receivables - 3000}
    assets = {"2025-01": 4000 + receivables, "2025-02": cash + receivables - 3000}
    assert amounts["TOTAL_ASSETS"] == assets == {"2025-01": 12500, "2025-02": 4500}
    assert amounts["AP"] == {"2025-01": 8000, "2025-02": 8000 - 8000}
    earnings = {"2025-01": 4500, "2025-02": 4500 + 0}
    assert amounts["CURRENT_EARNINGS"] == earnings
    assert amounts["TOTAL_LE"] == {"2025-01": 8000 + 4500, "2025-02": 0 + 4500}
    assert amounts["TOTAL_LE"] == amounts["TOTAL_ASSETS"]


def test_credit_normal_account_is_credit_minus_debit(small: Small) -> None:
    inputs, rows, _ = small
    activity = natural_activity(inputs, rows)
    assert activity["REVENUE"]["2025-01"] == 12500
    assert activity["RENT"]["2025-01"] == 8000


def test_running_total_keeps_a_period_with_no_activity() -> None:
    series = {"2025-01": 5, "2025-03": 2}
    periods = ("2025-01", "2025-02", "2025-03")
    assert running_total(series, periods) == {
        "2025-01": 5,
        "2025-02": 5,
        "2025-03": 7,
    }


def test_missing_periods_are_not_filled(small: Small) -> None:
    inputs, rows, layout = small
    kept = tuple(x for x in inputs.journal_lines if x.period == "2025-01")
    later = replace(
        kept[0],
        line_id="JL-99",
        je_id="JE-99",
        posting_date=kept[0].posting_date.replace(month=4),
    )
    other = replace(
        kept[1], line_id="JL-98", je_id="JE-99", posting_date=later.posting_date
    )
    moved = replace(inputs, journal_lines=(*kept, later, other))
    periods, amounts = statements(moved, rows, layout)
    assert periods == ("2025-01", "2025-04")
    assert list(amounts["CASH"]) == ["2025-01", "2025-04"]


def test_empty_journal_gives_empty_series(small: Small) -> None:
    inputs, rows, layout = small
    periods, amounts = statements(replace(inputs, journal_lines=()), rows, layout)
    assert periods == ()
    assert amounts["TOTAL_ASSETS"] == {}


def test_evaluate_uses_given_periods(small: Small) -> None:
    inputs, rows, layout = small
    activity = natural_activity(inputs, rows)
    amounts = evaluate(layout, activity, ("2024-12", "2025-01"))
    assert amounts["NET_INCOME"] == {"2024-12": 0, "2025-01": 4500}


def test_map_row_for_unknown_account(small: Small) -> None:
    inputs, rows, _ = small
    with pytest.raises(
        ValueError,
        match="^"
        + re.escape("statement map: account '9999' is not in the chart of accounts")
        + "$",
    ):
        check_map(inputs, (*rows, MapRow("9999", "PL", "REVENUE", "")))


def test_chart_account_without_map_row(small: Small) -> None:
    inputs, rows, _ = small
    extra = Account("7000", "Other", "EXPENSE", "DEBIT", "")
    more = replace(inputs, accounts=(*inputs.accounts, extra))
    with pytest.raises(
        ValueError,
        match="^" + re.escape("statement map: no row for chart account '7000'") + "$",
    ):
        check_map(more, rows)
