import ast
import re
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from finkit.layout import Edge, LayoutLine, build_layout
from finkit.model import MapRow

SRC = Path(__file__).resolve().parent.parent / "src" / "finkit"


def line(line_id: str, statement: str = "PL") -> LayoutLine:
    return LayoutLine(line_id, statement, line_id.title(), 0)


def leaf(account: str, line_id: str, statement: str = "PL") -> MapRow:
    return MapRow(account, statement, line_id, "" if statement == "PL" else "CASH")


def fails(message: str) -> pytest.RaisesExc:
    return pytest.raises(ValueError, match="^" + re.escape(message) + "$")


def test_order_puts_children_first_and_breaks_ties_by_line_id() -> None:
    lines = [line("B"), line("A"), line("D"), line("C")]
    edges = [Edge("A", "B", 1), Edge("C", "D", -1)]
    rows = [leaf("1", "B"), leaf("2", "D")]
    layout = build_layout(lines, edges, rows)
    assert layout.order == ("B", "A", "D", "C")


def test_order_does_not_depend_on_input_order() -> None:
    lines = [line("P"), line("X"), line("Y"), line("Q")]
    edges = [Edge("P", "X", 1), Edge("P", "Y", -1), Edge("Q", "P", 1)]
    rows = [leaf("1", "X"), leaf("2", "Y")]
    one = build_layout(lines, edges, rows)
    two = build_layout(lines[::-1], edges[::-1], rows[::-1])
    assert one.order == two.order == ("X", "Y", "P", "Q")


def test_layout_keeps_lines_and_edges() -> None:
    layout = build_layout([line("A")], [], [leaf("1", "A")])
    assert layout.lines == (line("A"),)
    assert layout.edges == ()
    with pytest.raises(
        FrozenInstanceError,
        match="^" + re.escape("cannot assign to field 'order'") + "$",
    ):
        layout.order = ()  # type: ignore[misc]


def test_subtotal_may_sit_on_the_other_statement() -> None:
    lines = [line("NI"), line("REVENUE"), line("CE", "BS")]
    edges = [Edge("NI", "REVENUE", 1), Edge("CE", "NI", 1)]
    layout = build_layout(lines, edges, [leaf("1", "REVENUE")])
    assert layout.order == ("REVENUE", "NI", "CE")


def test_duplicate_line() -> None:
    with fails("layout: duplicate line 'A'"):
        build_layout([line("A"), line("A")], [], [leaf("1", "A")])


@pytest.mark.parametrize("label", ["Alpha", "ALPHA", "alpha", " Alpha "])
def test_two_lines_with_one_label(label: str) -> None:
    lines = [LayoutLine("A", "PL", "Alpha", 0), LayoutLine("B", "BS", label, 0)]
    rows = [leaf("1", "A"), leaf("2", "B", "BS")]
    message = f"layout: lines 'A' and 'B' have the same label {label!r}, "
    with fails(message + "without letter case and outer spaces"):
        build_layout(lines, [], rows)


def test_unknown_parent_in_edge() -> None:
    with fails("layout: edge 'Z' -> 'A': unknown line 'Z'"):
        build_layout([line("A")], [Edge("Z", "A", 1)], [leaf("1", "A")])


def test_unknown_child_in_edge() -> None:
    with fails("layout: edge 'A' -> 'Z': unknown line 'Z'"):
        build_layout([line("A")], [Edge("A", "Z", 1)], [leaf("1", "A")])


@pytest.mark.parametrize("sign", [0, 2, -2])
def test_bad_sign(sign: int) -> None:
    with fails(f"layout: edge 'A' -> 'B': sign must be 1 or -1, got {sign}"):
        build_layout([line("A"), line("B")], [Edge("A", "B", sign)], [leaf("1", "B")])


def test_duplicate_edge() -> None:
    edges = [Edge("A", "B", 1), Edge("A", "B", -1)]
    with fails("layout: duplicate edge 'A' -> 'B'"):
        build_layout([line("A"), line("B")], edges, [leaf("1", "B")])


