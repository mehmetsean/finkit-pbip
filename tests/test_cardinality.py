import csv
import importlib.util
from datetime import date
from pathlib import Path

import pytest
from synthbiz.generate import Params, generate
from synthbiz.io import write_dataset

from finkit.build import build_tables
from finkit.cardinality import add_computed, column_counts, relationship_counts
from finkit.io import load_inputs, load_statement_map
from finkit.tmdlread import Relationship, read_model
from helpers import MAP, write_source

ROOT = Path(__file__).resolve().parent.parent
MODEL = read_model(ROOT / "model" / "FinKit.SemanticModel" / "definition")


def load_script() -> object:
    path = ROOT / "scripts" / "reproduce_performance.py"
    spec = importlib.util.spec_from_file_location("reproduce_performance", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run(script: object, args: list[str]) -> int:
    return script.main(["x", *args])  # type: ignore[attr-defined,no-any-return]


def test_column_counts_by_hand() -> None:
    table = (("id", "side"), [("1", "a"), ("2", "a"), ("3", "")])
    assert column_counts(table) == [("id", 3), ("side", 2)]
    assert column_counts((("id",), [])) == [("id", 0)]


def test_relationship_counts_by_hand() -> None:
    tables = {
        "F.csv": (("k",), [("a",), ("a",), ("b",), ("z",), ("z",)]),
        "D.csv": (("k",), [("a",), ("b",), ("c",)]),
    }
    link = Relationship("F.k", "D.k", "many", "one", "single", True)
    assert relationship_counts(link, tables) == (5, 3, 3, 3, 1)


def test_computed_columns_follow_the_m_rules_by_hand() -> None:
    tables = {
        "DimDate.csv": (("year", "month"), [("2025", "7")]),
        "FactBudget.csv": (("period",), [("2025-07",)]),
    }
    full = add_computed(tables)
    assert full["DimDate.csv"] == (
        ("year", "month", "fiscal_year", "fiscal_month"),
        [("2025", "7", "2025", "7")],
    )
    assert full["FactBudget.csv"] == (
        ("period", "period_start"),
        [("2025-07", "2025-07-01")],
    )
    path = ROOT / "model" / "FinKit.SemanticModel" / "definition" / "expressions.tmdl"
    assert "expression FiscalStartMonth = 1 meta" in path.read_text("utf-8")


def test_generated_columns_match_the_model_and_the_raw_files(tmp_path: Path) -> None:
    write_dataset(
        generate(Params(seed=42, months=12, budget_and_cash_flow=True)), tmp_path
    )
    script = load_script()
    tables = script.build(tmp_path)  # type: ignore[attr-defined]
    data = [t for t in MODEL.tables if f"{t.name}.csv" in tables]
    assert len(data) == 11
    for t in data:
        assert set(tables[f"{t.name}.csv"][0]) == {c.name for c in t.columns}
    with (tmp_path / "journal_lines.csv").open(newline="", encoding="utf-8") as f:
        raw = list(csv.DictReader(f))
    counts = dict(column_counts(tables["FactGL.csv"]))
    assert len(tables["FactGL.csv"][1]) == len(raw) > 0
    assert counts["line_id"] == len(raw)
    assert counts["account_id"] == len({r["account_id"] for r in raw})
    assert counts["posting_date"] == len({r["posting_date"] for r in raw})
    assert max(tables, key=lambda n: len(tables[n][1])) == "FactGL.csv"
    for link in MODEL.relationships:
        rows, used, one_rows, one_distinct, lost = relationship_counts(link, tables)
        assert rows > 0 and used > 0
        assert one_rows == one_distinct
        assert lost == 0


def test_old_open_items_change_when_the_as_of_date_moves(tmp_path: Path) -> None:
    inputs = load_inputs(write_source(tmp_path / "src"))
    path = tmp_path / "map.csv"
    path.write_text(MAP, encoding="utf-8")
    rows = load_statement_map(path)
    first = min(r.settle_date for r in inputs.ar_receipts)
    before = build_tables(inputs, rows, date.fromordinal(first.toordinal() - 1))
    after = build_tables(inputs, rows, first)
    old = {r[0]: r for r in before["FactAROpen.csv"][1]}
    changed = [
        r for r in after["FactAROpen.csv"][1] if r[0] in old and r[-1] != old[r[0]][-1]
    ]
    assert changed
    assert all(r[2] == old[r[0]][2] and r[2] < first.isoformat() for r in changed)


@pytest.mark.parametrize(
    "name", ["line_id", "je_id", "period", "debit_cents", "credit_cents"]
)
def test_named_ledger_columns_are_read_by_no_dax_or_report(name: str) -> None:
    measures = [m.expression for t in MODEL.tables for m in t.measures]
    filters = [p.filter for r in MODEL.roles for p in r.permissions]
    queries = [p.read_text("utf-8") for p in (ROOT / "queries").glob("*.dax")]
    assert len(measures) == 24 and len(queries) == 20 and filters
    for text in (*measures, *filters, *queries):
        assert f"FactGL[{name}]" not in text
    for link in MODEL.relationships:
        assert f"FactGL.{name}" not in (link.from_column, link.to_column)
    report = list((ROOT / "model" / "FinKit.Report").rglob("*.json"))
    assert report
    assert all('"FactGL"' not in p.read_text("utf-8") for p in report)


@pytest.mark.parametrize("change", ["none", "number", "extra row"])
def test_the_check_mode_compares_the_note(
    change: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    script = load_script()
    text = (ROOT / "docs" / "performance.md").read_text("utf-8")
    last = next(x for x in text.splitlines() if x.startswith("| FactAPOpen | 217 |"))
    bad = {
        "none": text,
        "number": text.replace("| FactAPOpen | 217 |", "| FactAPOpen | 218 |"),
        "extra row": text.replace(last, last + "\n| Extra | 1 | id 1 |"),
    }[change]
    assert (bad == text) == (change == "none")
    copy = tmp_path / "performance.md"
    copy.write_text(bad, encoding="utf-8")
    monkeypatch.setattr(script, "DOC", copy)
    code = 0 if change == "none" else 1
    assert run(script, [str(tmp_path / "out"), "--check"]) == code
    assert ("check: PASS" if code == 0 else "check: FAIL") in capsys.readouterr().out


@pytest.mark.parametrize("args", [[], ["a", "b"], ["a", "--fast"]])
def test_wrong_arguments_print_the_usage(
    args: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(load_script(), args) == 2
    assert capsys.readouterr().err.startswith("usage: ")
