"""Item values."""

import re
from collections.abc import Mapping
from fractions import Fraction

from finkit.calcgroup import CURRENT, YTD, Calc, Term, columns_of, parse_calculation
from finkit.readfile import cut
from finkit.tmdlread import Model, check_calc_groups, check_unique

Value = int | Fraction | None

DATE_COLUMN = ("DimDate", "date")
PERIOD_RE = re.compile(r"([0-9]{4})-(0[1-9]|1[0-2])")


def _cut(text: str) -> str:
    return ascii(cut(text))


def _index(period: str) -> int:
    found = PERIOD_RE.fullmatch(period)
    if found is None:
        raise ValueError(f"period {_cut(period)} is not YYYY-MM")
    return int(found.group(1)) * 12 + int(found.group(2)) - 1


def _term(term: Term, months: dict[int, int], at: int) -> int | None:
    if term.window == CURRENT:
        return months.get(at)
    if term.window == YTD:
        found = [months[i] for i in range(at - at % 12, at + 1) if i in months]
        return sum(found) if found else None
    return months.get(at + term.months)


def _value(calc: Calc, months: dict[int, int], at: int) -> Value:
    top = _term(calc.first, months, at)
    if calc.over is None:
        return top
    if calc.minus is not None:
        other = _term(calc.minus, months, at)
        if top is not None or other is not None:
            top = (top or 0) - (other or 0)
    bottom = _term(calc.over, months, at)
    if top is None or bottom is None or bottom == 0:
        return None
    return Fraction(top, bottom)


def apply_calc(
    calc: Calc, series: Mapping[str, int], periods: tuple[str, ...]
) -> dict[str, Value]:
    months = {_index(period): value for period, value in series.items()}
    return {period: _value(calc, months, _index(period)) for period in periods}


def apply_item(
    model: Model,
    group: str,
    item: str,
    series: Mapping[str, int],
    periods: tuple[str, ...],
) -> dict[str, Value]:
    check_unique(model)
    check_calc_groups(model)
    items = [t.group.items for t in model.tables if t.name == group and t.group]
    if not items:
        raise ValueError(f"table {_cut(group)} is not a calculation group in the model")
    found = [x for x in items[0] if x.name == item]
    if not found:
        raise ValueError(f"calculation item {_cut(item)} is not in {_cut(group)}")
    calc = parse_calculation(found[0].expression)
    if any(column != DATE_COLUMN for column in columns_of(calc)):
        raise ValueError(
            f"calculation item {_cut(item)}: the reference reads DimDate[date] only"
        )
    return apply_calc(calc, series, periods)