def test_map_line_missing_from_layout() -> None:
    rows = [leaf("1", "A"), leaf("7", "NOPE")]
    with fails("layout: map account '7' names line 'NOPE' which is not in the layout"):
        build_layout([line("A")], [], rows)


def test_map_statement_differs_from_layout() -> None:
    with fails("layout: line 'A' is PL in the layout but BS in the map (account '1')"):
        build_layout([line("A")], [], [leaf("1", "A", "BS")])


def test_line_that_is_leaf_and_parent() -> None:
    rows = [leaf("1", "A"), leaf("2", "B")]
    with fails("layout: line 'A' has map accounts and also children"):
        build_layout([line("A"), line("B")], [Edge("A", "B", 1)], rows)


def test_orphan_line() -> None:
    with fails("layout: line 'B' has no map account and no children"):
        build_layout([line("A"), line("B")], [], [leaf("1", "A")])


def test_pl_line_cannot_have_a_bs_child() -> None:
    edges = [Edge("A", "B", 1)]
    with fails("layout: line 'A' is PL but its child 'B' is BS"):
        build_layout([line("A"), line("B", "BS")], edges, [leaf("1", "B", "BS")])


def test_cycle_names_the_lines() -> None:
    lines = [line("A"), line("B"), line("C"), line("D")]
    edges = [Edge("A", "B", 1), Edge("B", "C", 1), Edge("C", "A", 1)]
    edges.append(Edge("C", "D", 1))
    with fails("layout: cycle: 'A' -> 'B' -> 'C' -> 'A'"):
        build_layout(lines, edges, [leaf("1", "D")])


def test_self_edge_is_a_cycle() -> None:
    with fails("layout: cycle: 'A' -> 'A'"):
        build_layout(
            [line("A"), line("B")],
            [Edge("A", "A", 1), Edge("A", "B", 1)],
            [leaf("1", "B")],
        )


def test_line_above_a_cycle_is_not_named() -> None:
    lines = [line("A"), line("B"), line("C"), line("Z")]
    edges = [Edge("Z", "A", 1), Edge("A", "B", 1), Edge("B", "A", 1), Edge("B", "C", 1)]
    with fails("layout: cycle: 'A' -> 'B' -> 'A'"):
        build_layout(lines, edges, [leaf("1", "C")])


@st.composite
def planted_cycles(draw: st.DrawFn) -> tuple[list[str], list[Edge], list[str]]:
    size = draw(st.integers(min_value=1, max_value=6))
    ring = [f"N{i}" for i in range(size)]
    edges = [Edge(ring[i], ring[(i + 1) % size], 1) for i in range(size)]
    leaves = [f"L{i}" for i in range(draw(st.integers(min_value=1, max_value=3)))]
    for node in ring:
        pick = draw(st.sampled_from(leaves))
        edges.append(Edge(node, pick, draw(st.sampled_from([1, -1]))))
    chords = draw(st.lists(st.tuples(st.sampled_from(ring), st.sampled_from(ring))))
    seen = {(e.parent_id, e.child_id) for e in edges}
    for parent, child in chords:
        if (parent, child) not in seen:
            seen.add((parent, child))
            edges.append(Edge(parent, child, 1))
    order = draw(st.permutations(edges))
    return ring, list(order), leaves


@given(planted_cycles())
def test_every_planted_cycle_is_rejected(
    case: tuple[list[str], list[Edge], list[str]],
) -> None:
    ring, edges, leaves = case
    lines = [line(i) for i in ring + leaves]
    rows = [leaf(f"acc-{i}", i) for i in leaves]
    with pytest.raises(
        ValueError, match=r"^layout: cycle: '[A-Z0-9]+'( -> '[A-Z0-9]+')+$"
    ) as caught:
        build_layout(lines, edges, rows)
    named = re.findall(r"'([A-Z0-9]+)'", str(caught.value))
    assert len(named) >= 2
    assert set(named) <= set(ring)


def test_layout_module_has_no_io() -> None:
    tree = ast.parse((SRC / "layout.py").read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(a.name for a in node.names)
        if isinstance(node, ast.ImportFrom):
            found.add(node.module or "")
    assert found <= {"dataclasses", "heapq", "finkit.model"}
