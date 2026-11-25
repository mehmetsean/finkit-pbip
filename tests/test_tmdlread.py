import os
import re
import shutil
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from finkit import tmdlread
from finkit.tmdlread import (
    Column,
    Measure,
    Relationship,
    parse_relationships,
    parse_table,
    read_model,
)

ROOT = Path(__file__).resolve().parent.parent
DEFINITION = ROOT / "model" / "FinKit.SemanticModel" / "definition"

TEXT = """table 'My Table'

	measure One = 1 + 1
		formatString: #,0

	measure 'Two Words' =
			VAR X = 2
			RETURN
			X
		formatString: 0
		isHidden

	column a
		dataType: string
		formatString: 0
		summarizeBy: none

	column 'b c'
		dataType: int64

	partition P = m
		mode: import
		source =
				let A = 1 in A

"""


def fails(message: str) -> pytest.RaisesExc:
    return pytest.raises(ValueError, match=re.escape(message))


def test_parse_table_reads_measures_and_columns() -> None:
    table = parse_table(TEXT, "x.tmdl")
    assert table.name == "My Table"
    assert table.measures == (
        Measure("One", "1 + 1", "#,0", False),
        Measure("Two Words", "VAR X = 2\nRETURN\nX", "0", True),
    )
    assert table.columns == (Column("a", "string", "0"), Column("b c", "int64", ""))


def test_parse_table_ignores_partition_text() -> None:
    table = parse_table(TEXT, "x.tmdl")
    assert [c.name for c in table.columns] == ["a", "b c"]
    assert all("A = 1" not in m.expression for m in table.measures)


def test_parse_table_needs_a_table_line() -> None:
    with fails("x.tmdl: line 1: expected a table line"):
        parse_table("column a\n", "x.tmdl")
    with fails("x.tmdl: line 1: expected a table line"):
        parse_table("", "x.tmdl")


def test_parse_table_rejects_text_without_a_tab() -> None:
    with fails("x.tmdl: line 3: unexpected text"):
        parse_table("table T\n\nstray\n", "x.tmdl")


def test_parse_table_rejects_an_empty_measure() -> None:
    text = "table T\n\n\tmeasure M =\n\t\tformatString: 0\n"
    with fails("x.tmdl: measure 'M' is empty"):
        parse_table(text, "x.tmdl")


def test_a_blank_line_ends_the_expression() -> None:
    text = "table T\n\n\tmeasure M =\n\t\t\tA\n\n\t\t\tB\n"
    assert parse_table(text, "x.tmdl").measures[0].expression == "A"


def test_the_shipped_files_have_no_empty_measure_and_unique_names() -> None:
    model = read_model(DEFINITION)
    names = [m.name for t in model.tables for m in t.measures]
    assert len(names) == len(set(names)) > 0
    assert len(model.relationships) == 11


RELATIONS = """relationship R1
	fromColumn: A.x
	toColumn: B.y

relationship R2
	fromColumn: C.x
	toColumn: B.y

"""


def test_parse_relationships() -> None:
    assert parse_relationships(RELATIONS, "r.tmdl") == (
        Relationship("A.x", "B.y", "many", "one", "oneDirection", True),
        Relationship("C.x", "B.y", "many", "one", "oneDirection", True),
    )
    assert parse_relationships("", "r.tmdl") == ()


def test_parse_relationships_reads_every_property() -> None:
    text = (
        "relationship R\n\tfromColumn: A.x\n\ttoColumn: B.y\n"
        "\tfromCardinality: one\n\ttoCardinality: many\n"
        "\tcrossFilteringBehavior: bothDirections\n\tisActive: false\n"
    )
    assert parse_relationships(text, "r.tmdl") == (
        Relationship("A.x", "B.y", "one", "many", "bothDirections", False),
    )


def test_parse_relationships_property_errors() -> None:
    head = "relationship R\n\tfromColumn: A.x\n\ttoColumn: B.y\n"
    with fails("r.tmdl: line 5: isActive appears twice"):
        parse_relationships(head + "\tisActive: true\n\tisActive: true\n", "r.tmdl")
    with fails("r.tmdl: line 4: bad value for isActive"):
        parse_relationships(head + "\tisActive: maybe\n", "r.tmdl")
    with fails("r.tmdl: line 4: bad value for crossFilteringBehavior"):
        parse_relationships(head + "\tcrossFilteringBehavior: x\n", "r.tmdl")
    with fails("r.tmdl: line 4: unexpected text"):
        parse_relationships(head + "\tname: x\n", "r.tmdl")
    with fails("r.tmdl: line 3: fromColumn appears twice"):
        parse_relationships(
            "relationship R\n\tfromColumn: A.x\n\tfromColumn: A.y\n", "r.tmdl"
        )


