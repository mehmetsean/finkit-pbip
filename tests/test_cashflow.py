from datetime import date

from finkit.cashflow import CashFlowRow, cash_flow
from finkit.layout import Layout
from finkit.model import Account, Inputs, JournalLine, MapRow

Small = tuple[Inputs, tuple[MapRow, ...], Layout]


def test_working_capital_by_hand(small: Small) -> None:
    inputs, rows, _ = small
    result = cash_flow(inputs, rows)
    assert result == (
        CashFlowRow("2025-01", 12500 - 8000, 0, -8500 + 8000, 0, 0),
        CashFlowRow("2025-02", 0, 0, 3000 - 8000, 0, 0),
    )
    assert result[0].net_change == 4000
    assert result[1].net_change == 3000 - 8000


def test_every_section_by_hand() -> None:
    accounts = (
        Account("1000", "Cash", "ASSET", "DEBIT", "CASH"),
        Account("1500", "Equipment", "ASSET", "DEBIT", "FIXED_ASSET"),
        Account("1590", "Accumulated depreciation", "ASSET", "CREDIT", ""),
        Account("2500", "Loan", "LIABILITY", "CREDIT", "LOAN"),
        Account("6500", "Depreciation", "EXPENSE", "DEBIT", "DEPRECIATION"),
    )
    rows = (
        MapRow("1000", "BS", "CASH", "CASH"),
        MapRow("1500", "BS", "EQUIPMENT", "INVESTING"),
        MapRow("1590", "BS", "ACCUM", "NON_CASH"),
        MapRow("2500", "BS", "LOAN", "FINANCING"),
        MapRow("6500", "PL", "DEPRECIATION", ""),
    )
    day = date(2025, 3, 1)
    lines = (
        JournalLine("1", "A", day, "1000", 100000, 0),
        JournalLine("2", "A", day, "2500", 0, 100000),
        JournalLine("3", "B", day, "1500", 60000, 0),
        JournalLine("4", "B", day, "1000", 0, 60000),
        JournalLine("5", "C", day, "6500", 5000, 0),
        JournalLine("6", "C", day, "1590", 0, 5000),
    )
    result = cash_flow(Inputs(accounts=accounts, journal_lines=lines), rows)
    assert result == (CashFlowRow("2025-03", -5000, 5000, 0, -60000, 100000),)
    assert result[0].net_change == -5000 + 5000 - 60000 + 100000 == 40000


def test_empty_journal_has_no_rows(small: Small) -> None:
    inputs, rows, _ = small
    assert cash_flow(Inputs(accounts=inputs.accounts), rows) == ()
