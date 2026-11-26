import re
import shutil
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from hypothesis import event, given
from hypothesis import strategies as st

from finkit.tmdlread import (
    MAX_GROUPS,
    MAX_ITEM_NAME,
    MAX_ITEMS,
    CalcGroup,
    CalcItem,
    Column,
    Measure,
    Model,
    Permission,
    Relationship,
    Role,
    Table,
    check_calc_groups,
    check_roles,
    check_unique,
    parse_head,
    parse_table,
    read_model,
)

ROOT = Path(__file__).resolve().parent.parent
DEFINITION = ROOT / "model" / "FinKit.SemanticModel" / "definition"
FILE = "tables/TimeCalc.tmdl"
SHIPPED = (DEFINITION / FILE).read_text("utf-8")
S = "SELECTEDMEASURE()"
PY = f"CALCULATE({S}, SAMEPERIODLASTYEAR(DimDate[date]))"
HEAD = "table T\n\n\tcalculationGroup\n\t\tprecedence: 1\n"
ONE = f"\t\tcalculationItem A = {S}\n"


def fails(message: str) -> pytest.RaisesExc:
    return pytest.raises(ValueError, match=f"^{re.escape(message)}$")


def test_the_shipped_group_by_hand() -> None:
    table = parse_table(SHIPPED, "TimeCalc.tmdl")
    assert table.group == CalcGroup(
        10,
        (
            CalcItem("Current", S),
            CalcItem("YTD", f"CALCULATE({S}, DATESYTD(DimDate[date]))"),
            CalcItem("PriorYear", PY),
            CalcItem("YoYPercent", f"DIVIDE({S} - {PY}, {PY})", '"0.0%"'),
        ),
    )
    assert [(c.name, c.sort_by, c.hidden) for c in table.columns] == [
        ("Name", "Ordinal", False),
        ("Ordinal", "", True),
    ]
    assert table.partitions == () and table.measures == ()


