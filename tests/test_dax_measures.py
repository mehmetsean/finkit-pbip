# Text only.
import importlib.util
import operator
import re
from pathlib import Path
from types import ModuleType

from hypothesis import given
from hypothesis import strategies as st

from finkit.aging import BUCKETS, bucket_of
from finkit.budget import variance_bp
from finkit.cashflow import SECTIONS
from finkit.daxspec import BUCKETS as DAX_BUCKETS
from finkit.daxspec import COLUMNS, QUERIES, render
from finkit.model import RESULT_TYPES
from finkit.tmdlread import Measure, Model, read_model

ROOT = Path(__file__).resolve().parent.parent
DEFINITION = ROOT / "model" / "FinKit.SemanticModel" / "definition"
MODEL = read_model(DEFINITION)
MEASURES = {m.name: m for t in MODEL.tables for m in t.measures}
HIDDEN = {"Leaf Activity", "Leaf Balance", "Leaf Budget", "As Of Date"}
COLUMN_REF = re.compile(r"(\w+)\[(\w+)\]")
MEASURE_REF = re.compile(r"(?<![\w\]])\[([^\]]+)\]")
BANNED = re.compile(r"/|DIVIDE|ROUND|FORMAT|(?<![A-Z])VALUE\(|CONVERT|CURRENCY")


