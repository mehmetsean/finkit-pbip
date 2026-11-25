import csv
import re
from collections.abc import Mapping
from dataclasses import replace
from datetime import date
from fractions import Fraction
from pathlib import Path

import pytest
from hypothesis import event, given
from hypothesis import strategies as st
from synthbiz.generate import Params, generate
from synthbiz.io import write_dataset

from finkit.calcgroup import parse_calculation
from finkit.calcview import Value, apply_calc, apply_item
from finkit.io import load_bridge, load_inputs, load_layout, load_statement_map
from finkit.reference import reference
from finkit.tmdlread import CalcItem, Model, read_model

ROOT = Path(__file__).resolve().parent.parent
MODEL = read_model(ROOT / "model" / "FinKit.SemanticModel" / "definition")
S = "SELECTEDMEASURE()"
PRIOR = f"CALCULATE({S}, SAMEPERIODLASTYEAR(DimDate[date]))"
SERIES = {
    "2024-01": 100,
    "2024-02": 50,
    "2024-12": 10,
    "2025-01": 130,
    "2025-02": 0,
    "2025-03": 7,
}
PERIODS = ("2024-12", "2025-01", "2025-02", "2025-03", "2025-04")


def fails(message: str) -> pytest.RaisesExc:
    return pytest.raises(ValueError, match=f"^{re.escape(message)}$")


def run(item: str, series: Mapping[str, int] = SERIES) -> dict[str, Value]:
    return apply_item(MODEL, "TimeCalc", item, series, PERIODS)


def test_current_by_hand() -> None:
    assert run("Current") == {
        "2024-12": 10,
        "2025-01": 130,
        "2025-02": 0,
        "2025-03": 7,
        "2025-04": None,
    }


def test_year_to_date_restarts_in_january_by_hand() -> None:
    assert run("YTD") == {
        "2024-12": 160,
        "2025-01": 130,
        "2025-02": 130,
        "2025-03": 137,
        "2025-04": 137,
    }
    assert apply_item(MODEL, "TimeCalc", "YTD", {"2024-05": 1}, ("2025-01",)) == {
        "2025-01": None
    }


def test_year_to_date_adds_the_values_of_any_series() -> None:
    balance = {"2025-01": 100, "2025-02": 120}
    assert apply_item(MODEL, "TimeCalc", "YTD", balance, ("2025-02",)) == {
        "2025-02": 220
    }


def test_prior_year_by_hand() -> None:
    assert run("PriorYear") == {
        "2024-12": None,
        "2025-01": 100,
        "2025-02": 50,
        "2025-03": None,
        "2025-04": None,
    }


def test_year_over_year_percent_by_hand() -> None:
    assert run("YoYPercent") == {
        "2024-12": None,
        "2025-01": Fraction(3, 10),
        "2025-02": Fraction(-1),
        "2025-03": None,
        "2025-04": None,
    }


def test_a_zero_prior_year_gives_blank() -> None:
    series = {"2024-01": 0, "2025-01": 5}
    assert apply_item(MODEL, "TimeCalc", "YoYPercent", series, ("2025-01",)) == {
        "2025-01": None
    }


def test_a_blank_current_with_a_prior_value_is_minus_one() -> None:
    series = {"2024-01": 40}
    assert apply_item(MODEL, "TimeCalc", "YoYPercent", series, ("2025-01",)) == {
        "2025-01": Fraction(-1)
    }


def test_a_negative_prior_year_keeps_the_sign_of_the_dax_division() -> None:
    series = {"2024-01": -50, "2025-01": 50}
    assert apply_item(MODEL, "TimeCalc", "YoYPercent", series, ("2025-01",)) == {
        "2025-01": Fraction(-2)
    }


def test_dateadd_shifts_across_the_year_end() -> None:
    calc = parse_calculation(f"CALCULATE({S}, DATEADD(DimDate[date], -1, QUARTER))")
    assert apply_calc(calc, SERIES, ("2025-03", "2025-05")) == {
        "2025-03": 10,
        "2025-05": 0,
    }
    forward = parse_calculation(f"CALCULATE({S}, DATEADD(DimDate[date], 2, MONTH))")
    assert apply_calc(forward, SERIES, ("2024-12",)) == {"2024-12": 0}


def test_divide_without_a_difference() -> None:
    calc = parse_calculation(
        f"DIVIDE({S}, CALCULATE({S}, SAMEPERIODLASTYEAR(DimDate[date])))"
    )
    assert apply_calc(calc, SERIES, ("2025-01", "2025-04")) == {
        "2025-01": Fraction(13, 10),
        "2025-04": None,
    }


@pytest.mark.parametrize(
    ("expression", "series", "wanted"),
    [
        (f"DIVIDE({S}, {PRIOR})", {"2024-01": 40}, None),
        (f"DIVIDE({S} - {PRIOR}, {S})", {"2025-01": 40}, Fraction(1)),
        (f"DIVIDE({S}, {S})", {"2025-01": 0}, None),
    ],
)
def test_blank_numerator_and_blank_subtrahend(
    expression: str, series: dict[str, int], wanted: Value
) -> None:
    calc = parse_calculation(expression)
    assert apply_calc(calc, series, ("2025-01",)) == {"2025-01": wanted}


def test_a_difference_of_two_blanks_is_blank() -> None:
    calc = parse_calculation(f"DIVIDE({PRIOR} - {PRIOR}, {S})")
    assert apply_calc(calc, {"2025-01": 5}, ("2025-01",)) == {"2025-01": None}


