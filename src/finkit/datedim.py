"""Date table rows."""

from collections.abc import Iterable
from datetime import date, timedelta

HEADER = ("date", "year", "quarter", "month", "month_name", "period")

MAX_YEARS = 100

MONTH_NAMES = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


def date_range(dates: Iterable[date]) -> tuple[date, date]:
    days = list(dates)
    if not days:
        raise ValueError("date table: no dates to cover")
    first, last = min(days).year, max(days).year
    if last - first + 1 > MAX_YEARS:
        raise ValueError(f"date table: dates span more than {MAX_YEARS} years")
    return date(first, 1, 1), date(last, 12, 31)


def date_rows(first: date, last: date) -> list[tuple[str, ...]]:
    if first > last:
        raise ValueError("date table: first date is after last date")
    rows: list[tuple[str, ...]] = []
    day = first
    while True:
        rows.append(
            (
                day.isoformat(),
                str(day.year),
                str((day.month - 1) // 3 + 1),
                str(day.month),
                MONTH_NAMES[day.month - 1],
                f"{day.year:04d}-{day.month:02d}",
            )
        )
        if day == last:
            return rows
        day += timedelta(days=1)
