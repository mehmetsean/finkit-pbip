import csv
import json
import re
from dataclasses import replace
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st
from synthbiz.generate import Params, generate
from synthbiz.io import write_dataset

from finkit.cli import main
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


def test_prior_year_of_two_years_with_a_balance_sheet_by_hand() -> None:
    rows = [
        ["PL", "REV", "2024-01", "100"],
        ["PL", "REV", "2024-02", "40"],
        ["PL", "REV", "2025-01", "130"],
        ["PL", "REV", "2025-02", "7"],
        ["BS", "CASH", "2024-01", "500"],
        ["BS", "CASH", "2024-03", "800"],
        ["BS", "CASH", "2025-02", "900"],
        ["BS", "CASH", "2025-03", "950"],
    ]
    files = {**SMALL, "statements.csv": (SMALL["statements.csv"][0], rows)}
    assert pick("Prior year", files).series == {
        ("REV", "2024-01"): 0,
        ("REV", "2024-02"): 0,
        ("REV", "2025-01"): 100,
        ("REV", "2025-02"): 40,
        ("CASH", "2024-01"): 0,
        ("CASH", "2024-03"): 0,
        ("CASH", "2025-02"): 500,
        ("CASH", "2025-03"): 800,
    }


def test_the_prior_year_of_a_two_year_ledger(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    write_dataset(
        generate(Params(seed=42, months=24, budget_and_cash_flow=True)), source
    )
    out = tmp_path / "out"
    mapping = ROOT / "mapping"
    args = ["reference", str(source), "--map", str(mapping / "statement_map.csv")]
    args += ["--layout", str(mapping / "layout.csv")]
    args += ["--bridge", str(mapping / "bridge.csv"), "--out", str(out)]
    assert main(args) == 0
    with (out / "statements.csv").open(newline="", encoding="utf-8") as f:
        raw = list(csv.DictReader(f))
    amounts = {(r["line_id"], r["period"]): int(r["amount_cents"]) for r in raw}
    found = pick("Prior year", load_expected(out)).series
    assert found is not None and len(found) == len(amounts)
    nonzero = {"PL": 0, "BS": 0}
    for row in raw:
        line, period = row["line_id"], row["period"]
        before = f"{int(period[:4]) - 1}{period[4:]}"
        wanted = amounts.get((line, before), 0)
        assert found[(line, period)] == wanted, (line, period)
        nonzero[row["statement"]] += wanted != 0
    assert nonzero["PL"] > 12 and nonzero["BS"] > 12


SOURCES = {
    "Statement Amount": "stored",
    "YTD": "derived",
    "Prior Year": "derived",
    "Actual": "stored",
    "Budget": "stored",
    "Variance": "stored",
    "Variance Percent": "stored",
    "Balance Check": "derived",
    "Cash Flow Net Change": "stored",
    "Cash Tie Check": "derived",
    "AR Current": "stored",
    "AR 1 to 30": "stored",
    "AR 31 to 60": "stored",
    "AR 61 to 90": "stored",
    "AR Over 90": "stored",
    "AP Current": "stored",
    "AP 1 to 30": "stored",
    "AP 31 to 60": "stored",
    "AP 61 to 90": "stored",
    "AP Over 90": "stored",
}


def test_the_source_list_covers_every_public_measure() -> None:
    public = {m.name for t in MODEL.tables for m in t.measures if not m.hidden}
    assert set(SOURCES) == public and len(public) == 20


@pytest.mark.parametrize(("measure", "word"), SOURCES.items())
def test_the_source_word_of_every_public_measure(measure: str, word: str) -> None:
    table = next(t.name for t in MODEL.tables for m in t.measures if m.name == measure)
    model = with_rows(FieldRow("L", table, measure, 0))
    found = choose(model, "MetricSelector", "L", SMALL)
    assert found.source == {"stored": STORED, "derived": DERIVED}[word]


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
        (
            "x" * 100,
            "a",
            f"table '{'x' * 76} ...' is not a field parameter in the model",
        ),
        (
            "MetricSelector",
            "\x1b" + "y" * 100,
            f"label '\\x1b{'y' * 75} ...' is not in 'MetricSelector'",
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


@pytest.mark.parametrize(
    ("measure", "identity"),
    [
        ("Balance Check", "assets equal liabilities plus equity plus current earnings"),
        ("Cash Tie Check", "cash flow equals the change in cash"),
    ],
)
def test_a_skip_identity_gives_the_empty_series_the_guide_states(
    measure: str, identity: str
) -> None:
    header, rows = SMALL["identities.csv"]
    skipped = [[name, "SKIP" if name == identity else "PASS"] for name, _ in rows]
    files = {**SMALL, "identities.csv": (header, skipped)}
    model = with_rows(FieldRow("Check", "FactGL", measure, 0))
    found = choose(model, "MetricSelector", "Check", files)
    assert (found.source, found.series) == (DERIVED, {})
    guide = (ROOT / "docs" / "mapping.md").read_text("utf-8")
    assert "is SKIP, that measure has an empty series" in guide
