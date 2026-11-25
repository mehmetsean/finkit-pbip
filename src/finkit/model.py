"""Typed rows."""

from dataclasses import dataclass
from datetime import date

RESULT_TYPES = ("REVENUE", "EXPENSE")


@dataclass(frozen=True)
class Account:
    account_id: str
    account_name: str
    account_type: str
    normal_balance: str
    role: str


@dataclass(frozen=True)
class JournalLine:
    line_id: str
    je_id: str
    posting_date: date
    account_id: str
    debit_cents: int
    credit_cents: int

    @property
    def period(self) -> str:
        return f"{self.posting_date.year:04d}-{self.posting_date.month:02d}"

    @property
    def amount_cents(self) -> int:
        return self.debit_cents - self.credit_cents


@dataclass(frozen=True)
class Customer:
    customer_id: str
    customer_name: str


@dataclass(frozen=True)
class Vendor:
    vendor_id: str
    vendor_name: str


@dataclass(frozen=True)
class Invoice:
    invoice_id: str
    party_id: str
    invoice_date: date
    due_date: date
    amount_cents: int


@dataclass(frozen=True)
class Settlement:
    settlement_id: str
    invoice_id: str
    settle_date: date
    amount_cents: int


@dataclass(frozen=True)
class BudgetLine:
    budget_id: str
    period: str
    account_id: str
    amount_cents: int


@dataclass(frozen=True)
class MapRow:
    account_id: str
    statement: str
    line_id: str
    cf_class: str


@dataclass(frozen=True)
class Inputs:
    accounts: tuple[Account, ...] = ()
    journal_lines: tuple[JournalLine, ...] = ()
    customers: tuple[Customer, ...] = ()
    vendors: tuple[Vendor, ...] = ()
    ar_invoices: tuple[Invoice, ...] = ()
    ar_receipts: tuple[Settlement, ...] = ()
    ap_invoices: tuple[Invoice, ...] = ()
    ap_payments: tuple[Settlement, ...] = ()
    budget_lines: tuple[BudgetLine, ...] = ()
