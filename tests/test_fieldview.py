import json
import re
from dataclasses import replace
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from finkit.compare import Files, load_expected
from finkit.daxspec import QUERIES
from finkit.fieldparam import NOTE, FieldRow, row_text
from finkit.fieldview import DERIVED, NONE, STORED, Choice, choose
from finkit.tmdlread import Model, read_model

ROOT = Path(__file__).resolve().parent.parent
MODEL = read_model(ROOT / "model" / "FinKit.SemanticModel" / "definition")
GOLDEN = ROOT / "tests" / "golden" / "seed-42.json"
AGING = [
    "scope",
    "party_id",
    "current_cents",
    "d1_30_cents",
    "d31_60_cents",
    "d61_90_cents",
    "over_90_cents",
]
BUDGET = [
    "period",
    "line_id",
    "actual_cents",
    "budget_cents",
    "variance_cents",
    "variance_bp",
]
SMALL: Files = {
    "statements.csv": (
        ["statement", "line_id", "period", "amount_cents"],
        [
            ["PL", "REV", "2024-01", "100"],
            ["PL", "REV", "2025-01", "130"],
            ["PL", "REV", "2025-02", "7"],
        ],
    ),
    "cash_flow.csv": (["period", "net_change_cents"], [["2025-01", "5"]]),
    "aging_ar.csv": (AGING, []),
    "aging_ap.csv": (AGING, []),
    "budget_vs_actual.csv": (
        BUDGET,
        [
            ["2025-01", "REV", "130", "100", "30", "3000"],
            ["2025-02", "REV", "7", "0", "7", ""],
        ],
    ),
    "identities.csv": (
        ["name", "status"],
        [
            ["assets equal liabilities plus equity plus current earnings", "PASS"],
            ["cash flow equals the change in cash", "SKIP"],
        ],
    ),
    "as_of.csv": (["as_of", "last_posting_date"], [["2025-02-28", "2025-02-28"]]),
}


def fails(message: str) -> pytest.RaisesExc:
    return pytest.raises(ValueError, match=f"^{re.escape(message)}$")


def with_rows(*rows: FieldRow) -> Model:
    table = next(t for t in MODEL.tables if t.name == "MetricSelector")
    body = ",\n".join(f"    {row_text(r)}" for r in rows)
    part = replace(table.partitions[0], source="{\n" + body + "\n}")
    made = replace(table, partitions=(part,))
    return replace(MODEL, tables=tuple(made if t is table else t for t in MODEL.tables))


def pick(label: str, files: Files = SMALL, month: int = 1) -> Choice:
    return choose(MODEL, "MetricSelector", label, files, month)


def test_actual_by_hand() -> None:
    assert pick("Actual") == Choice(
        "Actual",
        "DimStatementLine",
        "Actual",
        STORED,
        {("REV", "2025-01"): 130, ("REV", "2025-02"): 7},
    )


def test_budget_by_hand() -> None:
    found = pick("Budget")
    assert (found.measure, found.source) == ("Budget", STORED)
    assert found.series == {("REV", "2025-01"): 100, ("REV", "2025-02"): 0}


def test_variance_percent_keeps_a_blank_by_hand() -> None:
    found = pick("Variance percent")
    assert (found.measure, found.source) == ("Variance Percent", STORED)
    assert found.series == {("REV", "2025-01"): 3000, ("REV", "2025-02"): None}


def test_prior_year_is_derived_by_hand() -> None:
    found = pick("Prior year")
    assert (found.measure, found.source) == ("Prior Year", DERIVED)
    assert found.series == {
        ("REV", "2024-01"): 0,
        ("REV", "2025-01"): 100,
        ("REV", "2025-02"): 0,
    }


@pytest.mark.parametrize(
    ("month", "values"),
    [(1, (100, 130, 137)), (2, (100, 130, 7))],
)
def test_the_fiscal_start_month_reaches_a_derived_series(
    month: int, values: tuple[int, int, int]
) -> None:
    model = with_rows(FieldRow("Year", "DimStatementLine", "YTD", 0))
    found = choose(model, "MetricSelector", "Year", SMALL, month)
    assert found.source == DERIVED
    periods = ("2024-01", "2025-01", "2025-02")
    assert found.series == {("REV", p): v for p, v in zip(periods, values, strict=True)}


def test_a_skipped_identity_gives_an_empty_series() -> None:
    model = with_rows(FieldRow("Tie", "FactGL", "Cash Tie Check", 0))
    found = choose(model, "MetricSelector", "Tie", SMALL)
    assert (found.source, found.series) == (DERIVED, {})


@pytest.mark.parametrize("measure", ["As Of Date", "Leaf Balance"])
def test_a_measure_without_a_reference_says_so(measure: str) -> None:
    model = with_rows(FieldRow("Hidden", "factgl", measure.upper(), 0))
    assert choose(model, "MetricSelector", "Hidden", SMALL) == Choice(
        "Hidden", "FactGL", measure, NONE, None
    )


