import json
import re
from pathlib import Path

from finkit.colmap import parse_column_map
from finkit.tables import MAP_SPEC, TABLES

ROOT = Path(__file__).resolve().parent.parent
MAPPING = (ROOT / "docs" / "mapping.md").read_text(encoding="utf-8")
DASHES = re.compile("[" + chr(0x2013) + chr(0x2014) + "]")
LIST_LINE = re.compile(r"^- `([a-z_]+)`: ([a-z_, ]+)$", re.MULTILINE)


def test_mapping_guide_lists_every_table_and_column() -> None:
    found = {name: cols.split(", ") for name, cols in LIST_LINE.findall(MAPPING)}
    expected = {name: [c for c, _ in spec] for name, spec in TABLES.items()}
    assert found == expected
    assert len(found) > 0


def test_mapping_guide_column_map_example_is_valid() -> None:
    blocks = re.findall(r"```json\n(.*?)```", MAPPING, re.DOTALL)
    assert len(blocks) == 1
    parsed = parse_column_map(blocks[0], "example")
    assert parsed["journal_lines"]["debit_cents"] == "Debit"
    assert json.loads(blocks[0]) == parsed


def test_mapping_guide_statement_map_example_matches_columns() -> None:
    blocks = re.findall(r"```csv\n(.*?)```", MAPPING, re.DOTALL)
    assert len(blocks) == 1
    header = blocks[0].splitlines()[0].split(",")
    assert header == [c for c, _ in MAP_SPEC]


def test_no_dash_characters_in_docs_or_code() -> None:
    paths = [ROOT / "README.md", *ROOT.glob("docs/**/*.md"), *ROOT.glob("src/**/*.py")]
    paths += list(ROOT.glob("tests/*.py")) + [ROOT / "mapping" / "statement_map.csv"]
    bad = [p.name for p in paths if DASHES.search(p.read_text("utf-8"))]
    assert bad == []
    assert len(paths) > 10
