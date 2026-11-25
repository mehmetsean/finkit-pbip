import re
from typing import cast

import pytest
from hypothesis import event, given
from hypothesis import strategies as st

from finkit.mref import Cell, Grid, append, merge_left, pivot, unpivot_other


def fails(message: str) -> pytest.RaisesExc:
    return pytest.raises(ValueError, match=f"\\A{re.escape(message)}\\Z")


def grid(columns: tuple[str, ...], *rows: tuple[Cell, ...]) -> Grid:
    return Grid(columns, tuple(rows))


def test_append_with_the_same_columns_by_hand() -> None:
    first = grid(("a", "b"), ("x", 1), ("y", 2))
    second = grid(("a", "b"), ("z", 3))
    assert append([first, second]) == grid(("a", "b"), ("x", 1), ("y", 2), ("z", 3))


def test_append_unions_the_columns_and_fills_nulls() -> None:
    first = grid(("a", "b"), ("x", 1))
    second = grid(("b", "c"), (2, "k"))
    assert append([first, second]) == grid(
        ("a", "b", "c"), ("x", 1, None), (None, 2, "k")
    )


def test_append_of_one_table_is_that_table() -> None:
    one = grid(("a",), ("x",))
    assert append([one]) == one


def test_append_keeps_an_empty_table_header() -> None:
    assert append([grid(("a",)), grid(("a",), ("x",))]) == grid(("a",), ("x",))


def test_append_of_nothing_is_refused() -> None:
    with fails("append needs at least one table"):
        append([])


LEFT = grid(
    ("invoice", "party", "cents"),
    ("I1", "C1", 100),
    ("I2", "C2", 200),
    ("I3", "C9", 300),
    ("I4", "C1", 400),
)
RIGHT = grid(("id", "name"), ("C1", "Atlas"), ("C2", "Birch"))


def test_merge_left_by_hand() -> None:
    result = merge_left(LEFT, "party", RIGHT, "id", ("name",), ("customer_name",))
    assert result == grid(
        ("invoice", "party", "cents", "customer_name"),
        ("I1", "C1", 100, "Atlas"),
        ("I2", "C2", 200, "Birch"),
        ("I3", "C9", 300, None),
        ("I4", "C1", 400, "Atlas"),
    )


def test_merge_left_with_a_repeated_right_key_repeats_the_left_row() -> None:
    right = grid(("id", "name"), ("C1", "Atlas"), ("C1", "Atlas 2"))
    one = grid(("party",), ("C1",), ("C7",))
    assert merge_left(one, "party", right, "id", ("name",), ("n",)) == grid(
        ("party", "n"), ("C1", "Atlas"), ("C1", "Atlas 2"), ("C7", None)
    )


def test_merge_left_with_an_empty_right_table_keeps_every_left_row() -> None:
    right = grid(("id", "name"))
    result = merge_left(LEFT, "party", right, "id", ("name",), ("n",))
    assert [r[3] for r in result.rows] == [None, None, None, None]
    assert len(result.rows) == 4


def test_merge_left_with_an_empty_left_table_is_empty() -> None:
    result = merge_left(grid(("party",)), "party", RIGHT, "id", ("name",), ("n",))
    assert result == grid(("party", "n"))


def test_merge_left_does_not_match_text_with_a_number() -> None:
    one = grid(("k",), (1,))
    two = grid(("k", "v"), ("1", "x"))
    assert merge_left(one, "k", two, "k", ("v",), ("v",)).rows == ((1, None),)


@pytest.mark.parametrize(
    ("left", "right", "message"),
    [
        (
            grid(("k",), (None,)),
            grid(("k", "v"), ("a", "x")),
            "merge: a null key is not accepted",
        ),
        (
            grid(("k",), ("a",)),
            grid(("k", "v"), (None, "x")),
            "merge: a null key is not accepted",
        ),
    ],
)
def test_merge_left_refuses_a_null_key(left: Grid, right: Grid, message: str) -> None:
    with fails(message):
        merge_left(left, "k", right, "k", ("v",), ("w",))


