import random
from dataclasses import replace
from datetime import date, timedelta
from typing import TypeVar

from hypothesis import given, settings
from hypothesis import strategies as st

from finkit.model import (
    Account,
    BudgetLine,
    Inputs,
    Invoice,
    JournalLine,
    MapRow,
    Settlement,
)
from finkit.reference import Reference, reference
from helpers import LAYOUT_EDGES, LAYOUT_LINES

T = TypeVar("T")

ACCOUNTS = (
    Account("1000", "Cash", "ASSET", "DEBIT", "CASH"),
    Account("1100", "Receivables", "ASSET", "DEBIT", "AR_CONTROL"),
    Account("2000", "Payables", "LIABILITY", "CREDIT", "AP_CONTROL"),
    Account("4000", "Sales", "REVENUE", "CREDIT", ""),
    Account("5000", "Rent", "EXPENSE", "DEBIT", ""),
)
MAP = (
    MapRow("1000", "BS", "CASH", "CASH"),
    MapRow("1100", "BS", "AR", "OPERATING_WC"),
    MapRow("2000", "BS", "AP", "OPERATING_WC"),
    MapRow("4000", "PL", "REVENUE", ""),
    MapRow("5000", "PL", "RENT", ""),
)
IDS = [a.account_id for a in ACCOUNTS]
DAYS = st.dates(min_value=date(2025, 1, 1), max_value=date(2025, 6, 30))
LAST = date(2025, 12, 31)


def run(inputs: Inputs, map_rows: tuple[MapRow, ...] = MAP) -> Reference:
    return reference(inputs, map_rows, LAYOUT_LINES, tuple(LAYOUT_EDGES), LAST)


@st.composite
def ledgers(draw: st.DrawFn) -> Inputs:
    entries = draw(
        st.lists(
            st.tuples(
                DAYS,
                st.sampled_from(IDS),
                st.sampled_from(IDS),
                st.integers(min_value=1, max_value=10**8),
            ),
            max_size=10,
        )
    )
    lines = []
    for n, (day, debit, credit, cents) in enumerate(entries):
        lines.append(JournalLine(f"D{n}", f"JE-{n}", day, debit, cents, 0))
        lines.append(JournalLine(f"C{n}", f"JE-{n}", day, credit, 0, cents))
    budget = draw(
        st.lists(
            st.tuples(
                st.sampled_from(["2025-01", "2025-02", "2025-07"]),
                st.sampled_from(["4000", "5000"]),
                st.integers(min_value=-(10**6), max_value=10**8),
            ),
            max_size=5,
        )
    )
    invoices = draw(
        st.lists(
            st.tuples(DAYS, st.integers(0, 120), st.integers(-(10**6), 10**8)),
            max_size=4,
        )
    )
    ar = tuple(
        Invoice(f"I{n}", "C-1", d, d + timedelta(days=terms), cents)
        for n, (d, terms, cents) in enumerate(invoices)
    )
    pays = draw(
        st.lists(st.tuples(st.integers(0, 3), DAYS, st.integers(0, 10**6)), max_size=4)
    )
    receipts = tuple(
        Settlement(f"R{n}", f"I{i}", d, cents)
        for n, (i, d, cents) in enumerate(pays)
        if i < len(ar)
    )
    return Inputs(
        accounts=ACCOUNTS,
        journal_lines=tuple(lines),
        ar_invoices=ar,
        ar_receipts=receipts,
        budget_lines=tuple(
            BudgetLine(f"B{n}", p, a, c) for n, (p, a, c) in enumerate(budget)
        ),
    )


def named(ref: Reference, start: str) -> list[bool]:
    return [r.ok for r in ref.identities if r.name.startswith(start)]


@given(ledgers())
@settings(max_examples=150)
def test_balanced_entries_satisfy_the_balance_and_cash_identities(
    inputs: Inputs,
) -> None:
    ref = run(inputs)
    assert named(ref, "journal entries") == [True]
    assert named(ref, "assets equal") == [True]
    assert named(ref, "layout totals") == [True]
    assert named(ref, "cash flow") == [True]
    for period in ref.periods:
        assert ref.amounts["TOTAL_ASSETS"][period] == ref.amounts["TOTAL_LE"][period]


@given(ledgers(), st.randoms(use_true_random=False))
@settings(max_examples=100)
def test_shuffling_rows_changes_nothing(inputs: Inputs, rng: random.Random) -> None:
    def mixed(rows: tuple[T, ...]) -> tuple[T, ...]:
        copy = list(rows)
        rng.shuffle(copy)
        return tuple(copy)

    other = replace(
        inputs,
        journal_lines=mixed(inputs.journal_lines),
        ar_invoices=mixed(inputs.ar_invoices),
        ar_receipts=mixed(inputs.ar_receipts),
        budget_lines=mixed(inputs.budget_lines),
        accounts=mixed(inputs.accounts),
    )
    assert run(other, mixed(MAP)) == run(inputs)


@given(ledgers())
@settings(max_examples=100)
def test_an_account_with_no_activity_changes_nothing(inputs: Inputs) -> None:
    spare = Account("6000", "Spare", "EXPENSE", "DEBIT", "")
    more = replace(inputs, accounts=(*inputs.accounts, spare))
    extra = (*MAP, MapRow("6000", "PL", "RENT", ""))
    assert run(more, extra) == run(inputs)


def double(inputs: Inputs) -> Inputs:
    return replace(
        inputs,
        journal_lines=tuple(
            replace(x, debit_cents=2 * x.debit_cents, credit_cents=2 * x.credit_cents)
            for x in inputs.journal_lines
        ),
        ar_invoices=tuple(
            replace(x, amount_cents=2 * x.amount_cents) for x in inputs.ar_invoices
        ),
        ar_receipts=tuple(
            replace(x, amount_cents=2 * x.amount_cents) for x in inputs.ar_receipts
        ),
        budget_lines=tuple(
            replace(x, amount_cents=2 * x.amount_cents) for x in inputs.budget_lines
        ),
    )


@given(ledgers())
@settings(max_examples=100)
def test_doubling_cents_doubles_amounts_and_keeps_percent(inputs: Inputs) -> None:
    one = run(inputs)
    two = run(double(inputs))
    assert two.periods == one.periods
    for line_id, series in one.amounts.items():
        assert two.amounts[line_id] == {p: 2 * v for p, v in series.items()}
    for a, b in zip(one.cash_flow, two.cash_flow, strict=True):
        assert (b.net_income, b.non_cash, b.operating_wc) == (
            2 * a.net_income,
            2 * a.non_cash,
            2 * a.operating_wc,
        )
        assert b.net_change == 2 * a.net_change
    for a, b in zip(one.budget, two.budget, strict=True):
        assert b.actual_cents == 2 * a.actual_cents
        assert b.budget_cents == 2 * a.budget_cents
        assert b.variance_cents == 2 * a.variance_cents
        assert b.variance_bp == a.variance_bp
    assert two.aging_ar.total == {k: 2 * v for k, v in one.aging_ar.total.items()}
    assert [r.ok for r in two.identities] == [r.ok for r in one.identities]
