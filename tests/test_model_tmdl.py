import csv
import re
from dataclasses import dataclass
from pathlib import Path

import pytest
from synthbiz.generate import Params, generate
from synthbiz.io import write_dataset

from finkit.build import EXTRA_FILE_NAMES, FILE_NAMES
from finkit.cli import main

ROOT = Path(__file__).resolve().parent.parent
DEFINITION = ROOT / "model" / "FinKit.SemanticModel" / "definition"
MAPPING = ROOT / "mapping"

TABLES = (
    "FactGL",
    "DimAccount",
    "DimDate",
    "DimStatementLine",
    "BridgeStatementLine",
    "BridgeLeaf",
    "FactBudget",
    "FactAROpen",
    "FactAPOpen",
    "DimCustomer",
    "DimVendor",
)
GROUP = "TimeCalc"
SELECTOR = "MetricSelector"

ADDED = {
    "DimDate": ("fiscal_year", "fiscal_month"),
    "FactBudget": ("period_start",),
}

TYPE_OF = {"type text": "string", "Int64.Type": "int64", "type date": "dateTime"}

RELATIONSHIPS = (
    ("FactGL.account_id", "DimAccount.account_id"),
    ("FactGL.posting_date", "DimDate.date"),
    ("FactBudget.account_id", "DimAccount.account_id"),
    ("FactBudget.period_start", "DimDate.date"),
    ("FactAROpen.party_id", "DimCustomer.customer_id"),
    ("FactAROpen.invoice_date", "DimDate.date"),
    ("FactAPOpen.party_id", "DimVendor.vendor_id"),
    ("FactAPOpen.invoice_date", "DimDate.date"),
    ("DimAccount.line_id", "DimStatementLine.line_id"),
    ("BridgeStatementLine.parent_id", "DimStatementLine.line_id"),
    ("BridgeLeaf.line_id", "DimStatementLine.line_id"),
)


@dataclass(frozen=True)
class Column:
    name: str
    data_type: str
    source: str


@dataclass(frozen=True)
class Table:
    name: str
    columns: tuple[Column, ...]
    query: str


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def parse_table(path: Path) -> Table:
    text = read_text(path)
    name = re.match(r"table (\w+)\n", text)
    assert name is not None
    columns = []
    for block in re.split(r"\n\tcolumn ", text)[1:]:
        block = block.split("\n\tpartition ")[0]
        found = {
            key: re.search(rf"\n\t\t{key}: (.+)", block)
            for key in ("dataType", "sourceColumn")
        }
        data_type, source = found["dataType"], found["sourceColumn"]
        assert data_type is not None and source is not None
        columns.append(
            Column(block.split("\n")[0], data_type.group(1), source.group(1))
        )
    query = text.split("\t\tsource =\n", 1)[1]
    return Table(name.group(1), tuple(columns), query)


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


@pytest.fixture(scope="module")
def data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("model")
    source = root / "source"
    source.mkdir()
    write_dataset(
        generate(Params(seed=42, months=12, budget_and_cash_flow=True)), source
    )
    out = root / "out"
    args = ["build-data", str(source), "--map", str(MAPPING / "statement_map.csv")]
    args += ["--layout", str(MAPPING / "layout.csv")]
    args += ["--bridge", str(MAPPING / "bridge.csv"), "--out", str(out)]
    assert main(args) == 0
    return out


@pytest.fixture(scope="module")
def tables() -> dict[str, Table]:
    return {
        name: parse_table(DEFINITION / "tables" / f"{name}.tmdl") for name in TABLES
    }


def test_files_of_the_model_folder() -> None:
    found = sorted(p.relative_to(DEFINITION).as_posix() for p in DEFINITION.rglob("*"))
    wanted = ["database.tmdl", "expressions.tmdl", "model.tmdl", "relationships.tmdl"]
    names = (*TABLES, GROUP, SELECTOR)
    wanted += ["tables"] + [f"tables/{name}.tmdl" for name in names]
    roles = ("Payables", "ProfitAndLoss", "Receivables")
    wanted += ["roles"] + [f"roles/{name}.tmdl" for name in roles]
    assert found == sorted(wanted)


