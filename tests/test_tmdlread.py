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
    Model,
    Partition,
    Relationship,
    Table,
    check_unique,
    parse_relationships,
    parse_table,
    read_model,
    split_end,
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
    return pytest.raises(ValueError, match="^" + re.escape(message) + "$")


def test_parse_table_reads_measures_and_columns() -> None:
    table = parse_table(TEXT, "x.tmdl")
    assert table.name == "My Table"
    assert table.measures == (
        Measure("One", "1 + 1", "#,0", False),
        Measure("Two Words", "VAR X = 2\nRETURN\nX", "0", True),
    )
    assert table.columns == (
        Column("a", "string", "0", "none"),
        Column("b c", "int64", ""),
    )
    assert table.partitions == (Partition("P", "m", "import", "let A = 1 in A"),)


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
    with fails("x.tmdl: line 6: unexpected text"):
        parse_table(text, "x.tmdl")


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
    with fails("tables: could not list the folder (No such file or directory)"):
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
    with fails("tables/FactGL.tmdl: table name 'X' differs"):
        read_model(target)


def test_read_model_rejects_bad_bytes(tmp_path: Path) -> None:
    target = copy_model(tmp_path)
    (target / "tables" / "FactGL.tmdl").write_bytes(b"table FactGL\n\xff\n")
    with fails("tables/FactGL.tmdl: not valid UTF-8"):
        read_model(target)


def test_read_model_rejects_a_large_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = copy_model(tmp_path)
    monkeypatch.setattr(tmdlread, "MAX_BYTES", 100)
    with fails("tables/BridgeLeaf.tmdl: file is larger than 100 bytes"):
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
    with fails("tables/Extra.tmdl: not a regular file"):
        read_model(target)


def test_long_names_are_cut_in_messages() -> None:
    name = "N" * 100
    with fails(f"x.tmdl: measure '{'N' * 76} ...' is empty"):
        parse_table(f"table T\n\n\tmeasure {name} =\n\t\tformatString: 0\n", "x.tmdl")


HEAD = "table T\n\n"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (HEAD + "\tmeasure M = 1\n\t\t\t+ 1\n", "x.tmdl: line 4: unexpected text"),
        (
            HEAD + "\tmeasure M = 1\n\t\tformatString: 0\n\t\t\t+ 1\n",
            "x.tmdl: line 5: unexpected text",
        ),
        (
            HEAD + "\tmeasure M = 1\n\t\tformatString: 0\n\t\tjunk\n",
            "x.tmdl: line 5: unexpected text",
        ),
        (
            HEAD + "\tmeasure M = 1\n\t\tdataType: string\n",
            "x.tmdl: line 4: unexpected text",
        ),
        (
            HEAD + "\tmeasure M = 1\n\t\tisHidden: true\n",
            "x.tmdl: line 4: wrong form for isHidden",
        ),
        (
            HEAD + "\tmeasure M = 1\n\t\tformatString\n",
            "x.tmdl: line 4: wrong form for formatString",
        ),
        (
            HEAD + "\tmeasure M = 1\n\t\tisHidden\n\t\tisHidden\n",
            "x.tmdl: line 5: isHidden appears twice",
        ),
        (
            HEAD + "\tcolumn a\n\t\tdataType: string\n\t\tdataType: int64\n",
            "x.tmdl: line 5: dataType appears twice",
        ),
        (HEAD + "\tcolumn a\n\t\tcolor: red\n", "x.tmdl: line 4: unexpected text"),
        (HEAD + "\tcolumn a\n\t\t\tdeeper\n", "x.tmdl: line 4: unexpected text"),
        (HEAD + "\thierarchy H\n", "x.tmdl: line 3: unexpected text"),
        (HEAD + "\t\tformatString: 0\n", "x.tmdl: line 3: unexpected text"),
        (
            HEAD + "\tpartition P = m\n\t\tmode: import\n\t\tmode: import\n",
            "x.tmdl: line 5: unexpected text",
        ),
        (
            HEAD + "\tpartition P = m\n\t\tcolor: red\n",
            "x.tmdl: line 4: unexpected text",
        ),
        (
            HEAD + "\tpartition P = m\n\t\t\tsource text\n",
            "x.tmdl: line 4: unexpected text",
        ),
        (
            HEAD + "\tdataCategory: Time\n\t\tformatString: 0\n",
            "x.tmdl: line 4: unexpected text",
        ),
        (HEAD + "\tcolumn a\n\tcolumn a\n", "x.tmdl: column 'a' appears twice"),
        (
            HEAD + "\tmeasure M = 1\n\tmeasure M = 2\n",
            "x.tmdl: measure 'M' appears twice",
        ),
        (
            HEAD + "\tpartition P = m\n\tpartition P = m\n",
            "x.tmdl: partition 'P' appears twice",
        ),
    ],
)
def test_parse_table_rejects_anything_it_does_not_read(text: str, message: str) -> None:
    with fails(message):
        parse_table(text, "x.tmdl")


