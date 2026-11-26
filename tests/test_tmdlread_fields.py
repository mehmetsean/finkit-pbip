import re
import shutil
from dataclasses import replace
from pathlib import Path

import pytest
from hypothesis import event, given
from hypothesis import strategies as st

from finkit.fieldparam import NOTE, parse_rows
from finkit.tmdlread import (
    MAX_FIELDS,
    Column,
    Measure,
    Model,
    Partition,
    Permission,
    Relationship,
    Role,
    Table,
    check_field_parameters,
    check_roles,
    is_field,
    parse_table,
    read_model,
)

ROOT = Path(__file__).resolve().parent.parent
DEFINITION = ROOT / "model" / "FinKit.SemanticModel" / "definition"
FILE = "tables/MetricSelector.tmdl"
SHIPPED = (DEFINITION / FILE).read_text("utf-8")
MODEL = read_model(DEFINITION)
SELECTOR = next(t for t in MODEL.tables if t.name == "MetricSelector")
SHAPE = (
    "field parameter 'MetricSelector': the three columns, their sources, sort by, "
    "group by and metadata differ from the field parameter form"
)
ONLY = (
    "field parameter 'MetricSelector': only three columns and one calculated "
    "partition are accepted"
)
PARTITION = (
    "field parameter 'MetricSelector': needs one calculated partition named like "
    "the table, in import mode"
)
ACTUAL = "    (\"Actual\", NAMEOF('DimStatementLine'[Actual]), 0),"


def fails(message: str) -> pytest.RaisesExc:
    return pytest.raises(ValueError, match=f"^{re.escape(message)}$")


def refused(message: str) -> pytest.RaisesExc:
    return fails(f"{message}. {NOTE}")


def edited(old: str, new: str) -> str:
    assert SHIPPED.count(old) == 1, old
    return SHIPPED.replace(old, new)


def copy_model(tmp_path: Path, old: str, new: str, path: str = FILE) -> Path:
    target = tmp_path / "definition"
    shutil.copytree(DEFINITION, target)
    file = target / path
    text = file.read_text("utf-8")
    assert text.count(old) == 1, old
    file.write_text(text.replace(old, new), "utf-8")
    return target


def with_table(table: Table) -> Model:
    tables = tuple(table if t.name == table.name else t for t in MODEL.tables)
    return replace(MODEL, tables=tables)


def test_the_shipped_table_by_hand() -> None:
    assert [
        (c.name, c.source, c.sort_by, c.group_by, c.hidden) for c in SELECTOR.columns
    ] == [
        (
            "MetricSelector",
            "[Value1]",
            "MetricSelector Order",
            "MetricSelector Fields",
            False,
        ),
        ("MetricSelector Fields", "[Value2]", "MetricSelector Order", "", True),
        ("MetricSelector Order", "[Value3]", "", "", True),
    ]
    assert [c.metadata for c in SELECTOR.columns] == [
        "",
        "ParameterMetadata version 3 kind 2",
        "",
    ]
    (part,) = SELECTOR.partitions
    assert (part.name, part.kind, part.mode) == (
        "MetricSelector",
        "calculated",
        "import",
    )
    assert part.source == "\n".join(
        [
            "{",
            ACTUAL,
            "    (\"Budget\", NAMEOF('DimStatementLine'[Budget]), 1),",
            '    ("Variance percent", '
            "NAMEOF('DimStatementLine'[Variance Percent]), 2),",
            "    (\"Prior year\", NAMEOF('DimStatementLine'[Prior Year]), 3)",
            "}",
        ]
    )
    assert [(r.label, r.measure, r.order) for r in parse_rows(part.source)] == [
        ("Actual", "Actual", 0),
        ("Budget", "Budget", 1),
        ("Variance percent", "Variance Percent", 2),
        ("Prior year", "Prior Year", 3),
    ]