def test_a_table_without_a_group_has_none() -> None:
    assert parse_table("table T\n", "T.tmdl").group is None


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (
            "table T\n\n\tcalculationGroup\n",
            "T.tmdl: calculation group has no precedence",
        ),
        (HEAD, "T.tmdl: calculation group has no items"),
        (
            "table T\n\n\tcalculationGroup\n" + ONE,
            "T.tmdl: calculation group has no precedence",
        ),
        (
            HEAD + "\t\tprecedence: 2\n",
            "T.tmdl: line 5: precedence appears twice",
        ),
        (
            "table T\n\n\tcalculationGroup\n" + ONE + "\t\tprecedence: 1\n",
            "T.tmdl: line 5: precedence must come before the items",
        ),
        (
            HEAD + "\n\tcalculationGroup\n",
            "T.tmdl: line 6: calculationGroup appears twice",
        ),
        (
            "table T\n\n\tcalculationGroup\n\t\tprecedence: 01\n",
            "T.tmdl: line 4: unexpected text",
        ),
        (
            "table T\n\n\tcalculationGroup\n\t\tprecedence: -1\n",
            "T.tmdl: line 4: unexpected text",
        ),
        (
            "table T\n\n\tcalculationGroup\n\t\tprecedence: 10000\n",
            "T.tmdl: line 4: unexpected text",
        ),
        ("table T\n\n\tcalculationGroup x\n", "T.tmdl: line 3: unexpected text"),
        (HEAD + "\t\tdescription: x\n", "T.tmdl: line 5: unexpected text"),
        (
            HEAD + f"\t\tcalculationItem 'A B' = {S}\n",
            "T.tmdl: line 5: unexpected text",
        ),
        (HEAD + "\t\tcalculationItem A =\n", "T.tmdl: line 5: unexpected text"),
        (HEAD + "\t\tcalculationItem A = \n", "T.tmdl: line 5: unexpected text"),
        (HEAD + f"\t\tcalculationItem A =  {S}\n", "T.tmdl: line 5: unexpected text"),
        (HEAD + f"\t\t\tcalculationItem A = {S}\n", "T.tmdl: line 5: unexpected text"),
        (
            HEAD + ONE + '\t\tformatStringDefinition = "0%"\n',
            "T.tmdl: line 6: unexpected text",
        ),
        (
            HEAD + ONE + '\t\t\t\tformatStringDefinition = "0%"\n',
            "T.tmdl: line 6: unexpected text",
        ),
        (HEAD + ONE + "\t\t\tdescription: x\n", "T.tmdl: line 6: unexpected text"),
        (
            HEAD + '\t\t\tformatStringDefinition = "0%"\n',
            "T.tmdl: line 5: formatStringDefinition has no item",
        ),
        (
            HEAD + ONE + '\t\t\tformatStringDefinition = "0%"\n' * 2,
            "T.tmdl: line 7: formatStringDefinition appears twice",
        ),
        (
            HEAD + ONE + "\t\t\tformatStringDefinition = 0%\n",
            "T.tmdl: line 6: format string is outside the grammar: '0%'",
        ),
        (
            HEAD + "\t\tcalculationItem A = [Actual]\n",
            "T.tmdl: line 5: calculation expression is outside the grammar "
            "at position 1: '[Actual]'",
        ),
        (HEAD + ONE + ONE, "T.tmdl: line 6: calculation item 'A' appears twice"),
        (
            HEAD + ONE + f"\t\tcalculationItem a = {S}\n",
            "T.tmdl: line 6: calculation item 'a' appears twice",
        ),
        (
            HEAD + ONE + f"\t\tcalculationItem B = {S}\n" + ONE,
            "T.tmdl: line 7: calculation item 'A' appears twice",
        ),
        (
            "table T\n\n\tdataCategory: Time\n\tdataCategory: Time\n",
            "T.tmdl: line 4: dataCategory appears twice",
        ),
        (
            "table T\n\n\tpartition p = m\n\t\tmode: import\n\t\tsource =\n"
            "\t\t\t\tx\n\t\tsource =\n",
            "T.tmdl: line 7: source appears twice",
        ),
        (
            "table T\n\n\tcolumn a\n\n\tcolumn A\n",
            "T.tmdl: column 'A' appears twice",
        ),
        (
            HEAD + "\t\t\tordinal: 0\n",
            "T.tmdl: line 5: ordinal lines are not accepted, the order of the items is the "
            "order",
        ),
        (
            HEAD + ONE + "\t\t\tordinal: 0\n",
            "T.tmdl: line 6: ordinal lines are not accepted, the order of the items "
            "is the order",
        ),
        (HEAD + ONE + "x\n", "T.tmdl: line 6: unexpected text"),
        (
            HEAD + ONE + "\n\tcolumn Name\n\t\tcalculationItem B = x\n",
            "T.tmdl: line 8: unexpected text",
        ),
    ],
)
def test_group_text_errors(text: str, message: str) -> None:
    with fails(message):
        parse_table(text, "T.tmdl")


def test_the_item_cap_is_exact() -> None:
    items = "".join(f"\t\tcalculationItem A{i} = {S}\n" for i in range(MAX_ITEMS))
    group = parse_table(HEAD + items, "T.tmdl").group
    assert group is not None and len(group.items) == MAX_ITEMS
    line = 5 + MAX_ITEMS
    with fails(f"T.tmdl: line {line}: more than {MAX_ITEMS} calculation items"):
        parse_table(HEAD + items + ONE, "T.tmdl")


def test_the_flag_is_read_in_the_model_file_only() -> None:
    settings, _, _ = parse_head(
        "model Model\n\tdiscourageImplicitMeasures\n", "model.tmdl", "model"
    )
    assert settings == ("model discourageImplicitMeasures",)
    with fails("database.tmdl: line 2: unexpected text"):
        parse_head(
            "database D\n\tdiscourageImplicitMeasures\n", "database.tmdl", "database"
        )
    with fails("model.tmdl: line 2: unexpected text"):
        parse_head("model Model\n\tisHidden\n", "model.tmdl", "model")