def test_descriptions_and_display_folders_are_read_and_ignored() -> None:
    text = (
        HEAD
        + "\t/// A note\n\tmeasure M = 1\n\t\tformatString: 0\n\t\tdisplayFolder: X\n"
        + "\t\tdescription: y\n\n\tcolumn a\n\t\tdataType: string\n\t\tdisplayFolder: Z\n"
    )
    table = parse_table(text, "x.tmdl")
    assert table.measures == (Measure("M", "1", "0", False),)
    assert table.columns[0].data_type == "string"


def test_column_flags_are_read() -> None:
    text = (
        HEAD
        + "\tcolumn a\n\t\tisHidden\n\t\tisKey\n\t\tsourceColumn: s\n\t\tsummarizeBy: sum\n"
    )
    column = parse_table(text, "x.tmdl").columns[0]
    assert (column.hidden, column.key, column.source, column.summarize_by) == (
        True,
        True,
        "s",
        "sum",
    )


def test_crlf_files_read_like_lf_files(tmp_path: Path) -> None:
    target = copy_model(tmp_path)
    for path in target.rglob("*.tmdl"):
        path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    assert read_model(target) == read_model(DEFINITION)


def test_a_lone_carriage_return_is_refused(tmp_path: Path) -> None:
    target = copy_model(tmp_path)
    path = target / "tables" / "DimVendor.tmdl"
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\r\n", 1))
    with pytest.raises(
        ValueError,
        match="^"
        + re.escape("tables/DimVendor.tmdl: line 1: expected a table line")
        + "$",
    ):
        read_model(target)


