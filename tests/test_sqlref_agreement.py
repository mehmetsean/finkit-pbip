import re
from dataclasses import replace
from datetime import date, timedelta

import pytest
from hypothesis import find, given, settings

from finkit.layout import Layout, build_layout
from finkit.model import BudgetLine, Inputs, Invoice, JournalLine, Settlement
from finkit.reference import reference
from finkit.refout import REFERENCE_FILES, reference_tables
from finkit.sqlref import Table, sql_reference_tables
from test_reference_properties import ACCOUNTS, EDGES, LINES, MAP, cases, ledgers

LAYOUT = build_layout(LINES, EDGES, MAP)
LAST = date(2025, 12, 31)
Tables = dict[str, Table]


def both(
    inputs: Inputs, as_of: date | None = LAST, layout: Layout = LAYOUT
) -> tuple[Tables, Tables]:
    ref = reference(inputs, MAP, layout.lines, layout.edges, as_of)
    return reference_tables(ref), sql_reference_tables(inputs, MAP, layout, as_of)


def statuses(tables: Tables) -> list[str]:
    return [row[1] for row in tables["identities.csv"][1]]


def pair(day: date, debit: str, credit: str, cents: int, n: int) -> list[JournalLine]:
    return [
        JournalLine(f"D{n}", f"JE-{n}", day, debit, cents, 0),
        JournalLine(f"C{n}", f"JE-{n}", day, credit, 0, cents),
    ]


def test_the_file_names_and_order_match() -> None:
    sql = sql_reference_tables(Inputs(accounts=ACCOUNTS), MAP, LAYOUT, LAST)
    assert tuple(sql) == REFERENCE_FILES


def test_an_empty_ledger_agrees() -> None:
    python, sql = both(Inputs(accounts=ACCOUNTS))
    assert sql == python
    assert set(statuses(sql)) == {"SKIP"}


@given(cases())
@settings(max_examples=150, deadline=None)
def test_python_and_sql_agree_on_every_output(case: tuple[Inputs, date]) -> None:
    inputs, as_of = case
    python, sql = both(inputs, as_of)
    assert sql == python


@given(ledgers())
@settings(max_examples=40, deadline=None)
def test_the_default_as_of_date_agrees(inputs: Inputs) -> None:
    if not inputs.journal_lines:
        with pytest.raises(
            ValueError,
            match="^" + re.escape("no journal lines: give an as-of date") + "$",
        ):
            sql_reference_tables(inputs, MAP, LAYOUT, None)
        return
    python, sql = both(inputs, None)
    assert sql == python


def test_the_generator_reaches_rich_cases() -> None:
    def rich(case: tuple[Inputs, date]) -> bool:
        inputs, as_of = case
        python, _ = both(inputs, as_of)
        return (
            len(inputs.ar_invoices) > 1
            and len(inputs.ap_invoices) > 0
            and len(inputs.budget_lines) > 1
            and statuses(python).count("PASS") == 8
        )

    found = find(cases(), rich, settings=settings(max_examples=600, deadline=None))
    python, sql = both(*found)
    assert sql == python


def test_an_unbalanced_entry_fails_the_same_way() -> None:
    lines = (
        JournalLine("A", "JE-2", date(2025, 1, 5), "1000", 500, 0),
        JournalLine("B", "JE-1", date(2025, 2, 5), "4000", 0, 300),
        JournalLine("C", "JE-1", date(2025, 2, 6), "1000", 100, 0),
    )
    python, sql = both(Inputs(accounts=ACCOUNTS, journal_lines=lines))
    assert statuses(python).count("FAIL") >= 2
    assert sql == python


def test_many_failures_are_cut_the_same_way() -> None:
    lines = tuple(
        JournalLine(f"L{n}", f"JE-{n}", date(2025, 1, 5), "1000", 100, 0)
        for n in range(8)
    )
    python, sql = both(Inputs(accounts=ACCOUNTS, journal_lines=lines))
    assert python["identities.csv"][1][0][2].endswith("; and 3 more")
    assert sql == python


