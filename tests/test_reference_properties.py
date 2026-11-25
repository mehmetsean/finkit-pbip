import random
from dataclasses import replace
from datetime import date, timedelta
from typing import TypeVar

import pytest
from hypothesis import assume, find, given, settings
from hypothesis import strategies as st

from finkit.layout import Edge, LayoutLine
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
from helpers import actual_aging, expected_aging

T = TypeVar("T")

ACCOUNTS = (
    Account("1000", "Cash", "ASSET", "DEBIT", "CASH"),
    Account("1100", "Receivables", "ASSET", "DEBIT", "AR_CONTROL"),
    Account("1500", "Equipment", "ASSET", "DEBIT", "FIXED_ASSET"),
    Account(
        "1590", "Accumulated depreciation", "ASSET", "CREDIT", "ACCUM_DEPRECIATION"
    ),
    Account("2000", "Payables", "LIABILITY", "CREDIT", "AP_CONTROL"),
    Account("2500", "Loan", "LIABILITY", "CREDIT", "LOAN"),
    Account("3000", "Paid in", "EQUITY", "CREDIT", "EQUITY_CONTRIBUTION"),
    Account("4000", "Sales", "REVENUE", "CREDIT", ""),
    Account("5000", "Rent", "EXPENSE", "DEBIT", ""),
    Account("6500", "Depreciation", "EXPENSE", "DEBIT", "DEPRECIATION"),
)
MAP = (
    MapRow("1000", "BS", "CASH", "CASH"),
    MapRow("1100", "BS", "AR", "OPERATING_WC"),
    MapRow("1500", "BS", "EQUIPMENT", "INVESTING"),
    MapRow("1590", "BS", "ACCUM_DEP", "NON_CASH"),
    MapRow("2000", "BS", "AP", "OPERATING_WC"),
    MapRow("2500", "BS", "LOAN", "FINANCING"),
    MapRow("3000", "BS", "PAID_IN", "FINANCING"),
    MapRow("4000", "PL", "REVENUE", ""),
    MapRow("5000", "PL", "RENT", ""),
    MapRow("6500", "PL", "DEPRECIATION", ""),
)
LINES = (
    LayoutLine("REVENUE", "PL", "Revenue", 10),
    LayoutLine("RENT", "PL", "Rent", 20),
    LayoutLine("DEPRECIATION", "PL", "Depreciation", 30),
    LayoutLine("NET_INCOME", "PL", "Net income", 40),
    LayoutLine("CASH", "BS", "Cash", 10),
    LayoutLine("AR", "BS", "Receivables", 20),
    LayoutLine("EQUIPMENT", "BS", "Equipment", 30),
    LayoutLine("ACCUM_DEP", "BS", "Accumulated depreciation", 40),
    LayoutLine("TOTAL_ASSETS", "BS", "Total assets", 50),
    LayoutLine("AP", "BS", "Payables", 60),
    LayoutLine("LOAN", "BS", "Loan", 70),
    LayoutLine("TOTAL_LIABILITIES", "BS", "Total liabilities", 80),
    LayoutLine("PAID_IN", "BS", "Paid in", 90),
    LayoutLine("CURRENT_EARNINGS", "BS", "Current earnings", 100),
    LayoutLine("TOTAL_EQUITY", "BS", "Total equity", 110),
    LayoutLine("TOTAL_LIABILITIES_AND_EQUITY", "BS", "Total", 120),
)
EDGES = (
    Edge("NET_INCOME", "REVENUE", 1),
    Edge("NET_INCOME", "RENT", -1),
    Edge("NET_INCOME", "DEPRECIATION", -1),
    Edge("TOTAL_ASSETS", "CASH", 1),
    Edge("TOTAL_ASSETS", "AR", 1),
    Edge("TOTAL_ASSETS", "EQUIPMENT", 1),
    Edge("TOTAL_ASSETS", "ACCUM_DEP", -1),
    Edge("TOTAL_LIABILITIES", "AP", 1),
    Edge("TOTAL_LIABILITIES", "LOAN", 1),
    Edge("CURRENT_EARNINGS", "NET_INCOME", 1),
    Edge("TOTAL_EQUITY", "PAID_IN", 1),
    Edge("TOTAL_EQUITY", "CURRENT_EARNINGS", 1),
    Edge("TOTAL_LIABILITIES_AND_EQUITY", "TOTAL_LIABILITIES", 1),
    Edge("TOTAL_LIABILITIES_AND_EQUITY", "TOTAL_EQUITY", 1),
)
FREE = ["1000", "1500", "1590", "2500", "3000", "4000", "5000", "6500"]
DAYS = st.dates(min_value=date(2025, 1, 1), max_value=date(2025, 6, 30))
AS_OF = st.dates(min_value=date(2024, 12, 1), max_value=date(2026, 6, 30))
LAST = date(2025, 12, 31)
SECTIONS = ("net_income", "non_cash", "operating_wc", "investing", "financing")