def test_merge_left_errors() -> None:
    with fails("merge: expand and names need the same number of columns"):
        merge_left(LEFT, "party", RIGHT, "id", ("name",), ())
    with fails("column 'nope' is not in the table"):
        merge_left(LEFT, "nope", RIGHT, "id", ("name",), ("n",))
    with fails("column 'nope' is not in the table"):
        merge_left(LEFT, "party", RIGHT, "nope", ("name",), ("n",))
    with fails("column 'nope' is not in the table"):
        merge_left(LEFT, "party", RIGHT, "id", ("nope",), ("n",))
    with fails("merge: column 'cents' is already in the table"):
        merge_left(LEFT, "party", RIGHT, "id", ("name",), ("cents",))


WIDE = grid(
    ("account", "2025-01", "2025-02", "2025-03"),
    ("4000", 10, 20, None),
    ("5000", None, 5, 7),
)


def test_unpivot_by_hand_drops_nulls() -> None:
    assert unpivot_other(WIDE, ("account",), "period", "cents") == grid(
        ("account", "period", "cents"),
        ("4000", "2025-01", 10),
        ("4000", "2025-02", 20),
        ("5000", "2025-02", 5),
        ("5000", "2025-03", 7),
    )


def test_unpivot_keeps_a_zero() -> None:
    zero = grid(("k", "a"), ("x", 0))
    assert unpivot_other(zero, ("k",), "p", "v").rows == (("x", "a", 0),)


def test_unpivot_with_every_column_kept_has_no_rows() -> None:
    result = unpivot_other(WIDE, WIDE.columns, "p", "v")
    assert result == grid((*WIDE.columns, "p", "v"))


def test_unpivot_errors() -> None:
    with fails("column 'nope' is not in the table"):
        unpivot_other(WIDE, ("nope",), "p", "v")
    with fails("unpivot: column 'account' is a kept column"):
        unpivot_other(WIDE, ("account",), "account", "v")
    with fails("unpivot: column 'account' is a kept column"):
        unpivot_other(WIDE, ("account",), "p", "account")
    with fails("unpivot: the two new columns need different names"):
        unpivot_other(WIDE, ("account",), "p", "p")


LONG = grid(
    ("account", "period", "cents"),
    ("4000", "2025-01", 10),
    ("4000", "2025-02", 20),
    ("5000", "2025-02", 2),
    ("5000", "2025-03", 7),
    ("5000", "2025-02", 3),
)


def test_pivot_by_hand_sums_and_leaves_missing_cells_null() -> None:
    result = pivot(LONG, ("2025-01", "2025-02", "2025-03"), "period", "cents")
    assert result == WIDE


def test_pivot_value_order_sets_the_column_order() -> None:
    result = pivot(LONG, ("2025-03", "2025-01", "2025-02"), "period", "cents")
    assert result.columns == ("account", "2025-03", "2025-01", "2025-02")
    assert result.rows[0] == ("4000", None, 10, 20)


def test_pivot_with_only_null_values_gives_a_null_cell() -> None:
    nulls = grid(("k", "p", "v"), ("x", "a", None))
    assert pivot(nulls, ("a",), "p", "v") == grid(("k", "a"), ("x", None))


def test_pivot_of_no_rows_has_the_header_only() -> None:
    assert pivot(grid(("k", "p", "v")), ("a",), "p", "v") == grid(("k", "a"))


def test_pivot_errors() -> None:
    with fails("column 'nope' is not in the table"):
        pivot(LONG, ("a",), "nope", "cents")
    with fails("column 'nope' is not in the table"):
        pivot(LONG, ("a",), "period", "nope")
    with fails("pivot: the attribute and value columns must differ"):
        pivot(LONG, ("a",), "period", "period")
    with fails("pivot: a pivot value appears twice"):
        pivot(LONG, ("a", "a"), "period", "cents")
    with fails("pivot: column 'account' is already in the table"):
        pivot(LONG, ("account",), "period", "cents")
    with fails("pivot: an attribute cell is not in the pivot values"):
        pivot(LONG, ("2025-01",), "period", "cents")
    bad = grid(("k", "p", "v"), ("x", None, 1))
    with fails("pivot: an attribute cell is not in the pivot values"):
        pivot(bad, ("a",), "p", "v")
    text = grid(("k", "p", "v"), ("x", "a", "t"))
    with fails("pivot: a value cell must be a whole number or null"):
        pivot(text, ("a",), "p", "v")