def test_the_item_name_cap_is_exact() -> None:
    long = "a" * MAX_ITEM_NAME
    group = parse_table(HEAD + f"\t\tcalculationItem {long} = {S}\n", "T.tmdl").group
    assert group is not None and group.items[0].name == long
    with fails(
        f"T.tmdl: line 5: calculation item name is longer than {MAX_ITEM_NAME} "
        "characters"
    ):
        parse_table(HEAD + f"\t\tcalculationItem {long}a = {S}\n", "T.tmdl")
    assert MAX_ITEM_NAME == 100


@pytest.mark.parametrize(
    "line",
    [
        "\t\tdiscourageImplicitMeasures",
        "discourageImplicitMeasures",
        "\tdiscourageImplicitMeasuresX",
        "\tXdiscourageImplicitMeasures",
        "\tdiscourageImplicitMeasures ",
    ],
)
def test_other_forms_of_the_flag_are_refused(line: str) -> None:
    with fails("model.tmdl: line 2: unexpected text"):
        parse_head(f"model Model\n{line}\n", "model.tmdl", "model")


@pytest.mark.parametrize(
    ("first", "second", "key"),
    [
        ("discourageImplicitMeasures", "discourageImplicitMeasures", None),
        ("discourageImplicitMeasures", "discourageImplicitMeasures: false", None),
        ("discourageImplicitMeasures: false", "discourageImplicitMeasures", None),
        ("culture: en-US", "culture: en-US", "culture"),
        ("culture: en-US", "culture: de-DE", "culture"),
        ("culture: en-US", "Culture: de-DE", "Culture"),
        ("sourceQueryCulture: x", "sourceQueryCulture: y", "sourceQueryCulture"),
    ],
)
def test_a_repeated_head_line_is_refused(
    first: str, second: str, key: str | None
) -> None:
    text = f"model Model\n\t{first}\n\t{second}\n"
    key = key or "discourageImplicitMeasures"
    with fails(f"model.tmdl: line 3: '{key}' appears twice"):
        parse_head(text, "model.tmdl", "model")


@pytest.mark.parametrize(
    ("key", "shown"),
    [
        ("k" * 100, "k" * 76 + " ..."),
        ("\u00e9" * 100, "\\xe9" * 76 + " ..."),
    ],
)
def test_a_long_or_non_ascii_repeated_key_is_cut_and_escaped(
    key: str, shown: str
) -> None:
    text = f"model Model\n\t{key}: a\n\t{key}: b\n"
    with fails(f"model.tmdl: line 3: '{shown}' appears twice"):
        parse_head(text, "model.tmdl", "model")


def test_a_repeated_database_line_is_refused() -> None:
    text = "database D\n\tcompatibilityLevel: 1600\n\tcompatibilityLevel: 1500\n"
    with fails("database.tmdl: line 3: 'compatibilityLevel' appears twice"):
        parse_head(text, "database.tmdl", "database")


@pytest.mark.parametrize(
    ("line", "key"),
    [
        ("\tdiscourageImplicitMeasures\n", "discourageImplicitMeasures"),
        ("\tculture: en-US\n", "culture"),
    ],
)
def test_a_repeated_line_stops_the_reader(tmp_path: Path, line: str, key: str) -> None:
    target = copy_model(tmp_path, "model.tmdl", line, line + line)
    text = (target / "model.tmdl").read_text("utf-8").split("\n")
    second = [n for n, x in enumerate(text, start=1) if x + "\n" == line][1]
    message = f"model.tmdl: line {second}: '{key}' appears twice"
    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        read_model(target)


def copy_model(tmp_path: Path, path: str, old: str, new: str) -> Path:
    target = tmp_path / "definition"
    shutil.copytree(DEFINITION, target)
    file = target / path
    text = file.read_text("utf-8")
    assert text.count(old) == 1
    file.write_text(text.replace(old, new), "utf-8")
    return target


DATED = "DATESYTD(DimDate[date])"
WHERE = "calculation group 'TimeCalc': item 'YTD': "
SHAPE = "calculation group 'TimeCalc': only the Name and Ordinal columns are accepted"


