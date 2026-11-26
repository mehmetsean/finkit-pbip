import ast
import re
from pathlib import Path

import pytest

from finkit.compare import load_expected
from finkit.fieldparam import MAX_LABEL, MAX_LINE, MAX_ROWS, NOTE, parse_rows
from finkit.fieldview import DERIVED_MEASURES, NONE, choose
from finkit.mutants import catalogue
from finkit.tmdlread import MAX_FIELDS, MAX_FILES, is_field, read_model

ROOT = Path(__file__).resolve().parent.parent
MODEL = read_model(ROOT / "model" / "FinKit.SemanticModel" / "definition")
TITLE = "Field parameters were not run on an engine"
ADR = ("docs", "adr", "0016-field-parameters-as-checked-text.md")
FIELD = next(t for t in MODEL.tables if is_field(t))
ROWS = parse_rows(FIELD.partitions[0].source)


def text(*parts: str) -> str:
    return ROOT.joinpath(*parts).read_text(encoding="utf-8")


def section(page: str, title: str) -> str:
    return page.split(f"\n## {title}\n", 1)[1].split("\n## ", 1)[0]


def table_rows(page: str, header: str) -> list[list[str]]:
    lines = page.split(header + "\n", 1)[1].split("\n\n", 1)[0].splitlines()
    assert set(lines[0]) <= set("| -"), lines[0]
    shown = []
    for row in lines[1:]:
        assert row.startswith("| ") and row.endswith(" |"), row
        cells = row[2:-2].split(" | ")
        assert len(cells) == len(header.split(" | ")), row
        shown.append(cells)
    return shown


def test_the_row_table_in_the_guide_is_the_model() -> None:
    assert FIELD.name == "MetricSelector"
    page = section(text("docs", "mapping.md"), "Field parameters")
    shown = table_rows(page, "| Label | Measure | Order | Python reference |")
    files = load_expected(ROOT / "tests" / "golden" / "seed-42.json")
    wanted = [
        [
            row.label,
            f"`{row.table}[{row.measure}]`",
            str(row.order),
            choose(MODEL, FIELD.name, row.label, files).source,
        ]
        for row in ROWS
    ]
    assert shown == wanted
    assert len(shown) == 4


def test_the_column_table_in_the_guide_is_the_model() -> None:
    page = section(text("docs", "mapping.md"), "Field parameters")
    shown = table_rows(page, "| Column | Source | Sort by | Settings |")
    wanted = []
    for c in FIELD.columns:
        settings = ["hidden" if c.hidden else "visible"]
        if c.group_by:
            settings.append(f"groups by {c.group_by}")
        if c.metadata:
            settings.append("`ParameterMetadata` version 3 and kind 2")
        if c.format_string:
            settings.append(f"format string {c.format_string}")
        if c.summarize_by != "none":
            settings.append(f"summarizeBy {c.summarize_by}")
        wanted.append(
            [c.name, f"`{c.source}`", c.sort_by or "none", ", ".join(settings)]
        )
    assert shown == wanted


def test_every_listed_measure_is_public_and_in_the_statement_table() -> None:
    public = {
        (t.name, m.name) for t in MODEL.tables for m in t.measures if not m.hidden
    }
    assert len(ROWS) == 4
    for row in ROWS:
        assert row.table == "DimStatementLine"
        assert (row.table, row.measure) in public


def test_the_labels_in_the_docs_are_the_model_ones() -> None:
    names = [r.label for r in ROWS]
    listed = f"{', '.join(names[:-1])} and {names[-1]}"
    for page in (
        text("README.md"),
        text("docs", "limits.md"),
        text("docs", "spec.md"),
        text("CHANGELOG.md"),
        text(*ADR),
    ):
        assert listed in page
    assert "table with four rows" in text("docs", "spec.md")
    assert len(names) == 4


def test_the_limits_in_the_docs_are_the_code_ones() -> None:
    page = section(text("docs", "mapping.md"), "Field parameters")
    assert f"at most {MAX_LABEL} characters" in page
    assert (
        f"A row line has at most {MAX_LINE} characters, a table at most "
        f"{MAX_ROWS} rows and a model at most {MAX_FIELDS} field parameter "
        "tables." in page
    )
    assert ", ".join(DERIVED_MEASURES[:-1]) + f" and {DERIVED_MEASURES[-1]} are" in page
    assert NONE.removeprefix("the ") in page
    assert "N is a whole number from 0 to 999 with no leading zero" in page
    row = "{{\n    (\"A\", NAMEOF('T'[m]), {})\n}}"
    for good in (0, 999):
        assert parse_rows(row.format(good))[0].order == good
    for bad in ("-1", "1000", "01"):
        line = row.format(bad).split("\n")[1]
        message = f"field parameter row 1 is outside the grammar: {ascii(line)}. {NOTE}"
        with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
            parse_rows(row.format(bad))
    design = section(text("docs", "design.md"), "Field parameters")
    assert f"at most {MAX_ROWS} lines of at most {MAX_LINE} characters" in design
    assert f"for at most {MAX_FIELDS} tables" in design
    adr = text(*ADR)
    assert f"a label over {MAX_LABEL} characters" in adr
    assert f"more than {MAX_ROWS} rows" in adr
    assert f"more than {MAX_FIELDS} field parameter tables" in adr
    form = section(text("docs", "mapping.md"), "Accepted TMDL form")
    assert f"more than {MAX_FILES} files" in form
    assert f"more than {MAX_FILES} files" in text("CHANGELOG.md")


def test_the_docs_point_to_the_limits_section_and_the_adr() -> None:
    assert f"\n## {TITLE}\n" in text("docs", "limits.md")
    adr = text(*ADR)
    for page in (
        text("README.md"),
        text("docs", "mapping.md"),
        text("docs", "design.md"),
        adr,
    ):
        assert f'docs/limits.md, "{TITLE}"' in page
    for page in (text("README.md"), text("docs", "spec.md")):
        assert "/".join(ADR) in page
    for head in (
        "Options:",
        "Decision:",
        "Consequences:",
        "Context:",
        "Status: accepted",
    ):
        assert head in adr


def test_the_docs_say_that_no_engine_ran_the_table() -> None:
    assert "neither has the field parameter table" in text("README.md")
    assert "has not been run on an engine" in text(*ADR)
    limits = section(text("docs", "limits.md"), TITLE)
    assert "No engine has loaded it" in limits
    assert "printed `tmdl: PASS` with the MetricSelector table present" in limits


def test_the_grammar_module_imports_nothing_from_the_package() -> None:
    source = text("src", "finkit", "fieldparam.py")
    found: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found.update(a.name for a in node.names)
        if isinstance(node, ast.ImportFrom):
            assert node.level == 0
            found.add(node.module or "")
    assert found == {"re", "dataclasses"}


def test_no_planted_rename_touches_a_listed_measure() -> None:
    renames = [m for m in catalogue() if m.kind == "renamed or deleted measure"]
    assert len(renames) == 5
    for mutant in renames:
        for row in ROWS:
            quoted = row.measure if " " not in row.measure else f"'{row.measure}'"
            assert f"measure {quoted} =" not in mutant.patch.old, mutant.mutant_id


def test_the_limits_section_names_its_tests() -> None:
    limits = section(text("docs", "limits.md"), TITLE)
    names = re.findall(r"`(test_[a-z0-9_]+)`", limits)
    assert len(names) == 3
    sources = text("tests", "test_fieldview.py")
    sources += text("tests", "test_contract_fields.py")
    for name in names:
        assert f"def {name}(" in sources
