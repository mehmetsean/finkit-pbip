import re
from datetime import date, timedelta

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from finkit.datedim import HEADER, date_range, date_rows

NAMES = "January February March April May June July August September October November December".split()
DATES = st.dates(min_value=date(1990, 1, 1), max_value=date(2060, 12, 31))


def test_header() -> None:
    assert HEADER == ("date", "year", "quarter", "month", "month_name", "period")


def test_one_leap_year_has_366_rows() -> None:
    rows = date_rows(*date_range([date(2024, 3, 3)]))
    assert len(rows) == 366
    assert rows[0] == ("2024-01-01", "2024", "1", "1", "January", "2024-01")
    assert ("2024-02-29", "2024", "1", "2", "February", "2024-02") in rows
    assert rows[-1] == ("2024-12-31", "2024", "4", "12", "December", "2024-12")


def test_plain_year_has_no_february_29() -> None:
    rows = date_rows(*date_range([date(2025, 6, 1)]))
    assert len(rows) == 365
    assert "2025-02-29" not in [r[0] for r in rows]
    assert "2025-03-01" in [r[0] for r in rows]


def test_century_rules() -> None:
    assert len(date_rows(*date_range([date(1900, 5, 5)]))) == 365
    assert len(date_rows(*date_range([date(2000, 5, 5)]))) == 366


def test_quarter_edges() -> None:
    by_date = {r[0]: r for r in date_rows(*date_range([date(2025, 1, 1)]))}
    assert by_date["2025-03-31"][2] == "1"
    assert by_date["2025-04-01"][2] == "2"
    assert by_date["2025-09-30"][2] == "3"
    assert by_date["2025-10-01"][2] == "4"


def test_range_covers_whole_calendar_years() -> None:
    first, last = date_range([date(2024, 11, 15), date(2026, 2, 3)])
    assert (first, last) == (date(2024, 1, 1), date(2026, 12, 31))


def test_range_of_one_date_in_december() -> None:
    assert date_range([date(2025, 12, 31)]) == (date(2025, 1, 1), date(2025, 12, 31))


def test_range_rejects_no_dates() -> None:
    with pytest.raises(
        ValueError, match="^" + re.escape("date table: no dates to cover") + "$"
    ):
        date_range([])


def test_range_at_the_calendar_limits() -> None:
    assert date_range([date.min]) == (date(1, 1, 1), date(1, 12, 31))
    assert date_range([date.max]) == (date(9999, 1, 1), date(9999, 12, 31))
    assert len(date_rows(*date_range([date(9999, 6, 1)]))) == 365


def test_span_of_100_years_is_allowed_and_101_is_refused() -> None:
    assert date_range([date(2000, 5, 1), date(2099, 5, 1)]) == (
        date(2000, 1, 1),
        date(2099, 12, 31),
    )
    with pytest.raises(
        ValueError,
        match="^" + re.escape("date table: dates span more than 100 years") + "$",
    ):
        date_range([date(2000, 5, 1), date(2100, 5, 1)])
    with pytest.raises(
        ValueError,
        match="^" + re.escape("date table: dates span more than 100 years") + "$",
    ):
        date_range([date.min, date.max])


def test_reversed_range_is_refused() -> None:
    with pytest.raises(
        ValueError,
        match="^" + re.escape("date table: first date is after last date") + "$",
    ):
        date_rows(date(2025, 1, 2), date(2025, 1, 1))


@settings(deadline=None)
@given(DATES, DATES)
def test_rows_are_unique_and_one_day_apart(a: date, b: date) -> None:
    first, last = date_range([a, b])
    rows = date_rows(first, last)
    days = [date.fromisoformat(r[0]) for r in rows]
    assert len(set(days)) == len(days) > 0
    assert all(
        y - x == timedelta(days=1) for x, y in zip(days[:-1], days[1:], strict=True)
    )
    assert days[0] == first and days[-1] == last
    assert days[0].month == 1 and days[0].day == 1
    assert days[-1].month == 12 and days[-1].day == 31


@settings(deadline=None)
@given(DATES)
def test_columns_agree_with_the_date(d: date) -> None:
    rows = date_rows(*date_range([d]))
    row = next(r for r in rows if r[0] == d.isoformat())
    assert int(row[1]) == d.year
    assert int(row[3]) == d.month
    assert int(row[2]) == (d.month - 1) // 3 + 1
    assert row[5] == f"{d.year:04d}-{d.month:02d}"
    assert row[4] == NAMES[d.month - 1]
