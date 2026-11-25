import csv
from pathlib import Path

from hypothesis import given
from hypothesis import strategies as st

from finkit.layout import Edge, LayoutLine, build_layout, leaf_factors
from finkit.model import MapRow
from finkit.statements import evaluate, running_total

MAPPING = Path(__file__).resolve().parent.parent / "mapping"


def read_csv(name: str) -> list[dict[str, str]]:
    with (MAPPING / name).open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def shipped() -> tuple[tuple[LayoutLine, ...], tuple[Edge, ...], tuple[MapRow, ...]]:
    lines = tuple(
        LayoutLine(r["line_id"], r["statement"], r["label"], int(r["order"]))
        for r in read_csv("layout.csv")
    )
    edges = tuple(
        Edge(r["parent_id"], r["child_id"], int(r["sign"]))
        for r in read_csv("bridge.csv")
    )
    maps = tuple(
        MapRow(r["account_id"], r["statement"], r["line_id"], r["cf_class"])
        for r in read_csv("statement_map.csv")
    )
    return lines, edges, maps


def test_shipped_layout_factors_by_hand() -> None:
    lines, edges, maps = shipped()
    rows = leaf_factors(build_layout(lines, edges, maps))
    found = {(a, b): c for a, b, c in rows}
    assert found[("GROSS_PROFIT", "REVENUE")] == 1
    assert found[("GROSS_PROFIT", "COST_OF_GOODS")] == -1
    assert found[("OPERATING_INCOME", "COST_OF_GOODS")] == -1
    assert found[("OPERATING_INCOME", "OPERATING_EXPENSE")] == -1
    assert found[("NET_INCOME", "DEPRECIATION")] == -1
    assert found[("TOTAL_ASSETS", "ACCUMULATED_DEPRECIATION")] == -1
    assert found[("TOTAL_LIABILITIES_AND_EQUITY", "BANK_LOAN")] == 1
    assert found[("TOTAL_LIABILITIES_AND_EQUITY", "REVENUE")] == 1
    assert found[("CASH", "CASH")] == 1
    assert ("GROSS_PROFIT", "GROSS_PROFIT") not in found
    assert len(rows) == 49


def test_shipped_layout_is_six_levels_deep() -> None:
    lines, edges, maps = shipped()
    build_layout(lines, edges, maps)
    below: dict[str, list[str]] = {}
    for e in edges:
        below.setdefault(e.parent_id, []).append(e.child_id)

    def depth(line_id: str) -> int:
        return 1 + max((depth(c) for c in below.get(line_id, [])), default=-1)

    assert depth("TOTAL_LIABILITIES_AND_EQUITY") == 6
    assert depth("REVENUE") == 0


def test_shared_child_adds_up_and_cancelled_child_is_dropped() -> None:
    lines = [LayoutLine(x, "PL", x, 0) for x in ("A", "B", "C", "D", "E", "F")]
    edges = [
        Edge("A", "B", 1),
        Edge("A", "C", 1),
        Edge("B", "D", 1),
        Edge("C", "D", 1),
        Edge("B", "E", 1),
        Edge("C", "E", -1),
        Edge("F", "A", -1),
    ]
    maps = [MapRow("1", "PL", "D", ""), MapRow("2", "PL", "E", "")]
    rows = leaf_factors(build_layout(lines, edges, maps))
    assert rows == (
        ("A", "D", 2),
        ("B", "D", 1),
        ("B", "E", 1),
        ("C", "D", 1),
        ("C", "E", -1),
        ("D", "D", 1),
        ("E", "E", 1),
        ("F", "D", -2),
    )


def test_a_layout_with_one_leaf_line() -> None:
    maps = [MapRow("1", "PL", "A", "")]
    layout = build_layout([LayoutLine("A", "PL", "A", 0)], [], maps)
    assert leaf_factors(layout) == (("A", "A", 1),)


@st.composite
def layouts(
    draw: st.DrawFn,
) -> tuple[tuple[LayoutLine, ...], tuple[Edge, ...], tuple[MapRow, ...]]:
    count = draw(st.integers(2, 7))
    split = draw(st.integers(0, count))
    lines = tuple(
        LayoutLine(f"L{i}", "PL" if i < split else "BS", f"L{i}", i)
        for i in range(count)
    )
    pairs = [(i, j) for j in range(count) for i in range(j)]
    chosen = draw(st.lists(st.sampled_from(pairs), unique=True, max_size=12))
    edges = tuple(
        Edge(f"L{j}", f"L{i}", draw(st.sampled_from((1, -1)))) for i, j in chosen
    )
    parents = {e.parent_id for e in edges}
    maps = tuple(
        MapRow(
            f"A{x.line_id}",
            x.statement,
            x.line_id,
            "" if x.statement == "PL" else "CASH",
        )
        for x in lines
        if x.line_id not in parents
    )
    return lines, edges, maps


PERIODS = ("2025-01", "2025-02", "2025-03")


@given(layouts(), st.data())
def test_factors_rebuild_every_statement_line(
    found: tuple[tuple[LayoutLine, ...], tuple[Edge, ...], tuple[MapRow, ...]],
    data: st.DataObject,
) -> None:
    lines, edges, maps = found
    layout = build_layout(lines, edges, maps)
    activity = {
        m.line_id: {
            p: data.draw(st.integers(-1000, 1000), label=f"{m.line_id} {p}")
            for p in PERIODS
        }
        for m in maps
    }
    wanted = evaluate(layout, activity, PERIODS)
    statement = {x.line_id: x.statement for x in lines}
    rows = leaf_factors(layout)
    assert len(rows) > 0
    for line_id in statement:
        for p in PERIODS:
            total = 0
            for a, leaf, factor in rows:
                if a != line_id:
                    continue
                series = activity[leaf]
                if statement[a] == "BS":
                    series = running_total(series, PERIODS)
                total += factor * series[p]
            assert total == wanted[line_id][p], (line_id, p)
