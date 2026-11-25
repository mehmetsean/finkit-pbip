"""Accounting identities."""

from dataclasses import dataclass
from datetime import date

from finkit.aging import Aging
from finkit.cashflow import CashFlowRow
from finkit.model import Inputs, Invoice, Settlement
from finkit.statements import Amounts

SHOW = 5
RESULT_TYPES = ("REVENUE", "EXPENSE")


@dataclass(frozen=True)
class Result:
    name: str
    ok: bool
    detail: str


def _shown(items: list[str]) -> str:
    text = "; ".join(items[:SHOW])
    if len(items) > SHOW:
        text += f"; and {len(items) - SHOW} more"
    return text


def entries_balance(inputs: Inputs) -> Result:
    totals: dict[str, int] = {}
    for x in inputs.journal_lines:
        totals[x.je_id] = totals.get(x.je_id, 0) + x.amount_cents
    bad = [f"{ascii(je)} off by {t}" for je, t in sorted(totals.items()) if t != 0]
    if bad:
        return Result("journal entries balance", False, _shown(bad))
    return Result("journal entries balance", True, f"{len(totals)} entries")


def raw_balances(inputs: Inputs, periods: tuple[str, ...]) -> dict[str, dict[str, int]]:
    kind = {a.account_id: a.account_type for a in inputs.accounts}
    activity = {
        p: dict.fromkeys(("assets", "liabilities", "equity", "earnings"), 0)
        for p in periods
    }
    for x in inputs.journal_lines:
        row = activity[x.period]
        account_type = kind[x.account_id]
        if account_type == "ASSET":
            row["assets"] += x.amount_cents
        elif account_type == "LIABILITY":
            row["liabilities"] -= x.amount_cents
        elif account_type == "EQUITY":
            row["equity"] -= x.amount_cents
        else:
            row["earnings"] -= x.amount_cents
    running = dict.fromkeys(("assets", "liabilities", "equity", "earnings"), 0)
    result: dict[str, dict[str, int]] = {}
    for p in periods:
        for key in running:
            running[key] += activity[p][key]
        result[p] = dict(running)
    return result


def balance_sheet_equation(raw: dict[str, dict[str, int]]) -> Result:
    name = "assets equal liabilities plus equity plus current earnings"
    bad = []
    for period, b in raw.items():
        right = b["liabilities"] + b["equity"] + b["earnings"]
        if b["assets"] != right:
            bad.append(f"{period}: assets {b['assets']}, other side {right}")
    if bad:
        return Result(name, False, _shown(bad))
    return Result(name, True, f"{len(raw)} periods")


def layout_totals(raw: dict[str, dict[str, int]], amounts: Amounts) -> Result | None:
    name = "layout totals equal the account type totals"
    expected = {
        "TOTAL_ASSETS": lambda b: b["assets"],
        "TOTAL_LIABILITIES": lambda b: b["liabilities"],
        "TOTAL_EQUITY": lambda b: b["equity"] + b["earnings"],
        "TOTAL_LIABILITIES_AND_EQUITY": lambda b: (
            b["liabilities"] + b["equity"] + b["earnings"]
        ),
    }
    present = [line_id for line_id in expected if line_id in amounts]
    if not present:
        return None
    bad = []
    for line_id in present:
        for period, b in raw.items():
            if amounts[line_id][period] != expected[line_id](b):
                bad.append(f"{line_id} {period}")
    if bad:
        return Result(name, False, _shown(bad))
    return Result(name, True, f"lines checked: {len(present)}")


def cash_change(inputs: Inputs, flow: tuple[CashFlowRow, ...]) -> Result:
    name = "cash flow equals the change in cash"
    cash = {a.account_id for a in inputs.accounts if a.role == "CASH"}
    change = {row.period: 0 for row in flow}
    for x in inputs.journal_lines:
        if x.account_id in cash:
            change[x.period] += x.amount_cents
    bad = [
        f"{row.period}: cash flow {row.net_change}, cash {change[row.period]}"
        for row in flow
        if row.net_change != change[row.period]
    ]
    if bad:
        return Result(name, False, _shown(bad))
    return Result(name, True, f"{len(flow)} periods")


def subledger_open(
    invoices: tuple[Invoice, ...], settlements: tuple[Settlement, ...], as_of: date
) -> int:
    amounts = {
        i.invoice_id: i.amount_cents for i in invoices if i.invoice_date <= as_of
    }
    total = sum(amounts.values())
    for s in settlements:
        if s.settle_date <= as_of and s.invoice_id in amounts:
            total -= s.amount_cents
    return total


def control_balance(inputs: Inputs, role: str, as_of: date) -> int:
    accounts = {a.account_id for a in inputs.accounts if a.role == role}
    total = 0
    for x in inputs.journal_lines:
        if x.account_id in accounts and x.posting_date <= as_of:
            total += x.amount_cents
    return total


def _compare(name: str, left: tuple[str, int], right: tuple[str, int]) -> Result:
    if left[1] == right[1]:
        return Result(name, True, f"{left[0]} and {right[0]} are {left[1]}")
    return Result(name, False, f"{left[0]} {left[1]}, {right[0]} {right[1]}")


def check_identities(
    inputs: Inputs,
    periods: tuple[str, ...],
    amounts: Amounts,
    flow: tuple[CashFlowRow, ...],
    aging_ar: Aging,
    aging_ap: Aging,
    as_of: date,
) -> tuple[Result, ...]:
    raw = raw_balances(inputs, periods)
    totals = layout_totals(raw, amounts)
    ar_open = subledger_open(inputs.ar_invoices, inputs.ar_receipts, as_of)
    ap_open = subledger_open(inputs.ap_invoices, inputs.ap_payments, as_of)
    ar_control = control_balance(inputs, "AR_CONTROL", as_of)
    ap_control = -control_balance(inputs, "AP_CONTROL", as_of)
    results = [
        entries_balance(inputs),
        balance_sheet_equation(raw),
        *([totals] if totals else []),
        cash_change(inputs, flow),
        _compare(
            "aging buckets equal open receivables",
            ("aging buckets", sum(aging_ar.total.values())),
            ("subledger", ar_open),
        ),
        _compare(
            "aging buckets equal open payables",
            ("aging buckets", sum(aging_ap.total.values())),
            ("subledger", ap_open),
        ),
        _compare(
            "open receivables equal the control account",
            ("subledger", ar_open),
            ("control account", ar_control),
        ),
        _compare(
            "open payables equal the control account",
            ("subledger", ap_open),
            ("control account", ap_control),
        ),
    ]
    return tuple(results)