@pytest.mark.parametrize(
    "period", ["2025-13", "2025-00", "2025-1", "25-01", "2025-01-01", "2025/01", ""]
)
def test_a_bad_period_is_refused(period: str) -> None:
    calc = parse_calculation(S)
    with fails(f"period {ascii(period)} is not YYYY-MM"):
        apply_calc(calc, {}, (period,))
    with fails(f"period {ascii(period)} is not YYYY-MM"):
        apply_calc(calc, {period: 1}, ())


def test_item_and_group_errors() -> None:
    with fails("table 'DimDate' is not a calculation group in the model"):
        apply_item(MODEL, "DimDate", "YTD", {}, ())
    with fails("table 'None' is not a calculation group in the model"):
        apply_item(MODEL, "None", "YTD", {}, ())
    with fails("calculation item 'ytd' is not in 'TimeCalc'"):
        apply_item(MODEL, "TimeCalc", "ytd", {}, ())


def with_item(expression: str) -> Model:
    tables = []
    for table in MODEL.tables:
        if table.group is not None:
            group = replace(table.group, items=(CalcItem("X", expression),))
            table = replace(table, group=group)
        tables.append(table)
    return replace(MODEL, tables=tuple(tables))


def test_the_reference_reads_the_date_table_only() -> None:
    model = with_item(f"CALCULATE({S}, DATESYTD(FactGL[posting_date]))")
    with fails("calculation item 'X': the reference reads DimDate[date] only"):
        apply_item(model, "TimeCalc", "X", {}, ())


def test_apply_item_runs_the_name_checks() -> None:
    twice = replace(MODEL, tables=(*MODEL.tables, MODEL.tables[0]))
    name = MODEL.tables[0].name
    with fails(f"model: table '{name}' appears twice"):
        apply_item(twice, "TimeCalc", "YTD", {}, ())


def test_a_model_the_checks_refuse_is_refused() -> None:
    model = with_item(f"CALCULATE({S}, DATESYTD(DimDate[nope]))")
    start = "calculation group 'TimeCalc': item 'X': "
    with fails(start + "column 'DimDate.nope' is not in the model"):
        apply_item(model, "TimeCalc", "X", {}, ())


def month_of(text: str) -> date:
    return date(int(text[:4]), int(text[5:7]), 1)


def naive(item: str, series: dict[str, int], period: str) -> Value:
    when = month_of(period)
    by_date = {month_of(k): v for k, v in series.items()}
    now = by_date.get(when)
    before = by_date.get(when.replace(year=when.year - 1))
    if item == "Current":
        return now
    if item == "YTD":
        kept = [v for d, v in by_date.items() if d.year == when.year and d <= when]
        return sum(kept) if kept else None
    if item == "PriorYear":
        return before
    if before is None or before == 0:
        return None
    return Fraction(now if now is not None else 0, before) - 1


months = st.builds(
    lambda y, m: f"{y:04d}-{m:02d}", st.integers(2020, 2023), st.integers(1, 12)
)


@given(
    st.dictionaries(months, st.integers(-5, 5) | st.integers(), max_size=40),
    st.lists(months, min_size=1, max_size=12, unique=True),
)
def test_items_agree_with_a_naive_reference(
    series: dict[str, int], periods: list[str]
) -> None:
    for item in ("Current", "YTD", "PriorYear", "YoYPercent"):
        got = apply_item(MODEL, "TimeCalc", item, series, tuple(periods))
        assert got == {p: naive(item, series, p) for p in periods}, item
        event(f"{item} blank {any(v is None for v in got.values())}")


def raw(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_revenue_items_agree_with_the_raw_journal_file(tmp_path: Path) -> None:
    write_dataset(
        generate(Params(seed=42, months=24, budget_and_cash_flow=True)), tmp_path
    )
    mapping = ROOT / "mapping"
    ref = reference(
        load_inputs(tmp_path),
        load_statement_map(mapping / "statement_map.csv"),
        load_layout(mapping / "layout.csv"),
        load_bridge(mapping / "bridge.csv"),
    )
    series = ref.amounts["REVENUE"]
    assert len(ref.periods) == 24
    accounts = {
        r["account_id"]
        for r in raw(mapping / "statement_map.csv")
        if r["line_id"] == "REVENUE"
    }
    sides = {
        r["account_id"]: r["normal_balance"]
        for r in raw(tmp_path / "chart_of_accounts.csv")
    }
    assert accounts and all(sides[a] == "CREDIT" for a in accounts)
    posted = [
        (
            date.fromisoformat(r["posting_date"]),
            int(r["credit_cents"] or 0) - int(r["debit_cents"] or 0),
        )
        for r in raw(tmp_path / "journal_lines.csv")
        if r["account_id"] in accounts
    ]

    def total(year: int, first: int, last: int) -> int:
        return sum(v for d, v in posted if d.year == year and first <= d.month <= last)

    got = {
        item: apply_item(MODEL, "TimeCalc", item, series, ref.periods)
        for item in ("Current", "YTD", "PriorYear", "YoYPercent")
    }
    years = sorted({int(p[:4]) for p in ref.periods})
    assert len(years) == 2
    for period in ref.periods:
        year, month = int(period[:4]), int(period[5:7])
        now = total(year, month, month)
        assert now > 0
        assert got["Current"][period] == now
        assert got["YTD"][period] == total(year, 1, month)
        if year == years[0]:
            assert got["PriorYear"][period] is None
            assert got["YoYPercent"][period] is None
        else:
            before = total(year - 1, month, month)
            assert got["PriorYear"][period] == before
            assert got["YoYPercent"][period] == Fraction(now - before, before)
