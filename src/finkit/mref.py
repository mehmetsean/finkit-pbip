"""M steps."""

from collections.abc import Sequence
from dataclasses import dataclass

from finkit.readfile import cut

Cell = str | int | None
Row = tuple[Cell, ...]


def _shown(text: str) -> str:
    return ascii(cut(text))


@dataclass(frozen=True)
class Grid:
    columns: tuple[str, ...]
    rows: tuple[Row, ...]

    def __post_init__(self) -> None:
        if len(set(self.columns)) != len(self.columns):
            raise ValueError("table: a column name appears twice")
        for row in self.rows:
            if len(row) != len(self.columns):
                raise ValueError("table: a row is not as long as the header")
            for cell in row:
                if isinstance(cell, bool) or not (
                    cell is None or isinstance(cell, (str, int))
                ):
                    raise ValueError(
                        "table: a cell must be text, a whole number or null"
                    )


def _index(grid: Grid, column: str) -> int:
    if column not in grid.columns:
        raise ValueError(f"column {_shown(column)} is not in the table")
    return grid.columns.index(column)


def append(tables: Sequence[Grid]) -> Grid:
    if not tables:
        raise ValueError("append needs at least one table")
    columns: list[str] = []
    for table in tables:
        columns.extend(c for c in table.columns if c not in columns)
    rows: list[Row] = []
    for table in tables:
        spot = {c: i for i, c in enumerate(table.columns)}
        for row in table.rows:
            rows.append(tuple(row[spot[c]] if c in spot else None for c in columns))
    return Grid(tuple(columns), tuple(rows))


def merge_left(
    left: Grid,
    left_key: str,
    right: Grid,
    right_key: str,
    expand: tuple[str, ...],
    names: tuple[str, ...],
) -> Grid:
    if len(expand) != len(names):
        raise ValueError("merge: expand and names need the same number of columns")
    a = _index(left, left_key)
    b = _index(right, right_key)
    picks = [_index(right, c) for c in expand]
    for name in names:
        if name in left.columns:
            raise ValueError(f"merge: column {_shown(name)} is already in the table")
    found: dict[str | int, list[Row]] = {}
    for row in right.rows:
        key = row[b]
        if key is None:
            raise ValueError("merge: a null key is not accepted")
        found.setdefault(key, []).append(row)
    rows: list[Row] = []
    for row in left.rows:
        key = row[a]
        if key is None:
            raise ValueError("merge: a null key is not accepted")
        matches = found.get(key, [])
        if not matches:
            rows.append((*row, *(None for _ in picks)))
        for match in matches:
            rows.append((*row, *(match[i] for i in picks)))
    return Grid((*left.columns, *names), tuple(rows))


def unpivot_other(
    grid: Grid, keep: tuple[str, ...], attribute: str, value: str
) -> Grid:
    spots = [_index(grid, c) for c in keep]
    for name in (attribute, value):
        if name in keep:
            raise ValueError(f"unpivot: column {_shown(name)} is a kept column")
    if attribute == value:
        raise ValueError("unpivot: the two new columns need different names")
    moved = [i for i in range(len(grid.columns)) if i not in spots]
    rows: list[Row] = []
    for row in grid.rows:
        for i in moved:
            if row[i] is not None:
                rows.append((*(row[s] for s in spots), grid.columns[i], row[i]))
    return Grid((*keep, attribute, value), tuple(rows))


def pivot(grid: Grid, values: tuple[str, ...], attribute: str, value: str) -> Grid:
    a = _index(grid, attribute)
    v = _index(grid, value)
    if a == v:
        raise ValueError("pivot: the attribute and value columns must differ")
    if len(set(values)) != len(values):
        raise ValueError("pivot: a pivot value appears twice")
    rest = [i for i in range(len(grid.columns)) if i not in (a, v)]
    for name in values:
        if name in (grid.columns[i] for i in rest):
            raise ValueError(f"pivot: column {_shown(name)} is already in the table")
    sums: dict[Row, dict[str, int]] = {}
    for row in grid.rows:
        label = row[a]
        if not isinstance(label, str) or label not in values:
            raise ValueError("pivot: an attribute cell is not in the pivot values")
        cell = row[v]
        if cell is not None and not isinstance(cell, int):
            raise ValueError("pivot: a value cell must be a whole number or null")
        cells = sums.setdefault(tuple(row[i] for i in rest), {})
        if cell is not None:
            cells[label] = cells.get(label, 0) + cell
    columns = (*(grid.columns[i] for i in rest), *values)
    rows = tuple((*key, *(cells.get(x) for x in values)) for key, cells in sums.items())
    return Grid(columns, rows)