def test_the_three_source_words() -> None:
    assert STORED == "stored in the reference output"
    assert DERIVED == "derived from the reference output"
    assert NONE == "the Python reference has no value for this measure"


def golden_column(name: str) -> dict[tuple[str, str], int | None]:
    data = json.loads(GOLDEN.read_text("utf-8"))["files"]["budget_vs_actual.csv"]
    at = data["header"].index
    return {
        (r[at("line_id")], r[at("period")]): int(r[at(name)]) if r[at(name)] else None
        for r in data["rows"]
    }


@pytest.mark.parametrize(
    ("label", "column"),
    [
        ("Actual", "actual_cents"),
        ("Budget", "budget_cents"),
        ("Variance percent", "variance_bp"),
    ],
)
def test_the_stored_series_are_the_golden_columns(label: str, column: str) -> None:
    found = pick(label, load_expected(GOLDEN))
    wanted = golden_column(column)
    assert len(wanted) > 20
    assert found.series == wanted


def test_the_golden_prior_year_is_the_amount_of_the_year_before() -> None:
    data = json.loads(GOLDEN.read_text("utf-8"))["files"]["statements.csv"]
    found = pick("Prior year", load_expected(GOLDEN)).series
    assert found is not None
    income = [r for r in data["rows"] if r[0] == "PL"]
    assert len(income) > 20
    for row in income:
        assert found[(row[1], row[3])] == 0
    assert len(found) == len(data["rows"])


def test_every_shipped_label_has_a_series() -> None:
    files = load_expected(GOLDEN)
    labels = ["Actual", "Budget", "Variance percent", "Prior year"]
    for label in labels:
        assert pick(label, files).series


@pytest.mark.parametrize(
    ("parameter", "label", "message"),
    [
        ("Nope", "Actual", "table 'Nope' is not a field parameter in the model"),
        ("FactGL", "Actual", "table 'FactGL' is not a field parameter in the model"),
        ("MetricSelector", "actual", "label 'actual' is not in 'MetricSelector'"),
        ("MetricSelector", "", "label '' is not in 'MetricSelector'"),
        ("x" * 100, "a", f"table '{'x' * 80}' is not a field parameter in the model"),
        (
            "MetricSelector",
            "\x1b" + "y" * 100,
            f"label '\\x1b{'y' * 79}' is not in 'MetricSelector'",
        ),
    ],
)
def test_a_bad_choice_is_a_clean_error(
    parameter: str, label: str, message: str
) -> None:
    with fails(message):
        choose(MODEL, parameter, label, SMALL)


@pytest.mark.parametrize("month", [0, 13, -1])
def test_a_bad_start_month(month: int) -> None:
    with fails("fiscal start month must be from 1 to 12"):
        pick("Actual", SMALL, month)


def test_the_model_checks_run_first() -> None:
    model = with_rows(FieldRow("Gone", "FactGL", "Nope", 0))
    message = (
        "field parameter 'MetricSelector': \"'FactGL'[Nope]\" is not a measure of "
        f"the model. {NOTE}"
    )
    with fails(message):
        choose(model, "MetricSelector", "Gone", SMALL)


NAMES = [(t.name, m.name) for t in MODEL.tables for m in t.measures]
PUBLIC = {q.measure for q in QUERIES}


@given(
    st.lists(st.sampled_from(NAMES), min_size=1, max_size=6, unique=True),
    st.data(),
)
def test_a_label_resolves_to_its_own_row(
    targets: list[tuple[str, str]], data: st.DataObject
) -> None:
    rows = [FieldRow(f"L{i}", t, m, 99 - i) for i, (t, m) in enumerate(targets)]
    model = with_rows(*rows)
    row = data.draw(st.sampled_from(rows))
    found = choose(model, "MetricSelector", row.label, SMALL)
    assert (found.table, found.measure) == (row.table, row.measure)
    assert (found.series is None) == (row.measure not in PUBLIC)
    assert (found.source == NONE) == (found.series is None)


@given(
    st.dictionaries(
        st.tuples(st.sampled_from("ABC"), st.integers(1, 12)),
        st.integers(-(10**15), 10**15),
        max_size=12,
    )
)
def test_the_actual_series_is_the_budget_file(
    cells: dict[tuple[str, int], int],
) -> None:
    rows = [
        [f"2025-{month:02d}", line, str(value), "0", str(value), ""]
        for (line, month), value in cells.items()
    ]
    files = {**SMALL, "budget_vs_actual.csv": (BUDGET, rows)}
    assert pick("Actual", files).series == {
        (line, f"2025-{month:02d}"): value for (line, month), value in cells.items()
    }
