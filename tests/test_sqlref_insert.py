import re
from datetime import date

import duckdb
import pytest

from finkit.sqlref import TABLES, _insert


def connect() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute(TABLES)
    return con


def test_rows_arrive_in_order_with_types() -> None:
    con = connect()
    rows = [
        ("JE-1", date(2025, 1, 31), "1000", 5, 0),
        ("JE-2", date(2024, 2, 29), "2000", 0, 7),
    ]
    _insert(con, "jl_raw", rows)
    assert con.execute("SELECT * FROM jl_raw").fetchall() == rows


def test_amounts_beyond_sixty_four_bits_are_kept() -> None:
    con = connect()
    big = 10**30
    _insert(con, "jl_raw", [("JE-1", date(2025, 1, 1), "1000", big, 0)])
    assert con.execute("SELECT debit FROM jl_raw").fetchone() == (big,)


def test_a_column_of_nulls_is_kept() -> None:
    con = connect()
    _insert(con, "accounts", [("1000", "ASSET", "DEBIT", None)])
    assert con.execute("SELECT role FROM accounts").fetchall() == [(None,)]


def test_no_rows_adds_nothing() -> None:
    con = connect()
    _insert(con, "jl_raw", [])
    assert con.execute("SELECT count(*) FROM jl_raw").fetchone() == (0,)


def test_a_short_row_is_an_error() -> None:
    con = connect()
    with pytest.raises(
        ValueError, match=re.escape("zip() argument 2 is shorter than argument 1")
    ):
        _insert(con, "cutoff", [(date(2025, 1, 1),), ()])
