"""Python reference."""

from dataclasses import dataclass
from datetime import date

from finkit.aging import Aging, age_invoices
from finkit.budget import BudgetRow, budget_vs_actual
from finkit.cashflow import CashFlowRow, cash_flow
from finkit.identities import Result, check_identities
from finkit.layout import Edge, Layout, LayoutLine, build_layout
from finkit.model import Inputs, MapRow
from finkit.statements import Amounts, check_map, statements


@dataclass(frozen=True)
class Reference:
    as_of: date
    layout: Layout
    periods: tuple[str, ...]
    amounts: Amounts
    cash_flow: tuple[CashFlowRow, ...]
    aging_ar: Aging
    aging_ap: Aging
    budget: tuple[BudgetRow, ...]
    identities: tuple[Result, ...]
    last_posting: str


def reference(
    inputs: Inputs,
    map_rows: tuple[MapRow, ...],
    lines: tuple[LayoutLine, ...],
    edges: tuple[Edge, ...],
    as_of: date | None = None,
) -> Reference:
    check_map(inputs, map_rows)
    if as_of is None:
        if not inputs.journal_lines:
            raise ValueError("no journal lines: give an as-of date")
        as_of = max(x.posting_date for x in inputs.journal_lines)
    layout = build_layout(lines, edges, map_rows)
    periods, amounts = statements(inputs, map_rows, layout)
    flow = cash_flow(inputs, map_rows)
    aging_ar = age_invoices(inputs.ar_invoices, inputs.ar_receipts, as_of)
    aging_ap = age_invoices(inputs.ap_invoices, inputs.ap_payments, as_of)
    budget = budget_vs_actual(inputs, map_rows, layout)
    found = check_identities(inputs, periods, amounts, flow, aging_ar, aging_ap, as_of)
    last = max((x.posting_date for x in inputs.journal_lines), default=None)
    return Reference(
        as_of,
        layout,
        periods,
        amounts,
        flow,
        aging_ar,
        aging_ap,
        budget,
        found,
        "" if last is None else last.isoformat(),
    )
