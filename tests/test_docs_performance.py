import re
from pathlib import Path

from finkit.tmdlread import is_field, read_model

ROOT = Path(__file__).resolve().parent.parent
DEFINITION = ROOT / "model" / "FinKit.SemanticModel" / "definition"
MODEL = read_model(DEFINITION)
DOC = (ROOT / "docs" / "performance.md").read_text("utf-8")
MEASURES = {m.name: m.expression for t in MODEL.tables for m in t.measures}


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
        "`[As Of Date]`, then a filter on due_date": r"(?s)\[As Of Date\].*\[due_date\]",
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
    items = [i for t in MODEL.tables if t.group for i in t.group.items]
    assert len(items) == 4
    text = next(i.expression for i in items if i.name == "YoYPercent")
    assert text.count("SAMEPERIODLASTYEAR") == 2
    assert "VAR " not in text


def test_the_two_tables_without_a_csv_have_four_rows() -> None:
    table = next(t for t in MODEL.tables if t.name == "MetricSelector")
    assert table.partitions[0].source.count("NAMEOF(") == 4


def test_every_partition_is_import() -> None:
    parts = [(t, p) for t in MODEL.tables for p in t.partitions]
    assert len(parts) == 12
    assert {p.mode for _, p in parts} == {"import"}
    assert [t.name for t, p in parts if p.kind == "calculated"] == ["MetricSelector"]
    assert sum(1 for t, _ in parts if not is_field(t)) == 11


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
    assert not any("USERELATIONSHIP" in x.upper() for x in MEASURES.values())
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
    assert any("Time" in p for p in table.properties)
    assert [c.name for c in table.columns if c.key] == ["date"]


def test_every_linked_page_is_on_microsoft_learn() -> None:
    links = re.findall(r"\]\((https?://[^)]+)\)", DOC)
    assert len(links) > 10
    assert all(x.startswith("https://learn.microsoft.com/en-us/") for x in links)