def run(
    inputs: Inputs, map_rows: tuple[MapRow, ...] = MAP, as_of: date = LAST
) -> Reference:
    return reference(inputs, map_rows, LINES, EDGES, as_of)


def statuses(ref: Reference) -> dict[str, str]:
    return {r.name: r.status for r in ref.identities}


class Poster:
    def __init__(self) -> None:
        self.lines: list[JournalLine] = []

    def post(self, day: date, debit: str, credit: str, cents: int) -> None:
        if cents < 0:
            debit, credit, cents = credit, debit, -cents
        n = len(self.lines)
        self.lines.append(JournalLine(f"D{n}", f"JE-{n}", day, debit, cents, 0))
        self.lines.append(JournalLine(f"C{n}", f"JE-{n}", day, credit, 0, cents))


def subledger(
    draw: st.DrawFn,
    poster: Poster,
    party: str,
    prefix: str,
    invoice_accounts: tuple[str, str],
    settle_accounts: tuple[str, str],
) -> tuple[tuple[Invoice, ...], tuple[Settlement, ...]]:
    raw = draw(
        st.lists(
            st.tuples(
                DAYS,
                st.integers(0, 120),
                st.integers(-(10**6), 10**8),
                st.sampled_from([party + "-1", party + "-2"]),
            ),
            max_size=4,
        )
    )
    invoices = tuple(
        Invoice(f"{prefix}{n}", who, d, d + timedelta(days=terms), cents)
        for n, (d, terms, cents, who) in enumerate(raw)
    )
    for inv in invoices:
        poster.post(inv.invoice_date, *invoice_accounts, inv.amount_cents)
    pays = draw(
        st.lists(
            st.tuples(st.integers(0, 3), st.integers(0, 150), st.integers(0, 10**6)),
            max_size=4,
        )
    )
    settlements = []
    for n, (i, offset, cents) in enumerate(pays):
        if i < len(invoices):
            day = invoices[i].invoice_date + timedelta(days=offset)
            settlements.append(
                Settlement(f"{prefix}S{n}", invoices[i].invoice_id, day, cents)
            )
            poster.post(day, *settle_accounts, cents)
    return invoices, tuple(settlements)


@st.composite
def ledgers(draw: st.DrawFn) -> Inputs:
    poster = Poster()
    noise = draw(
        st.lists(
            st.tuples(
                DAYS,
                st.sampled_from(FREE),
                st.sampled_from(FREE),
                st.integers(min_value=1, max_value=10**8),
            ),
            max_size=8,
        )
    )
    for day, debit, credit, cents in noise:
        poster.post(day, debit, credit, cents)
    ar, receipts = subledger(draw, poster, "C", "I", ("1100", "4000"), ("1000", "1100"))
    ap, payments = subledger(draw, poster, "V", "B", ("5000", "2000"), ("2000", "1000"))
    budget = draw(
        st.lists(
            st.tuples(
                st.sampled_from(["2025-01", "2025-02", "2025-07"]),
                st.sampled_from(["4000", "5000", "6500", "1000"]),
                st.integers(min_value=-(10**6), max_value=10**8),
            ),
            max_size=5,
        )
    )
    return Inputs(
        accounts=ACCOUNTS,
        journal_lines=tuple(poster.lines),
        ar_invoices=ar,
        ar_receipts=receipts,
        ap_invoices=ap,
        ap_payments=payments,
        budget_lines=tuple(
            BudgetLine(f"B{n}", p, a, c) for n, (p, a, c) in enumerate(budget)
        ),
    )