@pytest.mark.parametrize(
    ("path", "old", "new", "message"),
    [
        (
            FILE,
            DATED,
            "DATESYTD(DimDay[date])",
            WHERE + "table 'DimDay' is not in the model",
        ),
        (
            FILE,
            DATED,
            "DATESYTD(DimDate[day])",
            WHERE + "column 'DimDate.day' is not in the model",
        ),
        (
            FILE,
            DATED,
            "DATESYTD(DimDate[period])",
            WHERE + "column 'DimDate.period' is not a date column",
        ),
        (
            "model.tmdl",
            "\tdiscourageImplicitMeasures\n",
            "",
            "model: a calculation group needs discourageImplicitMeasures",
        ),
        (FILE, "\t\tisHidden\n", "", SHAPE),
        (
            "relationships.tmdl",
            "\tfromColumn: FactGL.account_id\n",
            "\tfromColumn: TimeCalc.Name\n",
            "relationship 'TimeCalc.Name -> DimAccount.account_id': a calculation "
            "group table cannot have a relationship",
        ),
        (
            FILE,
            "\n\tcolumn Name\n",
            "\n\tcolumn Extra\n\t\tdataType: string\n\n\tcolumn Name\n",
            SHAPE,
        ),
        (FILE, "\t\tsortByColumn: Ordinal\n", "", SHAPE),
        (FILE, "\tcolumn Name\n", "\tcolumn Label\n", SHAPE),
        (FILE, "sourceColumn: Name", "sourceColumn: name", SHAPE),
        (
            FILE,
            "sortByColumn: Ordinal",
            "sortByColumn: Missing",
            "table 'TimeCalc': sortByColumn 'Missing' is not a column of the table",
        ),
        (
            FILE,
            "\n\tcolumn Name\n",
            "\n\tmeasure M = 1\n\n\tcolumn Name\n",
            SHAPE,
        ),
        (
            FILE,
            "\n\tcolumn Name\n",
            "\n\tpartition p = m\n\t\tmode: import\n\n\tcolumn Name\n",
            SHAPE,
        ),
        (
            FILE,
            "\n\tcolumn Name\n",
            "\n\tdataCategory: Time\n\n\tcolumn Name\n",
            SHAPE,
        ),
        (
            "roles/Payables.tmdl",
            "tablePermission DimCustomer = FALSE()",
            "tablePermission TimeCalc = FALSE()",
            "role 'Payables': table 'TimeCalc' is a calculation group",
        ),
        (
            "tables/DimDate.tmdl",
            "\t\tsourceColumn: period\n",
            "\t\tsourceColumn: period\n\t\tsortByColumn: gone\n",
            "table 'DimDate': sortByColumn 'gone' is not a column of the table",
        ),
    ],
)
def test_model_errors_stop_the_reader(
    tmp_path: Path, path: str, old: str, new: str, message: str
) -> None:
    with fails(message):
        read_model(copy_model(tmp_path, path, old, new))


def shipped() -> Model:
    return read_model(DEFINITION)


def test_two_groups_need_different_precedence() -> None:
    model = shipped()
    table = model.tables[[t.name for t in model.tables].index("TimeCalc")]
    again = replace(table, name="Other")
    with fails("model: calculation group precedence 10 appears twice"):
        check_calc_groups(replace(model, tables=(*model.tables, again)))
    assert table.group is not None
    moved = replace(again, group=replace(table.group, precedence=11))
    check_calc_groups(replace(model, tables=(*model.tables, moved)))


def test_a_built_model_is_checked_without_the_reader() -> None:
    columns = (
        Column("Name", "string", "", "none", "Name", sort_by="Ordinal"),
        Column("Ordinal", "int64", "0", "none", "Ordinal", hidden=True),
    )

    def model(*items: CalcItem) -> Model:
        table = Table("G", columns, (), group=CalcGroup(1, items))
        return Model((table,), (), ("model discourageImplicitMeasures",))

    check_calc_groups(model(CalcItem("A", S)))
    with fails("calculation group 'G': item 'A' appears twice"):
        check_calc_groups(model(CalcItem("A", S), CalcItem("A", S)))
    with fails("calculation expression is outside the grammar at position 1: '1'"):
        check_calc_groups(model(CalcItem("A", "1")))
    with fails("format string is outside the grammar: '1'"):
        check_calc_groups(model(CalcItem("A", S, "1")))
    with fails("role 'R': table 'G' is a calculation group"):
        check_roles(
            replace(
                model(CalcItem("A", S)),
                roles=(Role("R", (Permission("G", "FALSE()"),)),),
            )
        )


