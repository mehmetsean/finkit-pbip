"""Accounting identities."""

from dataclasses import dataclass
from datetime import date

from finkit.aging import Aging
from finkit.cashflow import CashFlowRow
from finkit.model import Inputs, Invoice, Settlement
from finkit.statements import Amounts
from finkit.tables import RESULT_TYPES

SHOW = 5


@dataclass(frozen=True)
class Result:
    name: str
    ok: bool
    detail: str
    skipped: bool = False

    @property
    def status(self) -> str:
        if self.skipped:
            return "SKIP"
        return "PASS" if self.ok else "FAIL"


def _skip(name: str, reason: str) -> Result:
    return Result(name, True, reason, True)


def _shown(items: list[str]) -> str:
    text = "; ".join(items[:SHOW])
    if len(items) > SHOW:
        text += f"; and {len(items) - SHOW} more"
    return text


def entries_balance(inputs: Inputs) -> Result:
    if not inputs.journal_lines:
        return _skip("journal entries balance", "no journal lines")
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
        elif account_type in RESULT_TYPES:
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
    if not raw:
        return _skip(name, "no periods")
    bad = []
    for period, b in raw.items():
        right = b["liabilities"] + b["equity"] + b["earnings"]
        if b["assets"] != right:
            bad.append(f"{period}: assets {b['assets']}, other side {right}")
    if bad:
        return Result(name, False, _shown(bad))
    return Result(name, True, f"{len(raw)} periods")


def layout_totals(raw: dict[str, dict[str, int]], amounts: Amounts) -> Result:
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
        return _skip(name, "none of the four total lines is in the layout")
    if not raw:
        return _skip(name, "no periods")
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
    if not cash:
        return _skip(name, "no account with role CASH")
    if not flow:
        return _skip(name, "no periods")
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
    dated = {i.invoice_id for i in invoices if i.invoice_date <= as_of}
    billed = sum(i.amount_cents for i in invoices if i.invoice_id in dated)
    paid = sum(
        s.amount_cents
        for s in settlements
        if s.invoice_id in dated and s.settle_date <= as_of
    )
    return billed - paid


def control_balance(inputs: Inputs, role: str, as_of: date) -> int:
    accounts = {a.account_id for a in inputs.accounts if a.role == role}
    total = 0
    for x in inputs.journal_lines:
        if x.account_id in accounts and x.posting_date <= as_of:
            total += x.amount_cents
    return total


def _compare(
    name: str,
    left: tuple[str, int],
    right: tuple[str, int],
    nothing: str | None = None,
) -> Result:
    if nothing is not None:
        return _skip(name, nothing)
    if left[1] == right[1]:
        return Result(name, True, f"{left[0]} and {right[0]} are {left[1]}")
    return Result(name, False, f"{left[0]} {left[1]}, {right[0]} {right[1]}")


def _no_invoices(invoices: tuple[Invoice, ...], as_of: date) -> str | None:
    if any(i.invoice_date <= as_of for i in invoices):
        return None
    return "no invoices up to the as-of date"


def _no_control(
    inputs: Inputs, role: str, invoices: tuple[Invoice, ...], as_of: date
) -> str | None:
    accounts = {a.account_id for a in inputs.accounts if a.role == role}
    posted = any(
        x.account_id in accounts and x.posting_date <= as_of
        for x in inputs.journal_lines
    )
    if posted or _no_invoices(invoices, as_of) is None:
        return None
    return "no invoices and no postings to the control account"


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
    ar_open = subledger_open(inputs.ar_invoices, inputs.ar_receipts, as_of)
    ap_open = subledger_open(inputs.ap_invoices, inputs.ap_payments, as_of)
    ar_control = control_balance(inputs, "AR_CONTROL", as_of)
    ap_control = -control_balance(inputs, "AP_CONTROL", as_of)
    results = [
        entries_balance(inputs),
        balance_sheet_equation(raw),
        layout_totals(raw, amounts),
        cash_change(inputs, flow),
        _compare(
            "aging buckets equal open receivables",
            ("aging buckets", sum(aging_ar.total.values())),
            ("subledger", ar_open),
            _no_invoices(inputs.ar_invoices, as_of),
        ),
        _compare(
            "aging buckets equal open payables",
            ("aging buckets", sum(aging_ap.total.values())),
            ("subledger", ap_open),
            _no_invoices(inputs.ap_invoices, as_of),
        ),
        _compare(
            "open receivables equal the control account",
            ("subledger", ar_open),
            ("control account", ar_control),
            _no_control(inputs, "AR_CONTROL", inputs.ar_invoices, as_of),
        ),
        _compare(
            "open payables equal the control account",
            ("subledger", ap_open),
            ("control account", ap_control),
            _no_control(inputs, "AP_CONTROL", inputs.ap_invoices, as_of),
        ),
    ]
    return tuple(results)