def test_only_the_selector_is_a_field_parameter() -> None:
    assert [t.name for t in MODEL.tables if is_field(t)] == ["MetricSelector"]


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        (
            "\t\t\tgroupByColumn: 'MetricSelector Fields'\n",
            "\t\t\tgroupByColumn: 'MetricSelector Fields'\n" * 2,
            "relatedColumnDetails needs one groupByColumn",
        ),
        (
            "\t\t\tgroupByColumn: 'MetricSelector Fields'\n",
            "\t\t\torderByColumn: x\n",
            "relatedColumnDetails needs one groupByColumn",
        ),
        (
            "\t\t\tgroupByColumn: 'MetricSelector Fields'\n",
            "",
            "relatedColumnDetails needs one groupByColumn",
        ),
        (
            '"version": 3,',
            '"version": 4,',
            "ParameterMetadata must be version 3 and kind 2",
        ),
        ('"kind": 2', '"kind": 3', "ParameterMetadata must be version 3 and kind 2"),
        ('"kind": 2', '"kind": 2.0', "ParameterMetadata must be version 3 and kind 2"),
        (
            '\t\t\t\t  "kind": 2\n',
            '\t\t\t\t  "kind": 2\n\t\t\t\t  "kind": 2\n',
            "ParameterMetadata must be version 3 and kind 2",
        ),
        (
            '\t\t\t\t  "kind": 2\n',
            '\t\t\t\t "kind": 2\n',
            "ParameterMetadata must be version 3 and kind 2",
        ),
    ],
)
def test_a_changed_column_detail_is_refused(old: str, new: str, message: str) -> None:
    with refused(f"MetricSelector.tmdl: {message}"):
        parse_table(edited(old, new), "MetricSelector.tmdl")


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        (
            "\t\trelatedColumnDetails\n",
            "\t\trelatedColumnDetails\n\t\trelatedColumnDetails\n",
            "line 9: relatedColumnDetails appears twice",
        ),
        (
            "\t\textendedProperty ParameterMetadata =\n",
            "\t\textendedProperty ParameterMetadata =\n" * 2,
            "line 18: extendedProperty appears twice",
        ),
        (
            "ParameterMetadata =",
            "Other =",
            "line 17: unexpected text",
        ),
        (
            "\t\trelatedColumnDetails\n",
            "\t\trelatedColumnDetails x\n",
            "line 8: unexpected text",
        ),
        (
            "\t\trelatedColumnDetails\n",
            "\t\trelatedColumnDetails\n\n",
            "line 10: unexpected text",
        ),
        (
            "\t\tisHidden\n\t\tformatString: 0\n",
            "\t\tisHidden\n\t\t\tlineageTag: a\n",
            "line 25: unexpected text",
        ),
        (
            "\t\tmode: import\n",
            "\t\tmode: import\n\t\trelatedColumnDetails\n",
            "line 31: unexpected text",
        ),
    ],
)
def test_an_unknown_line_is_refused(old: str, new: str, message: str) -> None:
    with fails(f"MetricSelector.tmdl: {message}"):
        parse_table(edited(old, new), "MetricSelector.tmdl")


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        (
            '\t\t\t\t    ("Budget"',
            '\t\t\t\t\t    ("Budget"',
            "field parameter row 2 is outside the grammar: "
            + ascii("\t    (\"Budget\", NAMEOF('DimStatementLine'[Budget]), 1),"),
        ),
        (
            '\t\t\t\t    ("Budget"',
            '\n\t\t\t\t    ("Budget"',
            "field parameter row 2 is outside the grammar: ''",
        ),
        (
            "), 3)\n\t\t\t\t}\n",
            "), 3)\n\t\t\t\t}\n\t\t\t\t// x\n",
            "field parameter rows must start with { and end with }",
        ),
        (
            '("Budget"',
            '("actual"',
            "field parameter label 'actual' appears twice",
        ),
        (
            "[Budget]), 1)",
            "[Budget]), 0)",
            "field parameter order 0 appears twice",
        ),
        (
            "[Budget]), 1)",
            "[ACTUAL]), 1)",
            "field parameter measure \"'DimStatementLine'[ACTUAL]\" appears twice",
        ),
    ],
)
def test_a_changed_row_is_refused_with_the_file_name(
    old: str, new: str, message: str
) -> None:
    with refused(f"MetricSelector.tmdl: {message}"):
        parse_table(edited(old, new), "MetricSelector.tmdl")


def test_a_property_line_closes_a_detail_block() -> None:
    old = "\t\t\tgroupByColumn: 'MetricSelector Fields'\n"
    text = edited(old, old + "\t\tisKey\n\t\t\tlineageTag: a\n")
    with fails("MetricSelector.tmdl: line 11: unexpected text"):
        parse_table(text, "MetricSelector.tmdl")


def test_an_empty_source_is_refused() -> None:
    head = SHIPPED.split("\t\tsource =\n")[0]
    message = (
        "MetricSelector.tmdl: field parameter rows must start with { and end with }"
    )
    with refused(message):
        parse_table(head + "\t\tsource =\n\n", "MetricSelector.tmdl")


def test_any_other_calculated_table_is_refused() -> None:
    text = "table T\n\n\tpartition T = calculated\n\t\tmode: import\n\t\tsource =\n\t\t\t\tCALENDAR(1, 2)\n"
    with refused("T.tmdl: field parameter rows must start with { and end with }"):
        parse_table(text, "T.tmdl")