@st.composite
def cases(draw: st.DrawFn) -> tuple[Inputs, date]:
    inputs = draw(ledgers())
    free = draw(AS_OF)
    dues = [i.due_date for i in (*inputs.ar_invoices, *inputs.ap_invoices)]
    if not dues:
        return inputs, free
    edge = draw(st.sampled_from([-1, 0, 1, 30, 31, 60, 61, 90, 91]))
    near = draw(st.sampled_from(dues)) + timedelta(days=edge)
    return inputs, draw(st.sampled_from([free, near, near]))


def expected_status(has_data: bool) -> str:
    return "PASS" if has_data else "SKIP"


@given(cases())
@settings(max_examples=200)
def test_tied_ledgers_pass_or_skip_every_identity(
    case: tuple[Inputs, date],
) -> None:
    inputs, as_of = case
    ref = run(inputs, as_of=as_of)
    got = statuses(ref)
    assert "FAIL" not in got.values()
    has_lines = len(inputs.journal_lines) > 0
    ar = any(i.invoice_date <= as_of for i in inputs.ar_invoices)
    ap = any(i.invoice_date <= as_of for i in inputs.ap_invoices)
    assert got["journal entries balance"] == expected_status(has_lines)
    assert got["assets equal liabilities plus equity plus current earnings"] == (
        expected_status(has_lines)
    )
    assert got["layout totals equal the account type totals"] == expected_status(
        has_lines
    )
    assert got["cash flow equals the change in cash"] == expected_status(has_lines)
    assert got["aging buckets equal open receivables"] == expected_status(ar)
    assert got["aging buckets equal open payables"] == expected_status(ap)
    assert got["open receivables equal the control account"] == expected_status(ar)
    assert got["open payables equal the control account"] == expected_status(ap)
    for period in ref.periods:
        total = ref.amounts["TOTAL_LIABILITIES_AND_EQUITY"][period]
        assert ref.amounts["TOTAL_ASSETS"][period] == total


@given(cases())
@settings(max_examples=200)
def test_aging_lands_in_the_independent_buckets(case: tuple[Inputs, date]) -> None:
    inputs, as_of = case
    ref = run(inputs, as_of=as_of)
    ar = expected_aging(inputs.ar_invoices, inputs.ar_receipts, as_of)
    ap = expected_aging(inputs.ap_invoices, inputs.ap_payments, as_of)
    assert actual_aging(ref.aging_ar) == ar
    assert actual_aging(ref.aging_ap) == ap
    assert sum(ref.aging_ar.total.values()) == sum(ar.values())
    assert sum(ref.aging_ap.total.values()) == sum(ap.values())


@given(cases(), st.randoms(use_true_random=False))
@settings(max_examples=100)
def test_shuffling_rows_changes_nothing(
    case: tuple[Inputs, date], rng: random.Random
) -> None:
    inputs, as_of = case

    def mixed(rows: tuple[T, ...]) -> tuple[T, ...]:
        copy = list(rows)
        rng.shuffle(copy)
        return tuple(copy)

    other = replace(
        inputs,
        journal_lines=mixed(inputs.journal_lines),
        ar_invoices=mixed(inputs.ar_invoices),
        ar_receipts=mixed(inputs.ar_receipts),
        ap_invoices=mixed(inputs.ap_invoices),
        ap_payments=mixed(inputs.ap_payments),
        budget_lines=mixed(inputs.budget_lines),
        accounts=mixed(inputs.accounts),
    )
    assert run(other, mixed(MAP), as_of) == run(inputs, as_of=as_of)