item_names = st.from_regex(r"[A-Za-z][A-Za-z0-9_]{0,10}", fullmatch=True)
expressions = st.sampled_from([S, PY, f"DIVIDE({S}, {PY})"])
formats = st.sampled_from(["", '"0%"', '"#,0.00"'])


@given(
    st.integers(0, 9999),
    st.lists(
        st.tuples(item_names, expressions, formats),
        min_size=1,
        max_size=6,
        unique_by=lambda x: x[0].casefold(),
    ),
)
def test_written_groups_are_read_back(
    precedence: int, items: list[tuple[str, str, str]]
) -> None:
    text = f"table G\n\n\tcalculationGroup\n\t\tprecedence: {precedence}\n\n"
    for name, expression, shown in items:
        text += f"\t\tcalculationItem {name} = {expression}\n\n"
        if shown:
            text += f"\t\t\tformatStringDefinition = {shown}\n\n"
    group = parse_table(text, "G.tmdl").group
    assert group == CalcGroup(precedence, tuple(CalcItem(*x) for x in items))


lines = st.lists(
    st.sampled_from(
        [
            "",
            "\tcalculationGroup",
            "\t\tprecedence: 1",
            f"\t\tcalculationItem A = {S}",
            "\t\tcalculationItem B = x",
            '\t\t\tformatStringDefinition = "0%"',
            "\t\t\tordinal: 1",
            "\tcolumn Name",
            "\t\tdataType: string",
            "x",
        ]
    )
    | st.text(alphabet="\t calculationItemGroup=:", max_size=12),
    max_size=12,
)


@given(lines)
def test_any_lines_are_read_or_refused_with_a_value_error(body: list[str]) -> None:
    try:
        parse_table("\n".join(["table T", *body]), "T.tmdl")
    except ValueError as e:
        event(str(e).rsplit(": ", 1)[-1][:30])
        assert str(e).startswith("T.tmdl: ")
    else:
        event("read")


GROUP_COLUMN_CHANGES: list[tuple[int, Callable[[Column], Column]]] = [
    (0, lambda c: replace(c, name="Other", sort_by="")),
    (0, lambda c: replace(c, data_type="int64")),
    (0, lambda c: replace(c, format_string="0")),
    (0, lambda c: replace(c, summarize_by="sum")),
    (0, lambda c: replace(c, source="x")),
    (0, lambda c: replace(c, hidden=True)),
    (0, lambda c: replace(c, key=True)),
    (0, lambda c: replace(c, sort_by="")),
    (1, lambda c: replace(c, key=True)),
    (1, lambda c: replace(c, summarize_by="sum")),
]


@pytest.mark.parametrize(("at", "change"), GROUP_COLUMN_CHANGES)
def test_every_fact_of_the_group_columns_is_checked(
    at: int, change: Callable[[Column], Column]
) -> None:
    model = shipped()
    tables = []
    for table in model.tables:
        if table.group is not None:
            columns = list(table.columns)
            columns[at] = change(columns[at])
            table = replace(table, columns=tuple(columns))
        tables.append(table)
    with fails(SHAPE):
        check_calc_groups(replace(model, tables=tuple(tables)))


def built(*groups: Table, links: tuple[Relationship, ...] = ()) -> Model:
    date = Table("DimDate", (Column("date", "dateTime", ""),), ())
    return Model((date, *groups), links, ("model discourageImplicitMeasures",))