@pytest.mark.parametrize(
    "target",
    [
        "'DimStatementLine'[Nope]",
        "'Nope'[Budget]",
        "'FactGL'[Budget]",
        "'DimStatementLine'[line_id]",
        "'MetricSelector'[MetricSelector]",
    ],
)
def test_a_target_that_is_not_a_measure_is_refused(tmp_path: Path, target: str) -> None:
    model = copy_model(tmp_path, "'DimStatementLine'[Budget]", target)
    shown = ascii(target)
    with refused(
        f"field parameter 'MetricSelector': {shown} is not a measure of the model"
    ):
        read_model(model)


def test_a_target_in_another_letter_case_is_accepted(tmp_path: Path) -> None:
    old = "'DimStatementLine'[Budget]"
    model = copy_model(tmp_path, old, "'dimstatementline'[BUDGET]")
    assert len(read_model(model).tables) == 13


def test_a_long_target_is_cut(tmp_path: Path) -> None:
    model = copy_model(tmp_path, "[Budget]), 1)", f"[{'m' * 120}]), 1)")
    shown = ascii(f"'DimStatementLine'[{'m' * 120}]"[:80])
    with refused(
        f"field parameter 'MetricSelector': {shown} is not a measure of the model"
    ):
        read_model(model)


@pytest.mark.parametrize(
    ("end", "column"),
    [
        ("MetricSelector.MetricSelector", "fromColumn"),
        ("metricselector.MetricSelector", "toColumn"),
        ("'MetricSelector'.MetricSelector", "toColumn"),
    ],
)
def test_a_relationship_to_the_table_is_refused(
    tmp_path: Path, end: str, column: str
) -> None:
    other = "toColumn" if column == "fromColumn" else "fromColumn"
    text = f"relationship x\n\t{column}: {end}\n\t{other}: DimDate.date\n\n"
    first = "relationship FactGL_account_id_DimAccount_account_id\n"
    model = copy_model(tmp_path, first, text + first, "relationships.tmdl")
    ends = {column: end, other: "DimDate.date"}
    shown = ascii(f"{ends['fromColumn']} -> {ends['toColumn']}"[:80])
    with refused(
        f"relationship {shown}: a field parameter table cannot have a relationship"
    ):
        read_model(model)


def test_a_role_filter_on_the_table_is_refused() -> None:
    role = Role("R", (Permission("MetricSelector", "FALSE()"),))
    with refused("role 'R': table 'MetricSelector' is a field parameter"):
        check_roles(replace(MODEL, roles=(role,)))


def test_a_role_file_on_the_table_is_refused(tmp_path: Path) -> None:
    old = "\tmodelPermission: read\n"
    new = old + "\n\ttablePermission MetricSelector = FALSE()\n"
    model = copy_model(tmp_path, old, new, "roles/Payables.tmdl")
    with refused("role 'Payables': table 'MetricSelector' is a field parameter"):
        read_model(model)


@pytest.mark.parametrize(
    "table",
    [
        replace(SELECTOR, measures=(Measure("Extra", "1", "0", False),)),
        replace(SELECTOR, properties=("dataCategory: Time",)),
    ],
)
def test_extra_parts_on_the_table_are_refused(table: Table) -> None:
    with refused(ONLY):
        check_field_parameters(with_table(table))


def test_a_calculation_group_on_the_table_is_refused() -> None:
    group = next(t.group for t in MODEL.tables if t.group is not None)
    with refused(ONLY):
        check_field_parameters(with_table(replace(SELECTOR, group=group)))


@pytest.mark.parametrize(
    "partitions",
    [
        (),
        SELECTOR.partitions * 2,
        (replace(SELECTOR.partitions[0], name="Other"),),
        (replace(SELECTOR.partitions[0], kind="m"),),
        (replace(SELECTOR.partitions[0], mode="directQuery"),),
    ],
)
def test_another_partition_shape_is_refused(
    partitions: tuple[Partition, ...],
) -> None:
    with refused(PARTITION):
        check_field_parameters(with_table(replace(SELECTOR, partitions=partitions)))


def column_changes() -> list[tuple[Column, ...]]:
    a, b, c = SELECTOR.columns
    return [
        (a, b),
        (a, b, c, replace(c, name="More")),
        (b, a, c),
        (replace(a, name="Metric"), b, c),
        (replace(a, source="[Value2]"), b, c),
        (replace(a, sort_by=""), b, c),
        (replace(a, group_by=""), b, c),
        (replace(a, metadata=b.metadata), b, c),
        (a, replace(b, metadata=""), c),
        (a, replace(b, sort_by=""), c),
        (a, replace(b, group_by="MetricSelector"), c),
        (a, b, replace(c, source="[Value4]")),
        (a, b, replace(c, sort_by="MetricSelector")),
    ]


