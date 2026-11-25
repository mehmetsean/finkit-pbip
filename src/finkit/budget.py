"""Budget against actual."""

from dataclasses import dataclass

from finkit.layout import Layout
from finkit.model import Inputs, MapRow
from finkit.statements import (
    Amounts,
    check_map,
    evaluate,
    journal_periods,
    natural_activity,
)


@dataclass(frozen=True)
class BudgetRow:
    period: str
    line_id: str
    label: str
    actual_cents: int
    budget_cents: int
    variance_cents: int
    variance_bp: int | None


def variance_bp(variance: int, budget: int) -> int | None:
    if budget == 0:
        return None
    top = abs(variance) * 10000
    bottom = abs(budget)
    whole, rest = divmod(top, bottom)
    if 2 * rest >= bottom:
        whole += 1
    return -whole if variance < 0 else whole


def budget_activity(inputs: Inputs, map_rows: tuple[MapRow, ...]) -> Amounts:
    by_account = check_map(inputs, map_rows)
    result: Amounts = {}
    for b in inputs.budget_lines:
        row = by_account[b.account_id]
        if row.statement != "PL":
            continue
        series = result.setdefault(row.line_id, {})
        series[b.period] = series.get(b.period, 0) + b.amount_cents
    return result


def budget_vs_actual(
    inputs: Inputs, map_rows: tuple[MapRow, ...], layout: Layout
) -> tuple[BudgetRow, ...]:
    planned = budget_activity(inputs, map_rows)
    budget_periods = {p for series in planned.values() for p in series}
    periods = tuple(sorted(set(journal_periods(inputs)) | budget_periods))
    actual = evaluate(layout, natural_activity(inputs, map_rows), periods)
    budget = evaluate(layout, planned, periods)
    lines = sorted(
        (x for x in layout.lines if x.statement == "PL"),
        key=lambda x: (x.order, x.line_id),
    )
    rows = []
    for period in periods:
        for line in lines:
            a = actual[line.line_id][period]
            b = budget[line.line_id][period]
            rows.append(
                BudgetRow(
                    period, line.line_id, line.label, a, b, a - b, variance_bp(a - b, b)
                )
            )
    return tuple(rows)