def test_model_lists_every_role_file() -> None:
    text = read_text(DEFINITION / "model.tmdl")
    refs = re.findall(r"^ref role (\w+)$", text, re.M)
    assert refs == ["Payables", "ProfitAndLoss", "Receivables"]
    assert text.endswith(
        f"ref table {GROUP}\nref table {SELECTOR}\n\nref role Payables\n"
        + "".join(f"ref role {name}\n" for name in refs[1:])
        + "\n"
    )


def test_model_lists_every_table_file() -> None:
    refs = re.findall(r"^ref table (\w+)$", read_text(DEFINITION / "model.tmdl"), re.M)
    assert refs == [*TABLES, GROUP, SELECTOR]


def test_one_csv_per_table_and_all_csv_files_are_used(data: Path) -> None:
    written = sorted(p.name for p in data.iterdir() if p.suffix == ".csv")
    assert sorted(p.name for p in data.iterdir()) == sorted([*written, "NOTICE.txt"])
    assert written == sorted(FILE_NAMES + EXTRA_FILE_NAMES)
    assert sorted(f"{name}.csv" for name in TABLES) == written


def test_partition_reads_its_own_csv_from_the_folder_parameter(
    tables: dict[str, Table],
) -> None:
    for name, table in tables.items():
        files = re.findall(r"File\.Contents\((.*?)\)", table.query)
        assert files == [f'DataFolder & "\\{name}.csv"']
    assert "C:" not in "".join(t.query for t in tables.values())


def test_columns_match_csv_headers(data: Path, tables: dict[str, Table]) -> None:
    for name, table in tables.items():
        with (data / f"{name}.csv").open(newline="", encoding="utf-8") as f:
            header = next(csv.reader(f))
        added = ADDED.get(name, ())
        assert [c.source for c in table.columns] == header + list(added), name
        assert all(c.name == c.source for c in table.columns), name
        typed = re.search(
            r"TransformColumnTypes\(Promoted, \{(.*)\}, \"en-US\"\)", table.query
        )
        assert typed is not None, name
        pairs = re.findall(r'\{"(\w+)", ([\w. ]+)\}', typed.group(1))
        assert [p[0] for p in pairs] == header, name
        for (column, m_type), col in zip(
            pairs, table.columns[: len(pairs)], strict=True
        ):
            assert col.source == column
            assert TYPE_OF[m_type] == col.data_type, (name, column)


def test_added_columns_come_from_the_query_only(tables: dict[str, Table]) -> None:
    for name, table in tables.items():
        made = re.findall(r'Table\.AddColumn\(\w+, "(\w+)"', table.query)
        assert made == list(ADDED.get(name, ())), name


def test_parameters() -> None:
    text = read_text(DEFINITION / "expressions.tmdl")
    names = re.findall(r"^expression (\w+) = ", text, re.M)
    assert names == ["DataFolder", "FiscalStartMonth", "ReportDate"]
    assert re.search(r"^expression FiscalStartMonth = 1 meta ", text, re.M)
    assert text.count("IsParameterQuery = true") == 3


def test_fiscal_month_parameter_is_used_only_by_the_date_table(
    tables: dict[str, Table],
) -> None:
    users = [n for n, t in tables.items() if "FiscalStartMonth" in t.query]
    assert users == ["DimDate"]
    users = [n for n, t in tables.items() if "DataFolder" in t.query]
    assert users == list(TABLES)


def test_relationships_list() -> None:
    text = read_text(DEFINITION / "relationships.tmdl")
    pairs = re.findall(r"fromColumn: (\S+)\n\ttoColumn: (\S+)", text)
    assert tuple(pairs) == RELATIONSHIPS
    names = re.findall(r"^relationship (\S+)$", text, re.M)
    assert len(names) == len(set(names)) == len(RELATIONSHIPS)


def test_relationships_use_defaults_only() -> None:
    text = read_text(DEFINITION / "relationships.tmdl")
    keys = set(re.findall(r"^\t(\w+):", text, re.M))
    assert keys == {"fromColumn", "toColumn"}


