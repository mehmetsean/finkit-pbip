from datetime import date, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from finkit.aging import BUCKETS, age_invoices, bucket_of
from finkit.build import _open_rows
from finkit.model import Invoice, Settlement
from helpers import actual_aging, bucket_name, expected_aging

AS_OF = date(2025, 6, 30)


def invoice(
    invoice_id: str, days_past_due: int, amount: int, party: str = "C-1"
) -> Invoice:
    due = AS_OF - timedelta(days=days_past_due)
    return Invoice(invoice_id, party, due - timedelta(days=30), due, amount)


@pytest.mark.parametrize(
    ("days", "bucket"),
    [
        (-400, "CURRENT"),
        (-1, "CURRENT"),
        (0, "CURRENT"),
        (1, "D1_30"),
        (30, "D1_30"),
        (31, "D31_60"),
        (60, "D31_60"),
        (61, "D61_90"),
        (90, "D61_90"),
        (91, "OVER_90"),
        (4000, "OVER_90"),
    ],
)
def test_bucket_boundaries(days: int, bucket: str) -> None:
    assert bucket_of(days) == bucket


def test_boundaries_through_the_invoice_due_date() -> None:
    days = (0, 1, 30, 31, 60, 61, 90, 91)
    invoices = tuple(invoice(f"I{d}", d, 100 + d) for d in days)
    result = age_invoices(invoices, (), AS_OF)
    assert result.total == {
        "CURRENT": 100,
        "D1_30": 101 + 130,
        "D31_60": 131 + 160,
        "D61_90": 161 + 190,
        "OVER_90": 191,
    }


def test_partial_receipt_and_credit_note() -> None:
    invoices = (
        invoice("I1", 45, 10000, "C-1"),
        invoice("I2", 5, 2000, "C-2"),
        invoice("I3", 5, -700, "C-1"),
    )
    receipts = (
        Settlement("R1", "I1", AS_OF, 4000),
        Settlement("R2", "I1", AS_OF - timedelta(days=3), 1500),
    )
    result = age_invoices(invoices, receipts, AS_OF)
    assert result.by_party["C-1"] == {
        "CURRENT": 0,
        "D1_30": -700,
        "D31_60": 10000 - 4000 - 1500,
        "D61_90": 0,
        "OVER_90": 0,
    }
    assert result.by_party["C-2"]["D1_30"] == 2000
    assert sum(result.total.values()) == 4500 - 700 + 2000


def test_settlement_after_as_of_is_ignored() -> None:
    invoices = (invoice("I1", 10, 5000),)
    receipts = (Settlement("R1", "I1", AS_OF + timedelta(days=1), 5000),)
    assert age_invoices(invoices, receipts, AS_OF).total["D1_30"] == 5000


def test_invoice_after_as_of_is_dropped() -> None:
    future = Invoice("I9", "C-1", AS_OF + timedelta(days=1), AS_OF, 900)
    result = age_invoices((future,), (), AS_OF)
    assert result.by_party == {}
    assert sum(result.total.values()) == 0


def test_fully_paid_invoice_is_not_listed() -> None:
    invoices = (invoice("I1", 10, 5000, "C-1"), invoice("I2", 10, 300, "C-2"))
    receipts = (Settlement("R1", "I1", AS_OF, 5000),)
    result = age_invoices(invoices, receipts, AS_OF)
    assert list(result.by_party) == ["C-2"]


def test_overpaid_invoice_is_negative() -> None:
    invoices = (invoice("I1", 0, 1000),)
    receipts = (Settlement("R1", "I1", AS_OF, 1200),)
    assert age_invoices(invoices, receipts, AS_OF).total["CURRENT"] == -200


def test_no_invoices() -> None:
    result = age_invoices((), (), AS_OF)
    assert result.by_party == {}
    assert result.total == dict.fromkeys(BUCKETS, 0)


days_st = st.integers(min_value=-400, max_value=400)
invoice_st = st.tuples(
    st.sampled_from(["C-1", "C-2", "C-3"]),
    days_st,
    st.integers(min_value=-(10**6), max_value=10**6),
    st.integers(min_value=0, max_value=60),
)


@given(
    st.lists(invoice_st, max_size=12),
    st.lists(
        st.tuples(st.integers(0, 11), days_st, st.integers(-(10**5), 10**6)),
        max_size=12,
    ),
)
def test_buckets_sum_to_open_balance_and_agree_with_build(
    raw: list[tuple[str, int, int, int]], pays: list[tuple[int, int, int]]
) -> None:
    invoices = tuple(
        Invoice(
            f"I{i}",
            party,
            AS_OF - timedelta(days=late + age),
            AS_OF - timedelta(days=late),
            amount,
        )
        for i, (party, late, amount, age) in enumerate(raw)
    )
    settlements = tuple(
        Settlement(f"S{n}", f"I{i}", AS_OF - timedelta(days=d), amount)
        for n, (i, d, amount) in enumerate(pays)
        if i < len(invoices)
    )
    result = age_invoices(invoices, settlements, AS_OF)
    rows = _open_rows(invoices, settlements, AS_OF)
    open_total = sum(int(r[6]) for r in rows)
    assert sum(result.total.values()) == open_total
    for party, buckets in result.by_party.items():
        expected = sum(int(r[6]) for r in rows if r[1] == party)
        assert sum(buckets.values()) == expected
    for bucket in BUCKETS:
        assert result.total[bucket] == sum(b[bucket] for b in result.by_party.values())
    assert actual_aging(result) == expected_aging(invoices, settlements, AS_OF)


@given(st.integers(min_value=-5000, max_value=5000))
def test_bucket_function_agrees_with_the_independent_one(days: int) -> None:
    assert bucket_of(days) == bucket_name(days)


@pytest.mark.parametrize("days", [-1, 0, 1, 30, 31, 60, 61, 90, 91])
def test_independent_bucket_function_on_the_edges(days: int) -> None:
    names = {-1: "CURRENT", 0: "CURRENT", 1: "D1_30", 30: "D1_30", 31: "D31_60"}
    names |= {60: "D31_60", 61: "D61_90", 90: "D61_90", 91: "OVER_90"}
    assert bucket_name(days) == names[days]


@given(st.integers(min_value=-5000, max_value=5000))
def test_every_day_count_has_one_bucket(days: int) -> None:
    matches = [
        name
        for name, low, high in (
            ("CURRENT", -(10**9), 0),
            ("D1_30", 1, 30),
            ("D31_60", 31, 60),
            ("D61_90", 61, 90),
            ("OVER_90", 91, 10**9),
        )
        if low <= days <= high
    ]
    assert matches == [bucket_of(days)]


def test_dates_at_the_ends_of_the_range() -> None:
    old = Invoice("I1", "C-1", date.min, date.min, 500)
    result = age_invoices((old,), (), date.max)
    assert result.total["OVER_90"] == 500
    future = Invoice("I2", "C-1", date.min, date.max, 300)
    assert age_invoices((future,), (), date.min).total["CURRENT"] == 300
