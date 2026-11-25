from dataclasses import replace
from datetime import date
from pathlib import Path

from finkit.aging import age_invoices
from finkit.build import build_tables
from finkit.cashflow import cash_flow
from finkit.identities import cash_change
from finkit.io import load_inputs
from finkit.model import Inputs, Invoice, MapRow, Settlement
from helpers import BUDGET, write_source

Small = tuple[Inputs, tuple[MapRow, ...], object]


def test_general_ledger_and_budget_are_not_filtered_by_as_of(small: Small) -> None:
    inputs, rows, _ = small
    tables = build_tables(inputs, rows, date(2025, 1, 6))
    assert len(tables["FactGL.csv"][1]) == 12
    assert len(tables["FactBudget.csv"][1]) == 2
    assert [r[0] for r in tables["FactAROpen.csv"][1]] == ["INV-1"]


def test_statement_map_is_not_checked_against_account_type(small: Small) -> None:
    inputs, rows, _ = small
    odd = tuple(
        MapRow("1000", "PL", "REVENUE", "") if r.account_id == "1000" else r
        for r in rows
    )
    tables = build_tables(inputs, odd)
    cash = [r for r in tables["DimAccount.csv"][1] if r[0] == "1000"]
    assert cash[0][2] == "ASSET"
    assert cash[0][5] == "PL"


def test_settlement_dated_before_its_invoice_is_counted() -> None:
    invoice = Invoice("I1", "C-1", date(2025, 3, 1), date(2025, 3, 31), 1000)
    early = Settlement("R1", "I1", date(2025, 2, 1), 400)
    result = age_invoices((invoice,), (early,), date(2025, 4, 10))
    assert result.total["D1_30"] == 600


def test_invoice_after_the_last_posting_date_is_dropped(small: Small) -> None:
    inputs, rows, _ = small
    late = Invoice("INV-9", "C-1", date(2025, 3, 1), date(2025, 3, 31), 700)
    more = replace(inputs, ar_invoices=(*inputs.ar_invoices, late))
    tables = build_tables(more, rows)
    assert "INV-9" not in [r[0] for r in tables["FactAROpen.csv"][1]]
    assert len(tables["FactAROpen.csv"][1]) == 2


def test_column_map_for_a_missing_optional_table_is_ignored(tmp_path: Path) -> None:
    source = write_source(
        tmp_path / "src", customers=None, ar_invoices=None, ar_receipts=None
    )
    inputs = load_inputs(source, {"customers": {"customer_name": "Name"}})
    assert inputs.customers == ()
    assert len(inputs.journal_lines) == 12


def test_budget_period_zero_year_is_accepted(tmp_path: Path) -> None:
    text = BUDGET.replace("2025-01,4000", "0000-01,4000")
    inputs = load_inputs(write_source(tmp_path / "src", budget_lines=text))
    assert inputs.budget_lines[0].period == "0000-01"


def test_wrong_statement_for_an_account_type_fails_the_cash_identity(
    small: Small,
) -> None:
    inputs, rows, _ = small
    odd = tuple(
        MapRow("1100", "PL", "REVENUE", "") if r.account_id == "1100" else r
        for r in rows
    )
    assert cash_change(inputs, cash_flow(inputs, rows)).ok
    result = cash_change(inputs, cash_flow(inputs, odd))
    assert result.ok is False
    assert result.detail.startswith("2025-01: cash flow 12500, cash 4000")
