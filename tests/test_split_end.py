import re
from dataclasses import replace
from pathlib import Path

import pytest

from finkit.roleview import Tables, visible
from finkit.sitesvg import relationship_svg
from finkit.tmdlread import (
    CalcGroup,
    CalcItem,
    Column,
    Model,
    Relationship,
    Role,
    Table,
    check_calc_groups,
    read_model,
    split_end,
)

ROOT = Path(__file__).resolve().parent.parent
MODEL = read_model(ROOT / "model" / "FinKit.SemanticModel" / "definition")


@pytest.mark.parametrize(
    ("end", "parts"),
    [
        ("DimDate.date", ("DimDate", "date")),
        ("'A.B'.date", ("A.B", "date")),
        ("A.'b.c'", ("A", "b.c")),
        ("'A.B'.'c.d'", ("A.B", "c.d")),
        ("'A'.b", ("A", "b")),
    ],
)
def test_an_end_is_split_at_the_dot_between_the_names(
    end: str, parts: tuple[str, str]
) -> None:
    assert split_end(end) == parts


def link(source: str, target: str) -> Relationship:
    return Relationship(source, target, "many", "one", "oneDirection", True)


@pytest.mark.parametrize("end", ["'time.calc'.Name", "'Time.Calc'.'Na.me'"])
def test_a_group_table_with_a_dot_cannot_have_a_relationship(end: str) -> None:
    group = CalcGroup(1, (CalcItem("A", "SELECTEDMEASURE()"),))
    table = Table(
        "Time.Calc",
        (
            Column("Name", "string", "", "none", "Name", False, False, "Ordinal"),
            Column("Ordinal", "int64", "0", "none", "Ordinal", True),
        ),
        (),
        group=group,
    )
    model = Model((table,), (link("T.a", end),), ("model discourageImplicitMeasures",))
    shown = ascii(f"T.a -> {end}")
    message = (
        f"relationship {shown}: a calculation group table cannot have a relationship"
    )
    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        check_calc_groups(model)


def test_the_role_rows_follow_a_table_name_with_a_dot() -> None:
    tables = (
        Table("F.x", (Column("k", "string", ""),), ()),
        Table("D.y", (Column("k", "string", ""),), ()),
    )
    model = Model(
        tables,
        (link("'F.x'.k", "'D.y'.k"),),
        roles=(Role("R", ()),),
    )
    data: Tables = {"F.x": (("k",), [("1",)]), "D.y": (("k",), [("1",)])}
    assert visible(model, data, ("R",)) == {"F.x": [("1",)], "D.y": [("1",)]}


def test_the_drawing_places_a_quoted_end() -> None:
    first = MODEL.relationships[0]
    source, column = split_end(first.from_column)
    quoted = replace(first, from_column=f"'{source}'.{column}")
    svg = relationship_svg((quoted,), [t.name for t in MODEL.tables])
    assert svg.count('class="rel"') == 1
