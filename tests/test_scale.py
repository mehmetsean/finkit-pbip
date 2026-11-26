import re
import time

import pytest

from finkit import tmdlread
from finkit.compare import statement_values
from finkit.contract import contract_of, snapshot_of
from finkit.tmdlread import (
    Column,
    Measure,
    Model,
    Relationship,
    Table,
    check_unique,
    parse_relationships,
    parse_table,
)

COUNT = 50_000
PLANTED = 20_000
LIMIT = 5.0


def seconds(call: object) -> float:
    assert callable(call)
    start = time.process_time()
    call()
    return time.process_time() - start


def test_parse_table_with_many_columns_and_a_repeat_at_the_end() -> None:
    body = "".join(f"\tcolumn c{i}\n\t\tdataType: string\n\n" for i in range(COUNT))
    assert seconds(lambda: parse_table("table T\n\n" + body, "x.tmdl")) < LIMIT
    table = parse_table("table T\n\n" + body, "x.tmdl")
    assert len(table.columns) == COUNT
    with pytest.raises(
        ValueError, match="^" + re.escape("x.tmdl: column 'c0' appears twice") + "$"
    ):
        parse_table("table T\n\n" + body + "\tcolumn c0\n", "x.tmdl")


def test_parse_table_with_many_measures_and_a_repeat_at_the_end() -> None:
    body = "".join(
        f"\tmeasure m{i} = {i}\n\t\tformatString: 0\n\n" for i in range(COUNT)
    )
    assert seconds(lambda: parse_table("table T\n\n" + body, "x.tmdl")) < LIMIT
    with pytest.raises(
        ValueError, match="^" + re.escape("x.tmdl: measure 'm0' appears twice") + "$"
    ):
        parse_table("table T\n\n" + body + "\tmeasure m0 = 1\n", "x.tmdl")


def test_parse_relationships_with_many_blocks() -> None:
    text = "".join(
        f"relationship R{i}\n\tfromColumn: A.x{i}\n\ttoColumn: B.y\n\n"
        for i in range(COUNT)
    )
    assert seconds(lambda: parse_relationships(text, "r.tmdl")) < LIMIT


def big_model() -> Model:
    tables = tuple(
        Table(
            f"T{i}", (Column("a", "string", ""),), (Measure(f"M{i}", "1", "0", False),)
        )
        for i in range(COUNT)
    )
    relations = tuple(
        Relationship(f"T{i}.a", "T0.a", "many", "one", "oneDirection", True)
        for i in range(1, COUNT)
    )
    return Model(tables, relations)


def test_check_unique_and_the_contract_on_many_tables_and_relationships() -> None:
    model = big_model()
    assert seconds(lambda: check_unique(model)) < LIMIT
    assert seconds(lambda: contract_of(model)) < LIMIT
    assert seconds(lambda: snapshot_of(model)) < LIMIT
    last = model.tables[-1]
    with pytest.raises(
        ValueError, match="^" + re.escape("model: table 'T1' appears twice") + "$"
    ):
        check_unique(Model((*model.tables, Table("T1", (), ())), ()))
    with pytest.raises(
        ValueError, match="^" + re.escape("model: measure 'M1' appears twice") + "$"
    ):
        check_unique(
            Model(
                (
                    *model.tables,
                    Table(
                        "U", (), last.measures[:0] + (Measure("M1", "1", "0", False),)
                    ),
                ),
                (),
            )
        )
    with pytest.raises(
        ValueError,
        match="^" + re.escape("model: relationship 'T1.a -> T0.a' appears twice") + "$",
    ):
        check_unique(Model((), (*model.relationships, model.relationships[0])))
    columns = tuple(Column(f"c{i}", "s", "") for i in range(COUNT))
    with pytest.raises(
        ValueError,
        match="^" + re.escape("model: column 'c0' appears twice in 'W'") + "$",
    ):
        check_unique(Model((Table("W", (*columns, columns[0]), ()),), ()))


def test_statement_values_with_one_line_and_many_periods() -> None:
    periods = [f"{y:04d}-{m:02d}" for y in range(1, 5000) for m in range(1, 13)][:COUNT]
    assert len(periods) == COUNT
    header = ["statement", "line_id", "label", "period", "amount_cents"]
    for statement in ("PL", "BS"):
        rows = [[statement, "L", "L", p, "1"] for p in periods]
        files = {"statements.csv": (header, rows)}
        start = time.process_time()
        found = statement_values(files, 1)
        assert time.process_time() - start < LIMIT
        assert len(found["Statement Amount"]) == COUNT
        assert found["YTD"][("YTD", "L", "0001-01")] == 1
        if statement == "PL":
            assert found["YTD"][("YTD", "L", "0001-12")] == 12
            assert found["YTD"][("YTD", "L", "0001-07")] == 7
            assert found["Prior Year"][("Prior Year", "L", "0002-01")] == 1
        else:
            assert found["Prior Year"][("Prior Year", "L", "0002-01")] == 1


def quadratic_repeat(names: list[str]) -> str | None:
    seen: list[str] = []
    for name in names:
        if name.lower() in seen:
            return name
        seen.append(name.lower())
    return None


def fastest(model: Model) -> float:
    return min(seconds(lambda: check_unique(model)) for _ in range(3))


def test_a_quadratic_search_is_far_slower_than_the_real_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model = Model(tuple(Table(f"T{i}", (), ()) for i in range(PLANTED)), ())
    real = fastest(model)
    monkeypatch.setattr(tmdlread, "_first_repeat", quadratic_repeat)
    assert seconds(lambda: check_unique(model)) > 10 * real