def group_table(name: str, precedence: int, *items: CalcItem) -> Table:
    columns = (
        Column("Name", "string", "", "none", "Name", sort_by="Ordinal"),
        Column("Ordinal", "int64", "0", "none", "Ordinal", hidden=True),
    )
    group = CalcGroup(precedence, items or (CalcItem("A", S),))
    return Table(name, columns, (), group=group)


@pytest.mark.parametrize("kind", ["int64", "double", "string", "boolean", ""])
def test_a_column_of_another_type_is_not_a_date_column(kind: str) -> None:
    table = group_table("G", 1, CalcItem("A", PY))
    other = Table("DimDate", (Column("date", kind, ""),), ())
    model = Model((other, table), (), ("model discourageImplicitMeasures",))
    with fails(
        "calculation group 'G': item 'A': column 'DimDate.date' is not a date column"
    ):
        check_calc_groups(model)


def test_the_item_checks_of_a_built_model() -> None:
    with fails("calculation group 'G': item 'a' appears twice"):
        check_calc_groups(
            built(group_table("G", 1, CalcItem("A", S), CalcItem("a", S)))
        )
    check_calc_groups(built(group_table("G", 1, CalcItem("a" * MAX_ITEM_NAME, S))))
    with fails("calculation item name is longer than 100 characters"):
        check_calc_groups(
            built(group_table("G", 1, CalcItem("a" * (MAX_ITEM_NAME + 1), S)))
        )


def test_the_group_cap_is_exact() -> None:
    tables = [group_table(f"G{i}", i) for i in range(MAX_GROUPS + 1)]
    check_calc_groups(built(*tables[:MAX_GROUPS]))
    with fails("model: more than 10 calculation groups"):
        check_calc_groups(built(*tables))


@pytest.mark.parametrize(
    ("source", "target", "active"),
    [
        ("G.Name", "DimDate.date", True),
        ("DimDate.date", "G.Name", True),
        ("DimDate.date", "G.Name", False),
        ("'G'.Name", "DimDate.date", True),
        ("g.Name", "DimDate.date", True),
    ],
)
def test_a_relationship_with_a_group_table_is_refused(
    source: str, target: str, active: bool
) -> None:
    link = Relationship(source, target, "many", "one", "oneDirection", active)
    with fails(
        f"relationship {ascii(f'{source} -> {target}')}: a calculation group table "
        "cannot have a relationship"
    ):
        check_calc_groups(built(group_table("G", 1), links=(link,)))


def test_many_columns_and_the_most_items_are_checked_fast() -> None:
    wide = Table(
        "DimDate",
        (
            *(Column(f"c{i}", "string", "") for i in range(50_000)),
            Column("date", "dateTime", ""),
        ),
        (),
    )
    items = tuple(CalcItem(f"A{i}", PY) for i in range(MAX_ITEMS))
    groups = [group_table(f"G{i}", i, *items) for i in range(MAX_GROUPS)]
    model = Model((wide, *groups), (), ("model discourageImplicitMeasures",))
    start = time.process_time()
    check_calc_groups(model)
    assert time.process_time() - start < 5


@pytest.mark.parametrize(
    ("model", "message"),
    [
        (
            Model((Table("A", (), ()), Table("a", (), ())), ()),
            "model: table 'a' appears twice",
        ),
        (
            Model(
                (
                    Table(
                        "A",
                        (Column("c", "string", ""), Column("C", "string", "")),
                        (),
                    ),
                ),
                (),
            ),
            "model: column 'C' appears twice in 'A'",
        ),
        (
            Model(
                (
                    Table("A", (), (Measure("m", "1", "", False),)),
                    Table("B", (), (Measure("M", "1", "", False),)),
                ),
                (),
            ),
            "model: measure 'M' appears twice",
        ),
        (
            Model((), (), roles=(Role("R", ()), Role("r", ()))),
            "model: role 'r' appears twice",
        ),
        (
            Model((), (), parameters=("P | [a]", "p | [a]")),
            "model: parameter 'p' appears twice",
        ),
    ],
)
def test_model_names_differ_by_more_than_letter_case(
    model: Model, message: str
) -> None:
    with fails(message):
        check_unique(model)
