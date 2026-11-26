import csv
import importlib.util
import re
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
from synthbiz.generate import Params, generate
from synthbiz.io import write_dataset

from finkit.build import build_tables
from finkit.cardinality import add_computed, column_counts, relationship_counts
from finkit.io import load_inputs, load_statement_map
from finkit.notice import SAMPLE_TEXT
from finkit.tmdlread import (
    CalcItem,
    Measure,
    Model,
    Partition,
    Permission,
    Relationship,
    Role,
    Table,
    read_model,
)
from helpers import MAP, write_source

ROOT = Path(__file__).resolve().parent.parent
MODEL = read_model(ROOT / "model" / "FinKit.SemanticModel" / "definition")
DOC = (ROOT / "docs" / "performance.md").read_text("utf-8")
QUERIES = [p.read_text("utf-8") for p in (ROOT / "queries").glob("*.dax")]


def load_script(name: str = "reproduce_performance", folder: str = "scripts") -> object:
    path = ROOT / folder / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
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


@pytest.mark.parametrize(
    "table, settlements",
    [("FactAROpen", "ar_receipts"), ("FactAPOpen", "ap_payments")],
)
def test_old_open_items_change_when_the_as_of_date_moves(
    table: str, settlements: str, tmp_path: Path
) -> None:
    inputs = load_inputs(write_source(tmp_path / "src"))
    path = tmp_path / "map.csv"
    path.write_text(MAP, encoding="utf-8")
    rows = load_statement_map(path)
    first = min(r.settle_date for r in getattr(inputs, settlements))
    before = build_tables(inputs, rows, date.fromordinal(first.toordinal() - 1))
    after = build_tables(inputs, rows, first)
    header, new = after[f"{table}.csv"]
    old = {r[0]: r for r in before[f"{table}.csv"][1]}
    changed = [r for r in new if r[0] in old and r != old[r[0]]]
    assert changed
    assert all(r[2] < first.isoformat() for r in changed)
    columns = [
        name
        for i, name in enumerate(header)
        if any(r[i] != old[r[0]][i] for r in changed)
    ]
    sentence = as_of_sentence(columns)
    assert sentence in DOC
    assert sentence not in DOC.replace("settled_cents and open_cents depend", "x")
    assert sentence not in DOC.replace(
        "settled_cents and open_cents depend", "open_cents depends"
    )


def as_of_sentence(columns: list[str]) -> str:
    return (
        "FactAROpen and FactAPOpen are poor candidates by invoice_date: "
        f"{' and '.join(columns)} depend on the as-of date"
    )


def readers(model: Model, queries: list[str], name: str) -> list[str]:
    qualified = rf"(?<![\w'])(?:FactGL|'FactGL')\s*\[{name}\]"
    own = rf"{qualified}|(?<![\w'])\[{name}\]"
    texts = [
        (m.expression, t.name == "FactGL") for t in model.tables for m in t.measures
    ]
    texts += [
        (p.filter, p.table == "FactGL") for r in model.roles for p in r.permissions
    ]
    groups = [t.group for t in model.tables if t.group]
    texts += [(i.expression, True) for g in groups for i in g.items]
    parts = [p for t in model.tables for p in t.partitions]
    texts += [(p.source, True) for p in parts if p.kind == "calculated"]
    texts += [(q, False) for q in queries]
    found = [
        x
        for x, mine in texts
        if re.search(own if mine else qualified, x, re.IGNORECASE)
    ]
    for link in model.relationships:
        ends = (link.from_column, link.to_column)
        found += [end for end in ends if end == f"FactGL.{name}"]
    return found


def test_the_unused_ledger_columns_are_read_by_no_dax_or_report() -> None:
    measures = [m for t in MODEL.tables for m in t.measures]
    assert len(measures) == 24 and len(QUERIES) == 20 and MODEL.roles
    report = list((ROOT / "model" / "FinKit.Report").rglob("*.json"))
    assert report
    assert all('"FactGL"' not in p.read_text("utf-8") for p in report)
    ledger = next(t for t in MODEL.tables if t.name == "FactGL")
    unused = [c.name for c in ledger.columns if not readers(MODEL, QUERIES, c.name)]
    assert unused == ["line_id", "je_id", "period", "debit_cents", "credit_cents"]
    sentence = (
        "No measure, query file, role filter, calculation item, field parameter row, "
        "relationship or report visual uses FactGL "
        f"{', '.join(unused[:-1])} or {unused[-1]}."
    )
    assert sentence in DOC