@pytest.mark.parametrize("columns", column_changes())
def test_another_column_shape_is_refused(columns: tuple[Column, ...]) -> None:
    with refused(SHAPE):
        check_field_parameters(with_table(replace(SELECTOR, columns=columns)))


@pytest.mark.parametrize(
    "column",
    [
        replace(SELECTOR.columns[0], hidden=True),
        replace(SELECTOR.columns[0], format_string="0"),
        replace(SELECTOR.columns[0], summarize_by="sum"),
    ],
)
def test_a_presentation_setting_is_read_and_left_to_the_contract(
    column: Column,
) -> None:
    table = replace(SELECTOR, columns=(column, *SELECTOR.columns[1:]))
    check_field_parameters(with_table(table))


def test_a_group_by_on_an_ordinary_table_is_refused() -> None:
    column = Column("a", "string", "", group_by="b")
    model = Model((Table("T", (column,), ()),), ())
    with refused(
        "field parameter 'T': needs one calculated partition named like the table, "
        "in import mode"
    ):
        check_field_parameters(model)


def selector(number: int) -> Table:
    name = f"S{number}"
    a, b, c = SELECTOR.columns
    columns = (
        replace(a, name=name, sort_by=f"{name} Order", group_by=f"{name} Fields"),
        replace(b, name=f"{name} Fields", sort_by=f"{name} Order"),
        replace(c, name=f"{name} Order"),
    )
    part = replace(SELECTOR.partitions[0], name=name)
    return Table(name, columns, (), (part,))


def test_the_table_cap() -> None:
    measures = next(t for t in MODEL.tables if t.name == "DimStatementLine")
    most = tuple(selector(i) for i in range(MAX_FIELDS))
    check_field_parameters(Model((measures, *most), ()))
    assert MAX_FIELDS == 10
    with refused("model: more than 10 field parameter tables"):
        check_field_parameters(Model((measures, *most, selector(99)), ()))


def test_a_relationship_between_other_tables_is_accepted() -> None:
    link = Relationship("A.x", "B.y", "many", "one", "oneDirection", True)
    check_field_parameters(replace(MODEL, relationships=(link,)))


LINES = SHIPPED.split("\n")


@given(
    st.integers(0, len(LINES) - 1),
    st.sampled_from(["drop", "repeat", "tab", "cut", "text"]),
    st.text(alphabet="\t :=[]{}'\"abNAMEOF0123456789,()", max_size=30),
)
def test_a_damaged_table_reads_or_gives_a_clean_error(
    at: int, kind: str, text: str
) -> None:
    lines = list(LINES)
    if kind == "drop":
        del lines[at]
    elif kind == "repeat":
        lines.insert(at, lines[at])
    elif kind == "tab":
        lines[at] = "\t" + lines[at]
    elif kind == "cut":
        lines[at] = lines[at][:-1]
    else:
        lines.insert(at, text)
    try:
        check_field_parameters(with_table(parse_table("\n".join(lines), "m.tmdl")))
        event("read")
    except ValueError as e:
        event("refused")
        assert str(e).isascii()


def test_blank_lines_are_accepted_exactly_where_the_record_says() -> None:
    lines = SHIPPED.rstrip("\n").split("\n")
    metadata = lines.index("\t\textendedProperty ParameterMetadata =")
    source = lines.index("\t\tsource =")
    inside_metadata = range(metadata, lines.index("\t\t\t\t}", metadata))
    under_related = lines.index("\t\trelatedColumnDetails")
    refused = {
        place: f"f: line {place + 3}: unexpected text"
        for place in (under_related, *inside_metadata)
    }
    grammar = "field parameter row {} is outside the grammar: ''"
    rows = [
        "field parameter rows must start with { and end with }",
        *(grammar.format(n) for n in range(1, 5)),
        "field parameter row 4 needs a comma at the end",
    ]
    assert len(lines) - 1 - source == len(rows)
    for offset, message in enumerate(rows):
        refused[source + offset] = f"f: {message}. {NOTE}"
    for place in range(len(lines)):
        text = "\n".join([*lines[: place + 1], "", *lines[place + 1 :]])
        if place in refused:
            with fails(refused[place]):
                parse_table(text, "f")
        else:
            parse_table(text, "f")
    described = SHIPPED.replace(
        "\tcolumn MetricSelector\n", "\t/// a\n\n\tcolumn MetricSelector\n"
    )
    assert described != SHIPPED
    with fails(
        "f: line 3: a /// line is accepted only directly before a column, measure or partition"
    ):
        parse_table(described, "f")
