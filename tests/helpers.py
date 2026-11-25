"""Test fixtures."""

from bisect import bisect_left
from datetime import date
from pathlib import Path

from finkit.aging import Aging
from finkit.layout import Edge, Layout, LayoutLine, build_layout
from finkit.model import Invoice, MapRow, Settlement

CHART = """account_id,account_name,account_type,normal_balance,role
1000,Cash,ASSET,DEBIT,CASH
1100,Receivables,ASSET,DEBIT,AR_CONTROL
2000,Payables,LIABILITY,CREDIT,AP_CONTROL
4000,Sales,REVENUE,CREDIT,
5000,Rent,EXPENSE,DEBIT,
"""

JOURNAL = """line_id,je_id,posting_date,period,account_id,debit_cents,credit_cents
JL-1,JE-1,2025-01-05,2025-01,1100,10000,0
JL-2,JE-1,2025-01-05,2025-01,4000,0,10000
JL-3,JE-2,2025-01-20,2025-01,1000,4000,0
JL-4,JE-2,2025-01-20,2025-01,1100,0,4000
JL-5,JE-3,2025-02-10,2025-02,1000,3000,0
JL-6,JE-3,2025-02-10,2025-02,1100,0,3000
JL-7,JE-4,2025-01-08,2025-01,1100,2500,0
JL-8,JE-4,2025-01-08,2025-01,4000,0,2500
JL-9,JE-5,2025-01-10,2025-01,5000,8000,0
JL-10,JE-5,2025-01-10,2025-01,2000,0,8000
JL-11,JE-6,2025-02-01,2025-02,2000,8000,0
JL-12,JE-6,2025-02-01,2025-02,1000,0,8000
"""

CUSTOMERS = """customer_id,customer_name,terms_days
C-1,Atlas LLC,30
C-2,Birch LLC,45
"""

VENDORS = """vendor_id,vendor_name
V-1,Cedar Co
"""

AR_INVOICES = """invoice_id,customer_id,invoice_date,due_date,amount_cents
INV-1,C-1,2025-01-05,2025-02-04,10000
INV-2,C-2,2025-01-08,2025-02-22,2500
"""

AR_RECEIPTS = """receipt_id,customer_id,invoice_id,receipt_date,amount_cents
R-1,C-1,INV-1,2025-01-20,4000
R-2,C-1,INV-1,2025-02-10,3000
"""

AP_INVOICES = """invoice_id,vendor_id,invoice_date,due_date,amount_cents
BILL-1,V-1,2025-01-10,2025-02-09,8000
"""

AP_PAYMENTS = """payment_id,vendor_id,invoice_id,payment_date,amount_cents
PAY-1,V-1,BILL-1,2025-02-01,8000
"""

BUDGET = """budget_id,period,account_id,amount_cents
B-1,2025-01,4000,12000
B-2,2025-01,5000,8000
"""

MAP = """account_id,statement,line_id,cf_class
1000,BS,CASH,CASH
1100,BS,AR,OPERATING_WC
2000,BS,AP,OPERATING_WC
4000,PL,REVENUE,
5000,PL,RENT,
"""

FILES = {
    "chart_of_accounts.csv": CHART,
    "journal_lines.csv": JOURNAL,
    "customers.csv": CUSTOMERS,
    "vendors.csv": VENDORS,
    "ar_invoices.csv": AR_INVOICES,
    "ar_receipts.csv": AR_RECEIPTS,
    "ap_invoices.csv": AP_INVOICES,
    "ap_payments.csv": AP_PAYMENTS,
    "budget_lines.csv": BUDGET,
}


def write_source(folder: Path, **replace: str | None) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in FILES.items():
        key = name.removesuffix(".csv")
        value = replace.get(key, text)
        if value is not None:
            (folder / name).write_text(value, encoding="utf-8", newline="")
    return folder


LAYOUT_LINES = (
    LayoutLine("REVENUE", "PL", "Revenue", 10),
    LayoutLine("RENT", "PL", "Rent", 20),
    LayoutLine("NET_INCOME", "PL", "Net income", 30),
    LayoutLine("CASH", "BS", "Cash", 10),
    LayoutLine("AR", "BS", "Receivables", 20),
    LayoutLine("TOTAL_ASSETS", "BS", "Total assets", 30),
    LayoutLine("AP", "BS", "Payables", 40),
    LayoutLine("CURRENT_EARNINGS", "BS", "Current earnings", 50),
    LayoutLine("TOTAL_LE", "BS", "Total liabilities and equity", 60),
)

LAYOUT_EDGES = (
    Edge("NET_INCOME", "REVENUE", 1),
    Edge("NET_INCOME", "RENT", -1),
    Edge("TOTAL_ASSETS", "CASH", 1),
    Edge("TOTAL_ASSETS", "AR", 1),
    Edge("CURRENT_EARNINGS", "NET_INCOME", 1),
    Edge("TOTAL_LE", "AP", 1),
    Edge("TOTAL_LE", "CURRENT_EARNINGS", 1),
)


def small_layout(map_rows: tuple[MapRow, ...]) -> Layout:
    return build_layout(LAYOUT_LINES, LAYOUT_EDGES, map_rows)


BUCKET_NAMES = ("CURRENT", "D1_30", "D31_60", "D61_90", "OVER_90")


def bucket_name(days_past_due: int) -> str:
    return BUCKET_NAMES[bisect_left([0, 30, 60, 90], days_past_due)]


def expected_aging(
    invoices: tuple[Invoice, ...], settlements: tuple[Settlement, ...], as_of: date
) -> dict[tuple[str, str], int]:
    result: dict[tuple[str, str], int] = {}
    for inv in invoices:
        if inv.invoice_date > as_of:
            continue
        paid = 0
        for s in settlements:
            if s.invoice_id == inv.invoice_id and s.settle_date <= as_of:
                paid += s.amount_cents
        left = inv.amount_cents - paid
        if left != 0:
            key = (inv.party_id, bucket_name((as_of - inv.due_date).days))
            result[key] = result.get(key, 0) + left
    return {k: v for k, v in result.items() if v != 0}


def actual_aging(aging: Aging) -> dict[tuple[str, str], int]:
    return {
        (party, bucket): cents
        for party, buckets in aging.by_party.items()
        for bucket, cents in buckets.items()
        if cents != 0
    }
