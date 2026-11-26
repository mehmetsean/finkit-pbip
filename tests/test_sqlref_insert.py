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


def test_small_and_huge_amounts_in_one_column_are_kept() -> None:
    con = connect()
    amounts = [1, 2**63, 10**30 + 1, -1, -(10**30) - 1, 2**53 + 1]
    rows = [("JE-1", date(2025, 1, 1), "1000", a, 0) for a in amounts]
    _insert(con, "jl_raw", rows)
    assert con.execute("SELECT debit FROM jl_raw").fetchall() == [
        (1,),
        (9223372036854775808,),
        (1000000000000000000000000000001,),
        (-1,),
        (-1000000000000000000000000000001,),
        (9007199254740993,),
    ]
    kinds = con.execute("SELECT DISTINCT typeof(debit) FROM jl_raw").fetchall()
    assert kinds == [("HUGEINT",)]


def test_text_that_looks_like_a_number_or_a_date_stays_text() -> None:
    con = connect()
    rows = [("0100", "2025-01-01"), ("TRUE", "1e3")]
    _insert(con, "map_cf", rows)
    assert con.execute("SELECT * FROM map_cf").fetchall() == rows


def test_nulls_before_a_value_are_kept() -> None:
    con = connect()
    rows = [("1000", "ASSET", "DEBIT", None), ("1100", "ASSET", "DEBIT", "cash")]
    _insert(con, "accounts", rows)
    assert con.execute("SELECT * FROM accounts").fetchall() == rows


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
        ValueError,
        match="^" + re.escape("zip() argument 2 is shorter than argument 1") + "$",
    ):
        _insert(con, "cutoff", [(date(2025, 1, 1),), ()])
