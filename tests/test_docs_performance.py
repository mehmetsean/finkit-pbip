import csv
import json
import re
import shutil
from pathlib import Path

import pytest
from synthbiz.generate import Params, generate
from synthbiz.io import write_dataset

from finkit.cli import main
from finkit.tmdlread import read_model

ROOT = Path(__file__).resolve().parent.parent
DEFINITION = ROOT / "model" / "FinKit.SemanticModel" / "definition"
MODEL = read_model(DEFINITION)
DOC = (ROOT / "docs" / "performance.md").read_text("utf-8")
MEASURES = {m.name: m.expression for t in MODEL.tables for m in t.measures}
ITEMS = [i for t in MODEL.tables if t.group for i in t.group.items]
WORDS = "zero one two three four five six seven eight nine ten eleven twelve".split()
AS_OF = r"(?s)\[As Of Date\].*\[due_date\]"
PAGES = ROOT / "model" / "FinKit.Report" / "definition" / "pages" / "pages.json"


def named(pattern: str) -> list[str]:
    return sorted(n for n, text in MEASURES.items() if re.search(pattern, text))


def listed(start: str) -> list[str]:
    rows = [x for x in DOC.splitlines() if x.startswith(f"| {start} |")]
    assert len(rows) == 1
    return sorted(rows[0].split(" | ")[1].split(", "))


def test_every_cost_point_names_exactly_the_measures_with_the_pattern() -> None:
    cases = {
        "`SUMX` over FactGL with `IF` and `RELATED`": r"SUMX\(\s*FactGL,\s*IF\(RELATED",
        "`SUMX` over BridgeLeaf that calls measures": r"(?s)SUMX\(\s*BridgeLeaf,.*\[Leaf ",
        "`TREATAS` from BridgeLeaf to DimAccount": r"TREATAS\(VALUES\(BridgeLeaf",
        "All dates up to the last date": r"FactGL\[posting_date\] <= LastDate",
        "`[As Of Date]`, then a filter on due_date": AS_OF,
        "Adds `+ 0`": r"\+ 0\b",
    }
    for start, pattern in cases.items():
        found = named(pattern)
        assert found, start
        assert listed(start) == found, start
    assert len(re.findall(r"\| `SUMX`|\| All |\| `TREATAS|\| Adds|\| `\[As", DOC)) == 6


def test_balance_check_repeats_the_date_range_four_times() -> None:
    assert MEASURES["Balance Check"].count("FactGL[posting_date] <= LastDate") == 4


def test_the_year_over_year_item_repeats_the_prior_year_without_a_variable() -> None:
    text = next(i.expression for i in ITEMS if i.name == "YoYPercent")
    assert text.count("SAMEPERIODLASTYEAR") == 2
    assert "VAR " not in text


def test_the_two_tables_without_a_csv_have_four_rows() -> None:
    table = next(t for t in MODEL.tables if t.name == "MetricSelector")
    assert table.partitions[0].source.count("NAMEOF(") == 4
    assert [t.name for t in MODEL.tables if t.group] == ["TimeCalc"]
    assert len(ITEMS) == 4


def test_every_partition_is_import() -> None:
    parts = [(t, p) for t in MODEL.tables for p in t.partitions]
    assert len(parts) == 12
    assert {p.mode for _, p in parts} == {"import"}
    assert [t.name for t, p in parts if p.kind == "calculated"] == ["MetricSelector"]
    loads = [(t.name, p) for t, p in parts if p.kind == "m"]
    assert len({name for name, _ in loads}) == 11
    for name, part in loads:
        call = f'Csv.Document(File.Contents(DataFolder & "\\{name}.csv")'
        assert call in part.source, name


def test_the_parameters_have_no_range_start_or_end() -> None:
    names = sorted(p.split(" ", 1)[0] for p in MODEL.parameters)
    assert names == ["DataFolder", "FiscalStartMonth", "ReportDate"]
    assert "RangeStart" not in (DEFINITION / "expressions.tmdl").read_text("utf-8")


def test_the_relationships_are_as_the_note_says() -> None:
    links = MODEL.relationships
    assert len(links) == 11
    shapes = {
        (r.from_cardinality, r.to_cardinality, r.direction, r.active) for r in links
    }
    assert shapes == {("many", "one", "oneDirection", True)}
    texts = [*MEASURES.values(), *(i.expression for i in ITEMS)]
    texts += [p.filter for r in MODEL.roles for p in r.permissions]
    texts += [p.read_text("utf-8") for p in (ROOT / "queries").glob("*.dax")]
    assert not any("USERELATIONSHIP" in x.upper() for x in texts)
    dates = sorted(r.from_column for r in links if r.to_column == "DimDate.date")
    assert dates == [
        "FactAPOpen.invoice_date",
        "FactAROpen.invoice_date",
        "FactBudget.period_start",
        "FactGL.posting_date",
    ]
    assert not any("due_date" in r.from_column for r in links)
    types = {f"{t.name}.{c.name}": c.data_type for t in MODEL.tables for c in t.columns}
    for r in MODEL.relationships:
        assert types[r.from_column] == types[r.to_column]
    table = next(t for t in MODEL.tables if t.name == "DimDate")
    assert table.properties == ("dataCategory: Time",)
    assert [c.name for c in table.columns if c.key] == ["date"]


def joined(names: list[str], last: str = "and") -> str:
    return f"{', '.join(names[:-1])} {last} {names[-1]}"