def edit_file(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def test_read_model_refuses_a_repeated_measure_name_in_two_tables(
    tmp_path: Path,
) -> None:
    target = copy_model(tmp_path)
    edit_file(
        target / "tables" / "DimVendor.tmdl",
        "\n\tcolumn",
        "\n\tmeasure 'AR Current' = 1\n\n\tcolumn",
    )
    with fails("model: measure 'AR Current' appears twice"):
        read_model(target)


def test_read_model_refuses_a_repeated_relationship(tmp_path: Path) -> None:
    target = copy_model(tmp_path)
    path = target / "relationships.tmdl"
    text = path.read_text(encoding="utf-8")
    block = text.split("\n\n")[0] + "\n\n"
    path.write_text(
        text + block.replace("relationship ", "relationship Again_"), encoding="utf-8"
    )
    with fails(
        "model: relationship 'FactGL.account_id -> DimAccount.account_id' appears twice"
    ):
        read_model(target)


def test_check_unique_finds_a_repeated_table_and_column() -> None:
    table = parse_table("table T\n\n\tcolumn a\n", "x.tmdl")
    with fails("model: table 'T' appears twice"):
        check_unique(Model((table, table), ()))
    two = Table("U", (Column("a", "s", ""), Column("a", "s", "")), ())
    with fails("model: column 'a' appears twice in 'U'"):
        check_unique(Model((two,), ()))


def test_model_files_are_read_strictly(tmp_path: Path) -> None:
    target = copy_model(tmp_path)
    edit_file(target / "model.tmdl", "ref table DimVendor\n", "")
    with fails("model.tmdl: the ref table lines differ from the table files"):
        read_model(target)
    target = copy_model(tmp_path / "b")
    edit_file(target / "model.tmdl", "\tculture: en-US\n", "\tculture en-US\n")
    with fails("model.tmdl: line 2: unexpected text"):
        read_model(target)
    target = copy_model(tmp_path / "c")
    edit_file(target / "database.tmdl", "database FinKit", "model FinKit")
    with fails("database.tmdl: line 1: expected a database line"):
        read_model(target)
    target = copy_model(tmp_path / "d")
    edit_file(
        target / "expressions.tmdl", "expression DataFolder", "expressionDataFolder"
    )
    with fails("expressions.tmdl: line 1: unexpected text"):
        read_model(target)
    target = copy_model(tmp_path / "e")
    edit_file(target / "model.tmdl", "model Model", "table Model")
    with fails("model.tmdl: line 1: expected a model line"):
        read_model(target)


def test_parameters_pin_the_meta_and_not_the_value() -> None:
    model = read_model(DEFINITION)
    assert model.parameters[1] == (
        'FiscalStartMonth | [IsParameterQuery = true, IsParameterQueryRequired = true, Type = "Number"]'
    )
    assert "C:" not in "".join(model.parameters)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (HEAD + "\tcolumn a\n\t\tlineageTag: x\n", "x.tmdl: line 4: unexpected text"),
        (
            HEAD + "\tcolumn a\n\t\tdataType: string\n\tannotation Foo = 1\n",
            "x.tmdl: line 5: unexpected text",
        ),
        (
            HEAD + "\tmeasure M = 1\n\t\tisHidden: true\n",
            "x.tmdl: line 4: wrong form for isHidden",
        ),
        (HEAD + "\t// note\n", "x.tmdl: line 3: unexpected text"),
        (
            HEAD + "\tmeasure M =\n\t\t\tA\n\n\t\t\tB\n",
            "x.tmdl: line 6: unexpected text",
        ),
        ("\ufeff" + HEAD, "x.tmdl: line 1: expected a table line"),
    ],
)
def test_forms_outside_the_accepted_tmdl_form_are_refused(
    text: str, message: str
) -> None:
    with fails(message):
        parse_table(text, "x.tmdl")


def test_a_bom_in_a_file_is_refused_with_a_line_number(tmp_path: Path) -> None:
    target = copy_model(tmp_path)
    path = target / "tables" / "DimVendor.tmdl"
    path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())
    with fails("tables/DimVendor.tmdl: line 1: expected a table line"):
        read_model(target)


def test_a_table_description_line_is_accepted_and_ignored() -> None:
    table = parse_table(HEAD + "\t/// note\n\tcolumn a\n", "x.tmdl")
    assert [c.name for c in table.columns] == ["a"]


@pytest.mark.parametrize(
    "end", ["'Dim Date'.Date", "Fact.'Posting Date'", "'Dim Date'.'The Date'"]
)
def test_a_quoted_relationship_end_with_a_space_is_accepted(end: str) -> None:
    text = f"relationship a\n\tfromColumn: {end}\n\ttoColumn: T.c\n"
    found = parse_relationships(text, "relationships.tmdl")
    assert found[0].from_column == end
    table, column = split_end(end)
    assert " " in table + column


@pytest.mark.parametrize(
    "value", ["Dim Date.Date", "'Dim Date.Date", "'Dim Date'.Date ", "T.c extra"]
)
def test_a_space_outside_quotes_in_an_end_is_refused(value: str) -> None:
    text = f"relationship a\n\tfromColumn: {value}\n\ttoColumn: T.c\n"
    message = "relationships.tmdl: line 2: unexpected text"
    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        parse_relationships(text, "relationships.tmdl")
