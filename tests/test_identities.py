from dataclasses import replace
from datetime import date

from finkit.aging import Aging
from finkit.cashflow import CashFlowRow
from finkit.identities import (
    Result,
    balance_sheet_equation,
    cash_change,
    check_identities,
    control_balance,
    entries_balance,
    layout_totals,
    raw_balances,
    subledger_open,
)
from finkit.layout import Layout
from finkit.model import Inputs, Invoice, JournalLine, MapRow, Settlement
from finkit.reference import Reference, reference
from helpers import LAYOUT_EDGES, LAYOUT_LINES

Small = tuple[Inputs, tuple[MapRow, ...], Layout]
JAN_END = date(2025, 1, 31)


def run(
    inputs: Inputs, rows: tuple[MapRow, ...], as_of: date | None = None
) -> Reference:
    return reference(inputs, rows, LAYOUT_LINES, LAYOUT_EDGES, as_of)


def by_name(results: tuple[Result, ...]) -> dict[str, Result]:
    return {r.name: r for r in results}


def test_every_identity_holds_on_the_small_ledger(small: Small) -> None:
    inputs, rows, _ = small
    results = run(inputs, rows).identities
    assert [r.name for r in results] == [
        "journal entries balance",
        "assets equal liabilities plus equity plus current earnings",
        "layout totals equal the account type totals",
        "cash flow equals the change in cash",
        "aging buckets equal open receivables",
        "aging buckets equal open payables",
        "open receivables equal the control account",
        "open payables equal the control account",
    ]
    assert all(r.ok for r in results)
    assert results[0].detail == "6 entries"
    assert results[1].detail == "2 periods"


def test_open_amounts_by_hand(small: Small) -> None:
    inputs, rows, _ = small
    results = by_name(run(inputs, rows).identities)
    open_ar = 10000 - 4000 - 3000 + 2500
    assert results["aging buckets equal open receivables"].detail == (
        f"aging buckets and subledger are {open_ar}"
    )
    assert results["open receivables equal the control account"].detail == (
        f"subledger and control account are {10000 - 4000 + 2500 - 3000}"
    )
    assert results["open payables equal the control account"].detail == (
        "subledger and control account are 0"
    )


def test_as_of_in_the_middle_of_the_ledger(small: Small) -> None:
    inputs, rows, _ = small
    results = by_name(run(inputs, rows, JAN_END).identities)
    open_ar = 10000 - 4000 + 2500
    assert results["aging buckets equal open receivables"].detail == (
        f"aging buckets and subledger are {open_ar}"
    )
    assert results["open receivables equal the control account"].ok
    assert results["open payables equal the control account"].detail == (
        "subledger and control account are 8000"
    )
    assert results["open payables equal the control account"].ok


def test_unbalanced_entry_is_named(small: Small) -> None:
    inputs, rows, _ = small
    first = replace(inputs.journal_lines[0], debit_cents=10500)
    bad = replace(inputs, journal_lines=(first, *inputs.journal_lines[1:]))
    results = by_name(run(bad, rows).identities)
    assert results["journal entries balance"] == Result(
        "journal entries balance", False, "'JE-1' off by 500"
    )
    equation = results["assets equal liabilities plus equity plus current earnings"]
    assert not equation.ok
    assert equation.detail.startswith("2025-01: assets 13000, other side 12500; ")


def test_many_unbalanced_entries_are_cut() -> None:
    lines = tuple(
        JournalLine(f"L{i}", f"JE-{i}", date(2025, 1, 1), "1000", 100, 0)
        for i in range(8)
    )
    result = entries_balance(Inputs(journal_lines=lines))
    assert not result.ok
    assert result.detail == (
        "'JE-0' off by 100; 'JE-1' off by 100; 'JE-2' off by 100; "
        "'JE-3' off by 100; 'JE-4' off by 100; and 3 more"
    )