def model_sentences() -> list[str]:
    loads = [t for t in MODEL.tables for p in t.partitions if p.kind == "m"]
    field = [t for t in MODEL.tables for p in t.partitions if p.kind == "calculated"]
    mode = {p.mode for t in MODEL.tables for p in t.partitions}
    assert len(mode) == 1 and len(field) == 1
    group = next(t for t in MODEL.tables if t.group)
    rows = {field[0].partitions[0].source.count("NAMEOF("), len(ITEMS)}
    assert len(rows) == 1
    links = MODEL.relationships
    assert all(r.active and r.direction == "oneDirection" for r in links)
    assert {(r.from_cardinality, r.to_cardinality) for r in links} == {("many", "one")}
    dates = next(t for t in MODEL.tables if t.name == "DimDate")
    key = [c.name for c in dates.columns if c.key]
    assert len(key) == 1
    facts = [r.from_column for r in links if r.to_column == "DimDate.date"]
    names = [p.split(" ", 2)[0] for p in MODEL.parameters]
    text = (DEFINITION / "expressions.tmdl").read_text("utf-8")
    folder = re.findall(r'(?m)^expression DataFolder = "([^"]+)"', text)
    assert len(folder) == 1
    added = [
        name
        for t in loads
        for name in re.findall(
            r'Table\.AddColumn\(\w+, "(\w+)"', t.partitions[0].source
        )
    ]
    ledger = next(t for t in loads if t.name == "FactGL")
    assert '{"posting_date", type date}' in ledger.partitions[0].source
    aging = len(named(AS_OF))
    repeats = MEASURES["Balance Check"].count("FactGL[posting_date] <= LastDate")
    yoy = [i.name for i in ITEMS if i.expression.count("SAMEPERIODLASTYEAR") == 2]
    assert len(yoy) == 1
    pages = len(json.loads(PAGES.read_text("utf-8"))["pageOrder"])
    return [
        f"every partition is `mode: {mode.pop()}`: the {WORDS[len(loads)]} data "
        "tables load CSV files with Power Query, and the field parameter table "
        f"{field[0].name} is a calculated table.",
        f"{group.name} and {field[0].name} have no CSV and are not counted; each is "
        f"written with {WORDS[rows.pop()]} rows in TMDL.",
        f"The model has {joined(names)} only.",
        f"All {WORDS[len(links)]} relationships are active, many to one and single "
        "direction. There is no inactive relationship and no USERELATIONSHIP call",
        f"DimDate (`{dates.properties[0]}`, key column {key[0]}) has "
        f"one relationship from each fact table: {joined(facts)}.",
        f"{joined(added)}, which Power Query adds",
        f"the {WORDS[len(added)]} added columns",
        "posting_date is typed as a date",
        f"One pattern written {WORDS[aging]} times; a visual with "
        f"{WORDS[aging // 2]} buckets asks for {WORDS[aging // 2]} measures",
        f"Balance Check repeats it in {WORDS[repeats]} `CALCULATE` calls",
        f"The calculation item {yoy[0]} writes the "
        "`SAMEPERIODLASTYEAR` expression twice and holds no variable.",
        f"--out {folder[0]}`. This is the committed DataFolder value.",
        f"Do this on each of the {WORDS[pages]} pages.",
    ]


def absent(doc: str) -> list[str]:
    return [x for x in model_sentences() if x not in doc]


def test_the_note_holds_the_sentences_built_from_the_model() -> None:
    assert absent(DOC) == []


@pytest.mark.parametrize(
    "old, new",
    [
        ("All eleven relationships", "All twelve relationships"),
        ("written ten times", "written nine times"),
        ("DataFolder, FiscalStartMonth and ReportDate only", "DataFolder only"),
        ("each of the three pages", "each of the two pages"),
        ("the eleven data tables load", "the ten data tables load"),
        ("key column date", "key column period"),
    ],
)
def test_a_changed_model_sentence_is_found(old: str, new: str) -> None:
    assert DOC.count(old) == 1
    assert len(absent(DOC.replace(old, new))) == 1


def step_command(start: str) -> list[str]:
    found = re.findall(rf"(?m)^\d+\. .*?`({start} [^`]+)`", DOC)
    assert len(found) == 1, start
    return found[0].split()


def test_the_compare_steps_run_on_a_made_up_result(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    params = Params(seed=42, months=12, budget_and_cash_flow=True)
    write_dataset(generate(params), tmp_path / "sample")
    shutil.copytree(ROOT / "mapping", tmp_path / "mapping")
    monkeypatch.chdir(tmp_path)
    assert main(step_command("finkit reference")[1:]) == 0
    assert "`measure,key,period,value`" in DOC
    source = tmp_path / "reference-out" / "statements.csv"
    with source.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    lines = ["measure,key,period,value"]
    for r in rows:
        cells = ("Statement Amount", r["line_id"], r["period"], r["amount_cents"])
        lines.append(",".join(cells))
    results = tmp_path / "dax-results.csv"
    results.write_text("\n".join(lines) + "\n", encoding="utf-8")
    command = step_command("finkit compare")[1:]
    capsys.readouterr()
    assert main(command) == 0
    assert "compare: PASS" in capsys.readouterr().out
    first = lines[1].rsplit(",", 1)
    lines[1] = f"{first[0]},{int(first[1]) + 1}"
    results.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert main(command) == 1
    assert "compare: FAIL" in capsys.readouterr().out


def test_no_doc_lists_workflow_commands_with_a_one_line_search() -> None:
    docs = [ROOT / "README.md", *ROOT.glob("docs/**/*.md")]
    assert len(docs) > 8
    for path in docs:
        assert 'grep -n "run:"' not in path.read_text("utf-8"), path.name


def test_every_linked_page_is_on_microsoft_learn() -> None:
    links = re.findall(r"\]\((https?://[^)]+)\)", DOC)
    assert len(links) > 10
    assert all(x.startswith("https://learn.microsoft.com/en-us/") for x in links)