def test_relationship_columns_exist(tables: dict[str, Table]) -> None:
    for left, right in RELATIONSHIPS:
        for end in (left, right):
            table, column = end.split(".")
            assert column in [c.name for c in tables[table].columns], end
        left_type = _type(tables, left)
        assert left_type == _type(tables, right), (left, right)


def _type(tables: dict[str, Table], end: str) -> str:
    table, column = end.split(".")
    return next(c.data_type for c in tables[table].columns if c.name == column)


def column_values(data: Path, end: str) -> list[str]:
    table, column = end.split(".")
    rows = read_csv(data / f"{table}.csv")
    if column == "period_start":
        return [r["period"] + "-01" for r in rows]
    return [r[column] for r in rows]


def test_one_side_is_unique_and_many_side_has_a_match(data: Path) -> None:
    for left, right in RELATIONSHIPS:
        one = column_values(data, right)
        many = column_values(data, left)
        assert len(one) > 0 and len(many) > 0, (left, right)
        assert "" not in one, right
        assert len(set(one)) == len(one), right
        assert set(many) <= set(one), (left, right)


def test_bridge_parents_are_not_unique_so_the_bridge_is_the_many_side(
    data: Path,
) -> None:
    parents = column_values(data, "BridgeStatementLine.parent_id")
    assert len(set(parents)) < len(parents)


def test_measures_live_only_in_the_expected_tables() -> None:
    holders = sorted(
        path.stem
        for path in DEFINITION.rglob("*.tmdl")
        if "\n\tmeasure " in read_text(path)
    )
    assert holders == [
        "DimStatementLine",
        "FactAPOpen",
        "FactAROpen",
        "FactBudget",
        "FactGL",
    ]


def test_date_columns_are_the_generator_header_plus_fiscal(
    tables: dict[str, Table],
) -> None:
    names = [c.name for c in tables["DimDate"].columns]
    assert names == [
        "date",
        "year",
        "quarter",
        "month",
        "month_name",
        "period",
        "fiscal_year",
        "fiscal_month",
    ]


def edge_key(row: dict[str, str]) -> tuple[str, str, str]:
    return row["parent_id"], row["child_id"], row["sign"]


def test_statement_line_and_bridge_files_match_the_mapping_files(data: Path) -> None:
    lines = read_csv(data / "DimStatementLine.csv")
    layout = read_csv(MAPPING / "layout.csv")
    assert len(lines) == len(layout) > 0
    assert {r["line_id"]: r["sort_order"] for r in lines} == {
        r["line_id"]: r["order"] for r in layout
    }
    edges = read_csv(data / "BridgeStatementLine.csv")
    bridge = read_csv(MAPPING / "bridge.csv")
    assert sorted(edge_key(r) for r in edges) == sorted(edge_key(r) for r in bridge)
    assert len(edges) > 0


def test_many_side_key_columns_have_no_blanks(data: Path) -> None:
    for left, _ in RELATIONSHIPS:
        values = column_values(data, left)
        assert len(values) > 0, left
        assert "" not in values, left


def test_budget_period_start_is_the_first_day_of_the_period(
    tables: dict[str, Table],
) -> None:
    made = (
        'Table.AddColumn(Typed, "period_start", each #date('
        "Number.FromText(Text.Start([period], 4)), "
        "Number.FromText(Text.End([period], 2)), 1), type date)"
    )
    assert made in tables["FactBudget"].query


def paths(edges: list[tuple[str, str]], start: str, end: str) -> int:
    count = 0
    stack = [(start, (start,))]
    while stack:
        here, seen = stack.pop()
        if here == end:
            count += 1
            continue
        for a, b in edges:
            if a == here and b not in seen:
                stack.append((b, (*seen, b)))
    return count


def test_at_most_one_filter_path_between_two_tables() -> None:
    edges = [(b.split(".")[0], a.split(".")[0]) for a, b in RELATIONSHIPS]
    assert len(edges) == len(RELATIONSHIPS)
    for start in TABLES:
        for end in TABLES:
            if start != end:
                assert paths(edges, start, end) <= 1, (start, end)


def test_path_counter_sees_two_paths() -> None:
    assert paths([("A", "B"), ("A", "C"), ("C", "B")], "A", "B") == 2