def test_balance_sheet_equation_message() -> None:
    raw = {"2025-01": {"assets": 5, "liabilities": 1, "equity": 1, "earnings": 1}}
    result = balance_sheet_equation(raw)
    assert result == Result(
        "assets equal liabilities plus equity plus current earnings",
        False,
        "2025-01: assets 5, other side 3",
    )


def test_raw_balances_are_cumulative(small: Small) -> None:
    inputs, _, _ = small
    raw = raw_balances(inputs, ("2025-01", "2025-02"))
    assert raw["2025-01"] == {
        "assets": 12500,
        "liabilities": 8000,
        "equity": 0,
        "earnings": 4500,
    }
    assert raw["2025-02"]["assets"] == 12500 + 3000 - 3000 - 8000
    assert raw["2025-02"]["liabilities"] == 0
    assert raw["2025-02"]["earnings"] == 4500


def test_layout_totals_skip_when_the_layout_has_none() -> None:
    result = layout_totals({"2025-01": {}}, {"CASH": {"2025-01": 1}})
    assert result == Result(
        "layout totals equal the account type totals",
        True,
        "none of the four total lines is in the layout",
        True,
    )
    assert result.status == "SKIP"


def test_layout_totals_hold_and_fail() -> None:
    raw = {
        "2025-01": {"assets": 12, "liabilities": 5, "equity": 3, "earnings": 4},
    }
    good = {
        "TOTAL_ASSETS": {"2025-01": 12},
        "TOTAL_LIABILITIES": {"2025-01": 5},
        "TOTAL_EQUITY": {"2025-01": 7},
        "TOTAL_LIABILITIES_AND_EQUITY": {"2025-01": 12},
    }
    assert layout_totals(raw, good) == Result(
        "layout totals equal the account type totals", True, "lines checked: 4"
    )
    bad = {**good, "TOTAL_EQUITY": {"2025-01": 8}}
    result = layout_totals(raw, bad)
    assert result == Result(
        "layout totals equal the account type totals", False, "TOTAL_EQUITY 2025-01"
    )


def test_cash_flow_that_misses_cash_is_reported(small: Small) -> None:
    inputs, _, _ = small
    flow = (
        CashFlowRow("2025-01", 4000, 0, 1, 0, 0),
        CashFlowRow("2025-02", -5000, 0, 0, 0, 0),
    )
    result = cash_change(inputs, flow)
    assert result == Result(
        "cash flow equals the change in cash",
        False,
        "2025-01: cash flow 4001, cash 4000",
    )


def test_aging_that_misses_the_subledger_is_reported(small: Small) -> None:
    inputs, rows, _ = small
    good = run(inputs, rows)
    total = dict(good.aging_ar.total)
    total["CURRENT"] += 7
    other = Aging(good.aging_ar.by_party, total)
    names = by_name(reference_with(inputs, rows, other))
    result = names["aging buckets equal open receivables"]
    assert not result.ok
    assert result.detail == "aging buckets 5507, subledger 5500"


def reference_with(
    inputs: Inputs, rows: tuple[MapRow, ...], aging: Aging
) -> tuple[Result, ...]:
    good = run(inputs, rows)
    return check_identities(
        inputs,
        good.periods,
        good.amounts,
        good.cash_flow,
        aging,
        good.aging_ap,
        good.as_of,
    )


def test_control_account_off_the_subledger(small: Small) -> None:
    inputs, rows, _ = small
    extra = (
        JournalLine("JL-90", "JE-9", date(2025, 2, 5), "1100", 900, 0),
        JournalLine("JL-91", "JE-9", date(2025, 2, 5), "4000", 0, 900),
    )
    more = replace(inputs, journal_lines=(*inputs.journal_lines, *extra))
    results = by_name(run(more, rows).identities)
    result = results["open receivables equal the control account"]
    assert result.ok is False
    assert result.detail == "subledger 5500, control account 6400"
    assert results["journal entries balance"].ok