def make_queries() -> ModuleType:
    path = ROOT / "scripts" / "make_queries.py"
    spec = importlib.util.spec_from_file_location("make_queries", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def columns_of(model: Model) -> set[tuple[str, str]]:
    return {(t.name, c.name) for t in model.tables for c in t.columns}


def check_references(text: str, label: str, alias: str = "") -> None:
    known = columns_of(MODEL)
    found = COLUMN_REF.findall(text)
    for table, column in found:
        assert (table, column) in known, (label, table, column)
    for name in MEASURE_REF.findall(text):
        assert name in MEASURES or name == alias, (label, name)


def test_every_measure_is_in_its_table_with_a_format() -> None:
    where = {t.name: [m.name for m in t.measures] for t in MODEL.tables if t.measures}
    assert where["DimStatementLine"] == [
        "Statement Amount",
        "Actual",
        "Budget",
        "Variance",
        "Variance Percent",
        "YTD",
        "Prior Year",
    ]
    assert where["FactAROpen"] == [f"AR {b}" for b in DAX_BUCKETS]
    assert where["FactAPOpen"] == [f"AP {b}" for b in DAX_BUCKETS]
    assert len(MEASURES) == sum(len(v) for v in where.values()) == 24
    for measure in MEASURES.values():
        assert measure.format_string != "", measure.name
        assert measure.expression.strip() != "", measure.name


def test_public_measures_are_the_queried_ones() -> None:
    public = {m.name for m in MEASURES.values() if not m.hidden}
    assert public == {q.measure for q in QUERIES}
    assert {m.name for m in MEASURES.values() if m.hidden} == HIDDEN
    assert len(QUERIES) == 20


def test_expressions_use_no_division_or_rounding_of_money() -> None:
    assert BANNED.search("a / b") is not None
    assert BANNED.search("SELECTEDVALUE(x)") is None
    for measure in MEASURES.values():
        assert BANNED.search(measure.expression) is None, measure.name


def test_every_reference_in_a_measure_exists() -> None:
    seen = 0
    for measure in MEASURES.values():
        check_references(measure.expression, measure.name)
        seen += len(MEASURE_REF.findall(measure.expression))
    assert seen > 10


def test_every_reference_in_a_query_exists_and_the_output_has_four_columns() -> None:
    for query in QUERIES:
        text = (ROOT / "queries" / f"{query.stem}.dax").read_text(encoding="utf-8")
        check_references(text, query.stem, "value")
        assert f'"measure", "{query.measure}"' in text
        assert f"[{query.measure}]" in text
        names = re.findall(r'^\s+"(\w+)", ', text.split("SELECTCOLUMNS(")[-1], re.M)
        assert names[-4:] == list(COLUMNS), query.stem


def test_query_files_are_what_the_script_writes() -> None:
    folder = ROOT / "queries"
    assert sorted(p.name for p in folder.iterdir()) == sorted(
        [*(f"{q.stem}.dax" for q in QUERIES), "NOTICE.txt"]
    )
    assert make_queries().FOLDER == folder
    for query in QUERIES:
        path = folder / f"{query.stem}.dax"
        assert path.read_bytes() == render(query).encode("utf-8")


def test_sets_in_the_measures_match_the_python_reference() -> None:
    flow = MEASURES["Cash Flow Net Change"].expression
    sets = [set(re.findall(r'"(\w+)"', x)) for x in re.findall(r"IN \{([^}]*)\}", flow)]
    assert sets[0] == set(RESULT_TYPES)
    assert sets[2] == set(SECTIONS)
    assert sets[1] == {"ASSET", "LIABILITY", "EQUITY"}
    assert 'DimAccount[role] = "CASH"' in MEASURES["Cash Tie Check"].expression


CONDITION = re.compile(r"\[due_date\] (<|>=) AsOf(?: - (\d+))?")
OPERATORS = {"<": operator.lt, ">=": operator.ge}
AGING_NAMES = dict(zip(DAX_BUCKETS, BUCKETS, strict=True))
AS_OF = 100000


def dax_bucket(prefix: str, measures: dict[str, Measure], days: int) -> list[str]:
    due = AS_OF - days
    hit = []
    for label, name in AGING_NAMES.items():
        text = measures[f"{prefix} {label}"].expression
        found = CONDITION.findall(text)
        assert len(found) >= 1
        if all(OPERATORS[o](due, AS_OF - int(n or 0)) for o, n in found):
            hit.append(name)
    return hit


def test_aging_conditions_give_the_bucket_of_the_python_reference() -> None:
    for prefix in ("AR", "AP"):
        for days in range(-40, 160):
            assert dax_bucket(prefix, MEASURES, days) == [bucket_of(days)], days
    for days in (0, 1, 30, 31, 60, 61, 90, 91):
        assert dax_bucket("AR", MEASURES, days) == [bucket_of(days)]


def test_the_aging_check_sees_a_moved_boundary() -> None:
    old = MEASURES["AR 1 to 30"]
    moved = Measure(old.name, old.expression.replace("- 30", "- 31"), "", False)
    changed = {**MEASURES, old.name: moved}
    assert dax_bucket("AR", changed, 31) != [bucket_of(31)]


def dax_percent(variance: int, budget: int) -> int | None:
    if budget == 0:
        return None
    sign = (variance > 0) - (variance < 0)
    top = 2 * abs(variance) * 10000 + abs(budget)
    return sign * (top // (2 * abs(budget)))


def test_variance_percent_text_is_the_formula_tested_below() -> None:
    text = MEASURES["Variance Percent"].expression
    assert "SIGN(V) * QUOTIENT(2 * ABS(V) * 10000 + ABS(B), 2 * ABS(B))" in text
    assert "ISBLANK(B) || B = 0" in text


def test_variance_percent_by_hand() -> None:
    assert dax_percent(1, 3) == 3333
    assert dax_percent(-1, 3) == -3333
    assert dax_percent(1, 20000) == 1
    assert dax_percent(-1, 20000) == -1
    assert dax_percent(1, 40000) == 0
    assert dax_percent(1, -20000) == 1
    assert dax_percent(0, 7) == 0
    assert dax_percent(5, 0) is None


@given(st.integers(-(10**12), 10**12), st.integers(-(10**12), 10**12))
def test_variance_percent_formula_equals_the_reference(
    variance: int, budget: int
) -> None:
    assert dax_percent(variance, budget) == variance_bp(variance, budget)


def test_statement_amount_uses_balance_for_bs_and_activity_for_pl() -> None:
    text = " ".join(MEASURES["Statement Amount"].expression.split())
    assert 'IF(RELATED(DimStatementLine[statement]) = "BS", [Leaf Balance]' in text
    assert "[Leaf Activity])" in text
    assert "SUMX( BridgeLeaf, BridgeLeaf[factor]" in text


def test_aging_measures_ignore_the_date_filter() -> None:
    for prefix in ("AR", "AP"):
        for label in DAX_BUCKETS:
            text = MEASURES[f"{prefix} {label}"].expression
            assert "REMOVEFILTERS(DimDate)" in text, (prefix, label)


def test_the_model_has_24_measures_20_public_and_4_hidden() -> None:
    every = [m for t in MODEL.tables for m in t.measures]
    assert len(every) == 24
    assert sum(1 for m in every if not m.hidden) == 20
    assert sorted(m.name for m in every if m.hidden) == sorted(HIDDEN)
