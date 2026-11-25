"""Invoice aging."""

from dataclasses import dataclass
from datetime import date

from finkit.model import Invoice, Settlement

BUCKETS = ("CURRENT", "D1_30", "D31_60", "D61_90", "OVER_90")


@dataclass(frozen=True)
class Aging:
    by_party: dict[str, dict[str, int]]
    total: dict[str, int]


def bucket_of(days_past_due: int) -> str:
    if days_past_due <= 0:
        return "CURRENT"
    if days_past_due <= 30:
        return "D1_30"
    if days_past_due <= 60:
        return "D31_60"
    if days_past_due <= 90:
        return "D61_90"
    return "OVER_90"


def age_invoices(
    invoices: tuple[Invoice, ...], settlements: tuple[Settlement, ...], as_of: date
) -> Aging:
    settled: dict[str, int] = {}
    for s in settlements:
        if s.settle_date <= as_of:
            settled[s.invoice_id] = settled.get(s.invoice_id, 0) + s.amount_cents
    by_party: dict[str, dict[str, int]] = {}
    total = dict.fromkeys(BUCKETS, 0)
    for inv in invoices:
        if inv.invoice_date > as_of:
            continue
        open_cents = inv.amount_cents - settled.get(inv.invoice_id, 0)
        if open_cents == 0:
            continue
        bucket = bucket_of((as_of - inv.due_date).days)
        party = by_party.setdefault(inv.party_id, dict.fromkeys(BUCKETS, 0))
        party[bucket] += open_cents
        total[bucket] += open_cents
    return Aging(by_party, total)