def planted(kind: str, text: str) -> tuple[Model, list[str]]:
    measure = Measure("Planted", text, "0", False)
    if kind in ("FactGL", "DimDate"):
        tables = tuple(
            replace(t, measures=(*t.measures, measure)) if t.name == kind else t
            for t in MODEL.tables
        )
        return replace(MODEL, tables=tables), QUERIES
    if kind == "item":
        group = next(t.group for t in MODEL.tables if t.group)
        assert group is not None
        more = replace(group, items=(*group.items, CalcItem("Planted", text)))
        table = Table("Planted", (), (), group=more)
        return replace(MODEL, tables=(*MODEL.tables, table)), QUERIES
    if kind == "field":
        part = Partition("Planted", "calculated", "import", text)
        table = Table("Planted", (), (), partitions=(part,))
        return replace(MODEL, tables=(*MODEL.tables, table)), QUERIES
    if kind == "role":
        role = Role("Planted", (Permission("FactGL", text),))
        return replace(MODEL, roles=(*MODEL.roles, role)), QUERIES
    return MODEL, [*QUERIES, text]


@pytest.mark.parametrize(
    "kind, text",
    [
        ("DimDate", "SUM(FactGL[period])"),
        ("DimDate", "SUM('FactGL'[period])"),
        ("DimDate", "SUM(factgl [Period])"),
        ("FactGL", "COUNTROWS(VALUES([period]))"),
        ("item", "CALCULATE(SELECTEDMEASURE(), VALUES([period]))"),
        ("field", "(\"x\", NAMEOF('FactGL'[period]), 4)"),
        ("field", '("x", NAMEOF([period]), 4)'),
        ("role", '[period] = "x"'),
        ("query", "EVALUATE VALUES('FactGL'[period])"),
    ],
)
def test_a_planted_use_of_a_ledger_column_is_found(kind: str, text: str) -> None:
    assert readers(*planted(kind, text), "period")


def test_another_tables_column_of_the_same_name_is_not_a_use() -> None:
    for text in ("VALUES([period])", "VALUES(DimDate[period])"):
        assert readers(*planted("DimDate", text), "period") == []


@pytest.mark.parametrize("change", ["none", "number", "extra row"])
def test_the_check_mode_compares_the_note(
    change: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    script = load_script()
    text = DOC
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


def test_the_output_carries_the_notice(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    assert run(load_script(), [str(out)]) == 0
    assert (out / "NOTICE.txt").read_text("utf-8") == SAMPLE_TEXT
    assert (out / "cardinality.md").read_text("utf-8").endswith("\n" + SAMPLE_TEXT)
    assert SAMPLE_TEXT in capsys.readouterr().out
    assert run(load_script(), [str(out)]) == 0


@pytest.mark.parametrize("script", ["reproduce_performance", "reproduce_readme"])
@pytest.mark.parametrize(
    "case", ["file", "under file", "other notice", "folder in way"]
)
def test_an_unusable_output_folder_gives_one_line(
    script: str, case: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    if case in ("file", "under file"):
        out.write_text("keep", encoding="utf-8")
    elif case == "other notice":
        out.mkdir()
        (out / "NOTICE.txt").write_text("keep", encoding="utf-8")
    else:
        name = "cardinality.md" if "performance" in script else "mutations.json"
        (out / name).mkdir(parents=True)
    target = out / "sub" if case == "under file" else out
    assert run(load_script(script), [str(target)]) == 1
    err = capsys.readouterr().err
    assert err.startswith("Error: cannot write to ") and err.count("\n") == 1
    if case == "other notice":
        assert (out / "NOTICE.txt").read_text("utf-8") == "keep"


@pytest.mark.parametrize("script", ["mutations", "timing"])
@pytest.mark.parametrize("case", ["under file", "other notice"])
def test_a_benchmark_script_refuses_an_unusable_output(
    script: str,
    case: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("FINKIT_SCRATCH", str(tmp_path))
    folder = tmp_path / "out"
    if case == "under file":
        folder.write_text("keep", encoding="utf-8")
    else:
        folder.mkdir()
        (folder / "NOTICE.txt").write_text("keep", encoding="utf-8")
    module = load_script(script, "benchmarks")
    assert run(module, [str(folder / "x.json")]) == 1
    assert capsys.readouterr().err.startswith("Error: cannot write to ")


@pytest.mark.parametrize("args", [[], ["a", "b"], ["a", "--fast"]])
def test_wrong_arguments_print_the_usage(
    args: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(load_script(), args) == 2
    assert capsys.readouterr().err.startswith("usage: ")