def test_control_and_subledger_helpers(small: Small) -> None:
    inputs, _, _ = small
    assert control_balance(inputs, "AR_CONTROL", JAN_END) == 10000 - 4000 + 2500
    assert control_balance(inputs, "AP_CONTROL", date(2025, 3, 1)) == -(8000 - 8000)
    assert control_balance(inputs, "LOAN", date(2025, 3, 1)) == 0
    assert (
        subledger_open(inputs.ar_invoices, inputs.ar_receipts, date(2025, 1, 6))
        == 10000
    )
    assert subledger_open((), (), date(2025, 1, 6)) == 0


def test_status_words() -> None:
    assert Result("x", True, "d").status == "PASS"
    assert Result("x", False, "d").status == "FAIL"
    assert Result("x", True, "d", True).status == "SKIP"


def test_empty_ledger_skips_every_identity() -> None:
    ref = reference(Inputs(), (), LAYOUT_LINES[:0], LAYOUT_EDGES[:0], JAN_END)
    assert [(r.status, r.detail) for r in ref.identities] == [
        ("SKIP", "no journal lines"),
        ("SKIP", "no periods"),
        ("SKIP", "none of the four total lines is in the layout"),
        ("SKIP", "no account with role CASH"),
        ("SKIP", "no invoices up to the as-of date"),
        ("SKIP", "no invoices up to the as-of date"),
        ("SKIP", "no invoices and no postings to the control account"),
        ("SKIP", "no invoices and no postings to the control account"),
    ]
    assert all(r.ok for r in ref.identities)


def test_cash_change_skips_without_periods(small: Small) -> None:
    inputs, _, _ = small
    result = cash_change(inputs, ())
    assert result == Result(
        "cash flow equals the change in cash", True, "no periods", True
    )


def test_balance_sheet_equation_skips_without_periods() -> None:
    assert balance_sheet_equation({}).status == "SKIP"


def test_layout_totals_skip_without_periods() -> None:
    result = layout_totals({}, {"TOTAL_ASSETS": {}})
    assert result.status == "SKIP"
    assert result.detail == "no periods"


def test_invoices_after_the_as_of_date_leave_the_aging_checks_skipped(
    small: Small,
) -> None:
    inputs, rows, _ = small
    results = by_name(run(inputs, rows, date(2025, 1, 1)).identities)
    assert results["aging buckets equal open receivables"].status == "SKIP"
    assert results["aging buckets equal open payables"].status == "SKIP"
    assert results["open receivables equal the control account"].status == "SKIP"
    assert results["journal entries balance"].status == "PASS"


def test_control_postings_without_invoices_still_fail(small: Small) -> None:
    inputs, rows, _ = small
    bare = replace(inputs, ar_invoices=(), ar_receipts=())
    results = by_name(run(bare, rows).identities)
    result = results["open receivables equal the control account"]
    assert result.status == "FAIL"
    assert result.detail == "subledger 0, control account 5500"
    assert results["aging buckets equal open receivables"].status == "SKIP"


def test_subledger_by_hand() -> None:
    invoices = (
        Invoice("A", "C-1", date(2025, 1, 1), date(2025, 1, 31), 1000),
        Invoice("B", "C-1", date(2025, 3, 1), date(2025, 3, 31), 500),
        Invoice("C", "C-2", date(2025, 1, 5), date(2025, 2, 4), -200),
    )
    settlements = (
        Settlement("S1", "A", date(2025, 1, 20), 300),
        Settlement("S2", "A", date(2025, 2, 20), 100),
        Settlement("S3", "B", date(2025, 2, 1), 50),
        Settlement("S4", "C", date(2025, 1, 6), -50),
    )
    assert subledger_open(invoices, settlements, date(2025, 1, 31)) == 700 - 150
    assert subledger_open(invoices, settlements, date(2025, 3, 31)) == 600 + 450 - 150
