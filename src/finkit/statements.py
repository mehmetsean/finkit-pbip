"""Statement amounts."""

from finkit.layout import Edge, Layout
from finkit.model import Inputs, MapRow

Amounts = dict[str, dict[str, int]]


def check_map(inputs: Inputs, rows: tuple[MapRow, ...]) -> dict[str, MapRow]:
    by_account = {r.account_id: r for r in rows}
    chart = {a.account_id for a in inputs.accounts}
    for account_id in sorted(by_account):
        if account_id not in chart:
            raise ValueError(
                f"statement map: account {ascii(account_id)} "
                "is not in the chart of accounts"
            )
    for account_id in sorted(chart):
        if account_id not in by_account:
            raise ValueError(
                f"statement map: no row for chart account {ascii(account_id)}"
            )
    return by_account


def journal_periods(inputs: Inputs) -> tuple[str, ...]:
    return tuple(sorted({x.period for x in inputs.journal_lines}))


def natural_activity(inputs: Inputs, map_rows: tuple[MapRow, ...]) -> Amounts:
    by_account = check_map(inputs, map_rows)
    sign = {
        a.account_id: 1 if a.normal_balance == "DEBIT" else -1 for a in inputs.accounts
    }
    result: Amounts = {}
    for x in inputs.journal_lines:
        series = result.setdefault(by_account[x.account_id].line_id, {})
        series[x.period] = series.get(x.period, 0) + sign[x.account_id] * x.amount_cents
    return result


def running_total(series: dict[str, int], periods: tuple[str, ...]) -> dict[str, int]:
    total = 0
    result: dict[str, int] = {}
    for period in periods:
        total += series.get(period, 0)
        result[period] = total
    return result


def _add(
    total: dict[str, int], series: dict[str, int], sign: int, periods: tuple[str, ...]
) -> None:
    for period in periods:
        total[period] += sign * series[period]


def evaluate(layout: Layout, activity: Amounts, periods: tuple[str, ...]) -> Amounts:
    statement = {x.line_id: x.statement for x in layout.lines}
    children: dict[str, list[Edge]] = {}
    for edge in layout.edges:
        children.setdefault(edge.parent_id, []).append(edge)
    values: Amounts = {}
    for line_id in layout.order:
        if line_id not in children:
            series = {p: activity.get(line_id, {}).get(p, 0) for p in periods}
            if statement[line_id] == "BS":
                series = running_total(series, periods)
            values[line_id] = series
            continue
        total = dict.fromkeys(periods, 0)
        for edge in children[line_id]:
            child = values[edge.child_id]
            if statement[line_id] == "BS" and statement[edge.child_id] == "PL":
                child = running_total(child, periods)
            _add(total, child, edge.sign, periods)
        values[line_id] = total
    return values


def statements(
    inputs: Inputs, map_rows: tuple[MapRow, ...], layout: Layout
) -> tuple[tuple[str, ...], Amounts]:
    periods = journal_periods(inputs)
    activity = natural_activity(inputs, map_rows)
    return periods, evaluate(layout, activity, periods)
