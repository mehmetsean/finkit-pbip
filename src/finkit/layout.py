"""Statement layout."""

import heapq
from dataclasses import dataclass

from finkit.model import MapRow


@dataclass(frozen=True)
class LayoutLine:
    line_id: str
    statement: str
    label: str
    order: int


@dataclass(frozen=True)
class Edge:
    parent_id: str
    child_id: str
    sign: int


@dataclass(frozen=True)
class Layout:
    lines: tuple[LayoutLine, ...]
    edges: tuple[Edge, ...]
    order: tuple[str, ...]


def _fail(message: str) -> ValueError:
    return ValueError(f"layout: {message}")


def _check_edges(
    by_id: dict[str, LayoutLine], edges: list[Edge] | tuple[Edge, ...]
) -> dict[str, list[Edge]]:
    children: dict[str, list[Edge]] = {line_id: [] for line_id in by_id}
    seen: set[tuple[str, str]] = set()
    for edge in edges:
        for line_id in (edge.parent_id, edge.child_id):
            if line_id not in by_id:
                raise _fail(
                    f"edge {ascii(edge.parent_id)} -> {ascii(edge.child_id)}: "
                    f"unknown line {ascii(line_id)}"
                )
        if edge.sign not in (1, -1):
            raise _fail(
                f"edge {ascii(edge.parent_id)} -> {ascii(edge.child_id)}: "
                f"sign must be 1 or -1, got {edge.sign}"
            )
        key = (edge.parent_id, edge.child_id)
        if key in seen:
            raise _fail(f"duplicate edge {ascii(key[0])} -> {ascii(key[1])}")
        seen.add(key)
        children[edge.parent_id].append(edge)
    return children


def _check_map(by_id: dict[str, LayoutLine], rows: list[MapRow]) -> set[str]:
    mapped: set[str] = set()
    for row in sorted(rows, key=lambda r: r.account_id):
        found = by_id.get(row.line_id)
        if found is None:
            raise _fail(
                f"map account {ascii(row.account_id)} names line "
                f"{ascii(row.line_id)} which is not in the layout"
            )
        if found.statement != row.statement:
            raise _fail(
                f"line {ascii(row.line_id)} is {found.statement} in the layout "
                f"but {row.statement} in the map (account {ascii(row.account_id)})"
            )
        mapped.add(row.line_id)
    return mapped


def _find_cycle(children: dict[str, list[Edge]], stuck: set[str]) -> list[str]:
    seen: dict[str, int] = {}
    path: list[str] = []
    node = min(stuck)
    while node not in seen:
        seen[node] = len(path)
        path.append(node)
        node = min(e.child_id for e in children[node] if e.child_id in stuck)
    return [*path[seen[node] :], node]


def _sort(by_id: dict[str, LayoutLine], children: dict[str, list[Edge]]) -> list[str]:
    waiting = {line_id: len(children[line_id]) for line_id in by_id}
    parents: dict[str, list[str]] = {line_id: [] for line_id in by_id}
    for parent_id, edges in children.items():
        for edge in edges:
            parents[edge.child_id].append(parent_id)
    ready = [line_id for line_id, count in waiting.items() if count == 0]
    heapq.heapify(ready)
    order: list[str] = []
    while ready:
        line_id = heapq.heappop(ready)
        order.append(line_id)
        for parent_id in parents[line_id]:
            waiting[parent_id] -= 1
            if waiting[parent_id] == 0:
                heapq.heappush(ready, parent_id)
    if len(order) < len(by_id):
        stuck = {line_id for line_id, count in waiting.items() if count > 0}
        cycle = " -> ".join(ascii(x) for x in _find_cycle(children, stuck))
        raise _fail(f"cycle: {cycle}")
    return order


def build_layout(
    lines: list[LayoutLine] | tuple[LayoutLine, ...],
    edges: list[Edge] | tuple[Edge, ...],
    map_rows: list[MapRow] | tuple[MapRow, ...],
) -> Layout:
    by_id: dict[str, LayoutLine] = {}
    for line in lines:
        if line.line_id in by_id:
            raise _fail(f"duplicate line {ascii(line.line_id)}")
        by_id[line.line_id] = line
    labels: dict[str, str] = {}
    for line in lines:
        key = line.label.strip().lower()
        other = labels.get(key)
        if other is not None:
            raise _fail(
                f"lines {ascii(other)} and {ascii(line.line_id)} have the same "
                f"label {ascii(line.label)}, without letter case and outer spaces"
            )
        labels[key] = line.line_id
    children = _check_edges(by_id, edges)
    mapped = _check_map(by_id, list(map_rows))
    for line_id in sorted(by_id):
        has_children = len(children[line_id]) > 0
        if has_children and line_id in mapped:
            raise _fail(f"line {ascii(line_id)} has map accounts and also children")
        if not has_children and line_id not in mapped:
            raise _fail(f"line {ascii(line_id)} has no map account and no children")
        for edge in children[line_id]:
            child = by_id[edge.child_id]
            if by_id[line_id].statement == "PL" and child.statement == "BS":
                raise _fail(
                    f"line {ascii(line_id)} is PL but its child "
                    f"{ascii(edge.child_id)} is BS"
                )
    return Layout(tuple(lines), tuple(edges), tuple(_sort(by_id, children)))


def leaf_factors(layout: Layout) -> tuple[tuple[str, str, int], ...]:
    children: dict[str, list[Edge]] = {}
    for edge in layout.edges:
        children.setdefault(edge.parent_id, []).append(edge)
    factors: dict[str, dict[str, int]] = {}
    for line_id in layout.order:
        if line_id not in children:
            factors[line_id] = {line_id: 1}
            continue
        total: dict[str, int] = {}
        for edge in children[line_id]:
            for leaf, factor in factors[edge.child_id].items():
                total[leaf] = total.get(leaf, 0) + edge.sign * factor
        factors[line_id] = total
    rows = [
        (line_id, leaf, factor)
        for line_id, found in factors.items()
        for leaf, factor in found.items()
        if factor != 0
    ]
    return tuple(sorted(rows))