def test_a_wrong_layout_total_fails_the_same_way() -> None:
    edges = tuple(replace(e, sign=1) if e.child_id == "ACCUM_DEP" else e for e in EDGES)
    layout = build_layout(LINES, edges, MAP)
    lines = pair(date(2025, 1, 5), "1000", "1590", 700, 0)
    python, sql = both(
        Inputs(accounts=ACCOUNTS, journal_lines=tuple(lines)), LAST, layout
    )
    assert python["identities.csv"][1][2][1] == "FAIL"
    assert python["identities.csv"][1][2][2] == "TOTAL_ASSETS 2025-01"
    assert sql == python


def test_a_layout_without_total_lines_skips_the_same_way() -> None:
    leaves = [x for x in LINES if x.line_id not in {e.parent_id for e in EDGES}]
    keep = {"NET_INCOME", "REVENUE", "RENT", "DEPRECIATION"}
    chosen = tuple(x for x in LINES if x.line_id in keep or x in leaves)
    edges = tuple(e for e in EDGES if e.parent_id == "NET_INCOME")
    layout = build_layout(chosen, edges, MAP)
    lines = pair(date(2025, 1, 5), "1000", "4000", 700, 0)
    python, sql = both(
        Inputs(accounts=ACCOUNTS, journal_lines=tuple(lines)), LAST, layout
    )
    assert python["identities.csv"][1][2][1] == "SKIP"
    assert sql == python


def test_a_chart_without_a_cash_role_agrees() -> None:
    accounts = tuple(replace(a, role="") if a.role == "CASH" else a for a in ACCOUNTS)
    lines = pair(date(2025, 1, 5), "1000", "4000", 700, 0)
    python, sql = both(Inputs(accounts=accounts, journal_lines=tuple(lines)))
    assert python["identities.csv"][1][3][2] == "no account with role CASH"
    assert sql == python


def test_a_period_with_budget_only_agrees() -> None:
    lines = pair(date(2025, 1, 5), "1000", "4000", 700, 0)
    budget = (
        BudgetLine("B1", "2025-01", "4000", 900),
        BudgetLine("B2", "2025-07", "5000", 250),
        BudgetLine("B3", "2025-07", "1000", 999),
    )
    inputs = Inputs(accounts=ACCOUNTS, journal_lines=tuple(lines), budget_lines=budget)
    python, sql = both(inputs)
    rows = python["budget_vs_actual.csv"][1]
    assert len(rows) == 2 * 4
    assert {r[0] for r in rows} == {"2025-01", "2025-07"}
    assert sql == python


@pytest.mark.parametrize(
    ("budget", "actual", "bp"),
    [(300, 100, "-6667"), (300, 400, "3333"), (200, 201, "50"), (-3, 0, "10000")],
)
def test_the_variance_rounds_half_away_from_zero_in_both(
    budget: int, actual: int, bp: str
) -> None:
    lines = pair(date(2025, 1, 5), "1000", "4000", actual, 0) if actual else []
    lines += pair(date(2025, 1, 6), "1000", "1000", 1, 1)
    inputs = Inputs(
        accounts=ACCOUNTS,
        journal_lines=tuple(lines),
        budget_lines=(BudgetLine("B1", "2025-01", "4000", budget),),
    )
    python, sql = both(inputs)
    revenue = [r for r in python["budget_vs_actual.csv"][1] if r[1] == "REVENUE"]
    assert revenue[0][-1] == bp
    assert sql == python


@pytest.mark.parametrize("days", [-1, 0, 1, 30, 31, 60, 61, 90, 91])
def test_the_bucket_edges_agree(days: int) -> None:
    due = date(2025, 3, 1)
    invoices = (Invoice("I1", "C-1", date(2025, 1, 1), due, 1000),)
    receipts = (Settlement("S1", "I1", date(2025, 2, 1), 400),)
    lines = pair(date(2025, 1, 5), "1000", "4000", 5, 0)
    inputs = Inputs(
        accounts=ACCOUNTS,
        journal_lines=tuple(lines),
        ar_invoices=invoices,
        ar_receipts=receipts,
    )
    python, sql = both(inputs, due + timedelta(days=days))
    party, total = python["aging_ar.csv"][1]
    assert party[1] == "C-1"
    assert party[-1] == total[-1] == "600"
    assert sql == python