@given(cases())
@settings(max_examples=100)
def test_an_account_with_no_activity_changes_nothing(
    case: tuple[Inputs, date],
) -> None:
    inputs, as_of = case
    spare = Account("6000", "Spare", "EXPENSE", "DEBIT", "")
    more = replace(inputs, accounts=(*inputs.accounts, spare))
    extra = (*MAP, MapRow("6000", "PL", "RENT", ""))
    assert run(more, extra, as_of) == run(inputs, as_of=as_of)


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
        ap_invoices=tuple(
            replace(x, amount_cents=2 * x.amount_cents) for x in inputs.ap_invoices
        ),
        ap_payments=tuple(
            replace(x, amount_cents=2 * x.amount_cents) for x in inputs.ap_payments
        ),
        budget_lines=tuple(
            replace(x, amount_cents=2 * x.amount_cents) for x in inputs.budget_lines
        ),
    )


@given(cases())
@settings(max_examples=100)
def test_doubling_cents_doubles_amounts_and_keeps_percent(
    case: tuple[Inputs, date],
) -> None:
    inputs, as_of = case
    one = run(inputs, as_of=as_of)
    two = run(double(inputs), as_of=as_of)
    assert two.periods == one.periods
    for line_id, series in one.amounts.items():
        assert two.amounts[line_id] == {p: 2 * v for p, v in series.items()}
    for a, b in zip(one.cash_flow, two.cash_flow, strict=True):
        assert b.period == a.period
        for section in SECTIONS:
            assert getattr(b, section) == 2 * getattr(a, section)
        assert b.net_change == 2 * a.net_change
    for x, y in zip(one.budget, two.budget, strict=True):
        assert y.actual_cents == 2 * x.actual_cents
        assert y.budget_cents == 2 * x.budget_cents
        assert y.variance_cents == 2 * x.variance_cents
        assert y.variance_bp == x.variance_bp
    for before, after in ((one.aging_ar, two.aging_ar), (one.aging_ap, two.aging_ap)):
        assert after.total == {k: 2 * v for k, v in before.total.items()}
        assert after.by_party == {
            party: {k: 2 * v for k, v in buckets.items()}
            for party, buckets in before.by_party.items()
        }
    assert [r.status for r in two.identities] == [r.status for r in one.identities]


@given(cases())
@settings(max_examples=100)
def test_a_planted_control_difference_is_caught(case: tuple[Inputs, date]) -> None:
    inputs, as_of = case
    assume(any(i.invoice_date <= as_of for i in inputs.ar_invoices))
    day = min(i.invoice_date for i in inputs.ar_invoices)
    n = len(inputs.journal_lines)
    extra = (
        JournalLine(f"D{n}", f"JE-{n}", day, "1100", 1, 0),
        JournalLine(f"C{n}", f"JE-{n}", day, "4000", 0, 1),
    )
    more = replace(inputs, journal_lines=(*inputs.journal_lines, *extra))
    got = statuses(run(more, as_of=as_of))
    assert got["open receivables equal the control account"] == "FAIL"
    assert got["open payables equal the control account"] != "FAIL"
    assert got["journal entries balance"] == "PASS"
    assert got["aging buckets equal open receivables"] == "PASS"


@pytest.mark.parametrize("section", ["non_cash", "investing", "financing"])
def test_the_generator_reaches_every_cash_flow_section(section: str) -> None:
    def moves(inputs: Inputs) -> bool:
        return any(getattr(row, section) != 0 for row in run(inputs).cash_flow)

    found = find(ledgers(), moves, settings=settings(max_examples=2000))
    assert moves(found)