def test_grid_errors() -> None:
    with fails("table: a column name appears twice"):
        Grid(("a", "a"), ())
    with fails("table: a row is not as long as the header"):
        Grid(("a",), (("x", "y"),))
    with fails("table: a row is not as long as the header"):
        Grid(("a", "b"), (("x",),))
    with fails("table: a cell must be text, a whole number or null"):
        Grid(("a",), ((True,),))
    with fails("table: a cell must be text, a whole number or null"):
        Grid(("a",), ((cast(Cell, 1.5),),))


names = st.text(alphabet="abcdef", min_size=1, max_size=3)
amounts = st.integers(min_value=-(10**12), max_value=10**12)


@st.composite
def long_tables(draw: st.DrawFn) -> tuple[Grid, tuple[str, ...]]:
    periods = tuple(
        draw(st.lists(names, min_size=1, max_size=4, unique=True)),
    )
    accounts = draw(st.lists(names, min_size=0, max_size=5, unique=True))
    cells = {}
    for account in accounts:
        for period in periods:
            if draw(st.booleans()):
                cells[(account, period)] = draw(amounts)
    rows = tuple((a, p, v) for (a, p), v in cells.items())
    return Grid(("account", "period", "cents"), rows), periods


@given(long_tables())
def test_unpivot_of_pivot_returns_the_same_rows(
    case: tuple[Grid, tuple[str, ...]],
) -> None:
    table, periods = case
    event(f"rows {min(len(table.rows), 3)}")
    wide = pivot(table, periods, "period", "cents")
    back = unpivot_other(wide, ("account",), "period", "cents")
    assert sorted(back.rows, key=repr) == sorted(table.rows, key=repr)
    assert back.columns == table.columns


@given(long_tables())
def test_pivot_has_one_row_per_key_and_keeps_the_total(
    case: tuple[Grid, tuple[str, ...]],
) -> None:
    table, periods = case
    wide = pivot(table, periods, "period", "cents")
    assert len(wide.rows) == len({r[0] for r in table.rows})
    total = sum(c for r in wide.rows for c in r[1:] if isinstance(c, int))
    assert total == sum(int(str(r[2])) for r in table.rows)


tables = st.lists(st.tuples(names, amounts), max_size=6).map(
    lambda rows: Grid(("k", "v"), tuple(rows))
)


@given(st.lists(tables, min_size=1, max_size=4))
def test_append_adds_the_row_counts_and_keeps_the_order(parts: list[Grid]) -> None:
    result = append(parts)
    assert len(result.rows) == sum(len(p.rows) for p in parts)
    assert result.rows == tuple(r for p in parts for r in p.rows)
    assert result.columns == ("k", "v")


@given(
    st.lists(names, max_size=8),
    st.lists(names, max_size=5, unique=True),
)
def test_merge_left_keeps_the_left_rows_when_right_keys_are_unique(
    left_keys: list[str], right_keys: list[str]
) -> None:
    left = Grid(("k", "n"), tuple((k, i) for i, k in enumerate(left_keys)))
    right = Grid(("id", "name"), tuple((k, f"name {k}") for k in right_keys))
    result = merge_left(left, "k", right, "id", ("name",), ("name",))
    assert len(result.rows) == len(left.rows)
    assert [r[:2] for r in result.rows] == list(left.rows)
    for row in result.rows:
        want = f"name {row[0]}" if row[0] in right_keys else None
        assert row[2] == want
    event("hit" if any(r[2] is not None for r in result.rows) else "no hit")


@given(
    st.lists(names, max_size=6),
    st.lists(names, max_size=6),
)
def test_merge_left_row_count_with_repeated_keys(
    left_keys: list[str], right_keys: list[str]
) -> None:
    left = Grid(("k",), tuple((k,) for k in left_keys))
    right = Grid(("id", "x"), tuple((k, i) for i, k in enumerate(right_keys)))
    result = merge_left(left, "k", right, "id", ("x",), ("x",))
    want = sum(max(1, right_keys.count(k)) for k in left_keys)
    assert len(result.rows) == want


def test_unpivot_after_pivot_loses_a_null_cell() -> None:
    table = grid(("k", "p", "v"), ("x", "a", None), ("x", "b", 1))
    wide = pivot(table, ("a", "b"), "p", "v")
    back = unpivot_other(wide, ("k",), "p", "v")
    assert back.rows == (("x", "b", 1),)
    assert back.rows != table.rows
