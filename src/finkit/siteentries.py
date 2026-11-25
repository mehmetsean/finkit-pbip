"""Which measure, Python function and checks stand behind each number."""

import importlib
import inspect
from dataclasses import dataclass

JOURNAL = "journal entries balance"
BALANCE = "assets equal liabilities plus equity plus current earnings"
LAYOUT = "layout totals equal the account type totals"
CASH = "cash flow equals the change in cash"
AR_BUCKETS = "aging buckets equal open receivables"
AP_BUCKETS = "aging buckets equal open payables"
AR_CONTROL = "open receivables equal the control account"
AP_CONTROL = "open payables equal the control account"

PYTHON = {
    "statements": ("finkit.statements", "statements"),
    "cash_flow": ("finkit.cashflow", "cash_flow"),
    "aging": ("finkit.aging", "age_invoices"),
    "budget": ("finkit.budget", "budget_vs_actual"),
}

BUCKET_LABELS = ("Current", "1 to 30", "31 to 60", "61 to 90", "Over 90")


@dataclass(frozen=True)
class Entry:
    key: str
    title: str
    measure: str | None
    python: str
    identities: tuple[str, ...]


def _aging(scope: str, buckets: str, control: str) -> list[Entry]:
    rows = [
        Entry(
            f"{scope.lower()}-{i}",
            f"{scope} {label}",
            f"{scope} {label}",
            "aging",
            (buckets, control),
        )
        for i, label in enumerate(BUCKET_LABELS)
    ]
    rows.append(
        Entry(
            f"{scope.lower()}-total",
            f"{scope} total",
            None,
            "aging",
            (buckets, control),
        )
    )
    return rows


ENTRIES = (
    Entry(
        "pl",
        "Profit and loss line",
        "Statement Amount",
        "statements",
        (JOURNAL, LAYOUT),
    ),
    Entry(
        "bs",
        "Balance sheet line",
        "Statement Amount",
        "statements",
        (JOURNAL, BALANCE, LAYOUT),
    ),
    Entry(
        "cash-net", "Net change in cash", "Cash Flow Net Change", "cash_flow", (CASH,)
    ),
    Entry("cash-part", "Cash flow component", None, "cash_flow", (CASH,)),
    *_aging("AR", AR_BUCKETS, AR_CONTROL),
    *_aging("AP", AP_BUCKETS, AP_CONTROL),
    Entry("budget-actual", "Actual", "Actual", "budget", (JOURNAL, LAYOUT)),
    Entry("budget-budget", "Budget", "Budget", "budget", (LAYOUT,)),
    Entry("budget-variance", "Variance", "Variance", "budget", (LAYOUT,)),
    Entry(
        "budget-bp", "Variance in basis points", "Variance Percent", "budget", (LAYOUT,)
    ),
)

BY_KEY = {e.key: e for e in ENTRIES}


def python_source(key: str) -> tuple[str, str]:
    module_name, function = PYTHON[key]
    module = importlib.import_module(module_name)
    return f"{module_name}.{function}", inspect.getsource(getattr(module, function))