def test_parse_relationships_errors() -> None:
    with fails("r.tmdl: line 1: unexpected text"):
        parse_relationships("fromColumn: A.x\n", "r.tmdl")
    with fails("r.tmdl: line 1: unexpected text"):
        parse_relationships("\tfromColumn: A.x\n", "r.tmdl")
    with fails("r.tmdl: line 3: unexpected text"):
        parse_relationships("relationship R\n\tfromColumn: A.x\nrubbish\n", "r.tmdl")
    with fails("r.tmdl: line 3: relationship without both columns"):
        parse_relationships(
            "relationship R\n\tfromColumn: A.x\nrelationship S\n", "r.tmdl"
        )
    with fails("r.tmdl: line 3: relationship without both columns"):
        parse_relationships("relationship R\n\tfromColumn: A.x\n", "r.tmdl")


@given(st.text(alphabet="\t\n =:'[]ab01", max_size=200))
def test_parsers_return_or_raise_value_error(text: str) -> None:
    for parse in (parse_table, parse_relationships):
        try:
            parse(text, "x.tmdl")
        except ValueError:
            pass


@given(
    st.lists(
        st.sampled_from(
            ["table T", "\tcolumn a", "\tmeasure M = 1", "\t\tisHidden", "", "\t\t\tX"]
        ),
        max_size=12,
    )
)
def test_parse_table_on_shuffled_real_lines(lines: list[str]) -> None:
    try:
        parse_table("\n".join(["table T", *lines]), "x.tmdl")
    except ValueError:
        pass


def copy_model(tmp_path: Path) -> Path:
    target = tmp_path / "definition"
    shutil.copytree(DEFINITION, target)
    return target


def test_read_model_needs_the_tables_folder(tmp_path: Path) -> None:
    with fails("tables: could not list the folder"):
        read_model(tmp_path)


def test_read_model_needs_the_relationships_file(tmp_path: Path) -> None:
    target = copy_model(tmp_path)
    (target / "relationships.tmdl").unlink()
    with fails("relationships.tmdl: required file not found"):
        read_model(target)


def test_read_model_checks_the_table_name_against_the_file(tmp_path: Path) -> None:
    target = copy_model(tmp_path)
    path = target / "tables" / "FactGL.tmdl"
    path.write_text(
        path.read_text(encoding="utf-8").replace("table FactGL", "table X", 1),
        encoding="utf-8",
    )
    with fails("FactGL.tmdl: table name 'X' differs"):
        read_model(target)


def test_read_model_rejects_bad_bytes(tmp_path: Path) -> None:
    target = copy_model(tmp_path)
    (target / "tables" / "FactGL.tmdl").write_bytes(b"table FactGL\n\xff\n")
    with fails("FactGL.tmdl: not valid UTF-8"):
        read_model(target)


def test_read_model_rejects_a_large_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = copy_model(tmp_path)
    monkeypatch.setattr(tmdlread, "MAX_BYTES", 100)
    with fails("larger than 100 bytes"):
        read_model(target)


def test_read_model_rejects_a_link(tmp_path: Path) -> None:
    target = copy_model(tmp_path)
    path = target / "relationships.tmdl"
    path.unlink()
    path.symlink_to(DEFINITION / "relationships.tmdl")
    with fails("relationships.tmdl: is a symbolic link, not read"):
        read_model(target)


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores file modes")
@settings(max_examples=25)
@given(
    mode=st.sampled_from([0o000, 0o200, 0o300, 0o500, 0o600]),
    where=st.sampled_from(["f", "d"]),
)
def test_read_model_never_raises_other_errors_with_random_modes(
    mode: int, where: str, tmp_path_factory: pytest.TempPathFactory
) -> None:
    target = copy_model(tmp_path_factory.mktemp("modes"))
    victim = target / "tables" / "FactGL.tmdl" if where == "f" else target / "tables"
    victim.chmod(mode)
    try:
        read_model(target)
    except ValueError:
        pass
    finally:
        victim.chmod(0o700)


def test_read_model_rejects_a_folder_named_like_a_table(tmp_path: Path) -> None:
    target = copy_model(tmp_path)
    (target / "tables" / "Extra.tmdl").mkdir()
    with fails("Extra.tmdl: not a regular file"):
        read_model(target)


def test_long_names_are_cut_in_messages() -> None:
    name = "N" * 200
    with fails(f"measure '{'N' * 80}' is empty"):
        parse_table(f"table T\n\n\tmeasure {name} =\n\t\tformatString: 0\n", "x.tmdl")
