"""Table columns."""

ID = "id"
TEXT = "text"
DATE = "date"
CENTS = "cents"
CENTS_NONNEG = "cents_nonneg"
INT = "int"
PERIOD = "period"
ENUM = "enum"

ACCOUNT_TYPES = frozenset({"ASSET", "LIABILITY", "EQUITY", "REVENUE", "EXPENSE"})
RESULT_TYPES = ("REVENUE", "EXPENSE")
NORMAL_BALANCES = frozenset({"DEBIT", "CREDIT"})
ROLES = frozenset(
    {
        "",
        "CASH",
        "AP_CONTROL",
        "AR_CONTROL",
        "FIXED_ASSET",
        "ACCUM_DEPRECIATION",
        "LOAN",
        "EQUITY_CONTRIBUTION",
        "DEPRECIATION",
    }
)
STATEMENTS = frozenset({"PL", "BS"})
CF_CLASSES = frozenset({"OPERATING_WC", "NON_CASH", "INVESTING", "FINANCING", "CASH"})

ENUMS: dict[str, frozenset[str]] = {
    "account_type": ACCOUNT_TYPES,
    "normal_balance": NORMAL_BALANCES,
    "role": ROLES,
    "statement": STATEMENTS,
    "cf_class": CF_CLASSES | {""},
}

Spec = tuple[tuple[str, str], ...]

TABLES: dict[str, Spec] = {
    "chart_of_accounts": (
        ("account_id", ID),
        ("account_name", TEXT),
        ("account_type", ENUM),
        ("normal_balance", ENUM),
        ("role", ENUM),
    ),
    "journal_lines": (
        ("line_id", ID),
        ("je_id", ID),
        ("posting_date", DATE),
        ("account_id", ID),
        ("debit_cents", CENTS_NONNEG),
        ("credit_cents", CENTS_NONNEG),
    ),
    "customers": (("customer_id", ID), ("customer_name", TEXT)),
    "vendors": (("vendor_id", ID), ("vendor_name", TEXT)),
    "ar_invoices": (
        ("invoice_id", ID),
        ("customer_id", ID),
        ("invoice_date", DATE),
        ("due_date", DATE),
        ("amount_cents", CENTS),
    ),
    "ar_receipts": (
        ("receipt_id", ID),
        ("invoice_id", ID),
        ("receipt_date", DATE),
        ("amount_cents", CENTS),
    ),
    "ap_invoices": (
        ("invoice_id", ID),
        ("vendor_id", ID),
        ("invoice_date", DATE),
        ("due_date", DATE),
        ("amount_cents", CENTS),
    ),
    "ap_payments": (
        ("payment_id", ID),
        ("invoice_id", ID),
        ("payment_date", DATE),
        ("amount_cents", CENTS),
    ),
    "budget_lines": (
        ("budget_id", ID),
        ("period", PERIOD),
        ("account_id", ID),
        ("amount_cents", CENTS),
    ),
}

REQUIRED = ("chart_of_accounts", "journal_lines")

MAP_SPEC: Spec = (
    ("account_id", ID),
    ("statement", ENUM),
    ("line_id", ID),
    ("cf_class", ENUM),
)

LAYOUT_SPEC: Spec = (
    ("line_id", ID),
    ("statement", ENUM),
    ("label", TEXT),
    ("order", INT),
)

BRIDGE_SPEC: Spec = (
    ("parent_id", ID),
    ("child_id", ID),
    ("sign", INT),
)
