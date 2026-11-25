"""Model CSV files."""

import csv
import os
import secrets
from datetime import date
from pathlib import Path

from finkit.colmap import load_column_map
from finkit.io import load_inputs, load_statement_map
from finkit.model import Inputs, Invoice, MapRow, Settlement
from finkit.readfile import kind_of, plain

FILE_NAMES = (
    "DimAccount.csv",
    "FactGL.csv",
    "FactBudget.csv",
    "DimCustomer.csv",
    "DimVendor.csv",
    "FactAROpen.csv",
    "FactAPOpen.csv",
)

Table = tuple[tuple[str, ...], list[tuple[str, ...]]]

OPEN_HEADER = (
    "invoice_id",
    "party_id",
    "invoice_date",
    "due_date",
    "amount_cents",
    "settled_cents",
    "open_cents",
)


def _check_map(inputs: Inputs, rows: tuple[MapRow, ...]) -> dict[str, MapRow]:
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


def _open_rows(
    invoices: tuple[Invoice, ...],
    settlements: tuple[Settlement, ...],
    as_of: date,
) -> list[tuple[str, ...]]:
    settled: dict[str, int] = {}
    for s in settlements:
        if s.settle_date <= as_of:
            settled[s.invoice_id] = settled.get(s.invoice_id, 0) + s.amount_cents
    rows: list[tuple[str, ...]] = []
    for inv in sorted(invoices, key=lambda i: i.invoice_id):
        if inv.invoice_date > as_of:
            continue
        paid = settled.get(inv.invoice_id, 0)
        rows.append(
            (
                inv.invoice_id,
                inv.party_id,
                inv.invoice_date.isoformat(),
                inv.due_date.isoformat(),
                str(inv.amount_cents),
                str(paid),
                str(inv.amount_cents - paid),
            )
        )
    return rows


def build_tables(
    inputs: Inputs, map_rows: tuple[MapRow, ...], as_of: date | None = None
) -> dict[str, Table]:
    by_account = _check_map(inputs, map_rows)
    if as_of is None:
        if not inputs.journal_lines:
            raise ValueError("no journal lines: give an as-of date")
        as_of = max(line.posting_date for line in inputs.journal_lines)
    accounts = sorted(inputs.accounts, key=lambda a: a.account_id)
    lines = sorted(inputs.journal_lines, key=lambda x: x.line_id)
    budget = sorted(inputs.budget_lines, key=lambda b: b.budget_id)
    customers = sorted(inputs.customers, key=lambda c: c.customer_id)
    vendors = sorted(inputs.vendors, key=lambda v: v.vendor_id)
    return {
        "DimAccount.csv": (
            (
                "account_id",
                "account_name",
                "account_type",
                "normal_balance",
                "role",
                "statement",
                "line_id",
                "cf_class",
            ),
            [
                (
                    a.account_id,
                    a.account_name,
                    a.account_type,
                    a.normal_balance,
                    a.role,
                    by_account[a.account_id].statement,
                    by_account[a.account_id].line_id,
                    by_account[a.account_id].cf_class,
                )
                for a in accounts
            ],
        ),
        "FactGL.csv": (
            (
                "line_id",
                "je_id",
                "posting_date",
                "period",
                "account_id",
                "debit_cents",
                "credit_cents",
                "amount_cents",
            ),
            [
                (
                    x.line_id,
                    x.je_id,
                    x.posting_date.isoformat(),
                    x.period,
                    x.account_id,
                    str(x.debit_cents),
                    str(x.credit_cents),
                    str(x.amount_cents),
                )
                for x in lines
            ],
        ),
        "FactBudget.csv": (
            ("budget_id", "period", "account_id", "amount_cents"),
            [
                (b.budget_id, b.period, b.account_id, str(b.amount_cents))
                for b in budget
            ],
        ),
        "DimCustomer.csv": (
            ("customer_id", "customer_name"),
            [(c.customer_id, c.customer_name) for c in customers],
        ),
        "DimVendor.csv": (
            ("vendor_id", "vendor_name"),
            [(v.vendor_id, v.vendor_name) for v in vendors],
        ),
        "FactAROpen.csv": (
            OPEN_HEADER,
            _open_rows(inputs.ar_invoices, inputs.ar_receipts, as_of),
        ),
        "FactAPOpen.csv": (
            OPEN_HEADER,
            _open_rows(inputs.ap_invoices, inputs.ap_payments, as_of),
        ),
    }


def _write_csv(path: Path, table: Table) -> None:
    with path.open("x", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(table[0])
        writer.writerows(table[1])


def _clean(folder: Path) -> None:
    try:
        for path in folder.iterdir():
            path.unlink()
        folder.rmdir()
    except OSError:
        pass


def write_tables(out: Path, tables: dict[str, Table], force: bool) -> None:
    shown = plain(str(out))
    if kind_of(out) == "link":
        raise ValueError(f"output path is a symbolic link: {shown}")
    kind = kind_of(out, follow=True)
    if kind not in ("missing", "folder"):
        raise ValueError(f"output path is not a folder: {shown}")
    if kind_of(out.parent, follow=True) != "folder":
        raise ValueError(f"output parent folder not found: {shown}")
    for name in FILE_NAMES:
        if kind_of(out / name) not in ("missing", "file"):
            raise ValueError(f"output file is not a regular file: {name}")
    try:
        if kind == "folder" and any(out.iterdir()) and not force:
            raise ValueError(
                f"output folder is not empty: {shown} (use --force to overwrite "
                "the model files, other files are left alone)"
            )
        stage = out.parent / f".{out.name}.tmp-{secrets.token_hex(4)}"
        stage.mkdir()
    except OSError as e:
        raise ValueError(f"could not write {shown}: {e.strerror}") from None
    try:
        for name in FILE_NAMES:
            _write_csv(stage / name, tables[name])
        if kind == "missing":
            os.rename(stage, out)
        else:
            for name in FILE_NAMES:
                os.replace(stage / name, out / name)
    except OSError as e:
        _clean(stage)
        raise ValueError(f"could not write {shown}: {e.strerror}") from None
    _clean(stage)


def build_data(
    source: Path,
    map_path: Path,
    out: Path,
    column_map_path: Path | None = None,
    as_of: date | None = None,
    force: bool = False,
) -> dict[str, int]:
    column_map = load_column_map(column_map_path) if column_map_path else None
    inputs = load_inputs(source, column_map)
    map_rows = load_statement_map(map_path)
    tables = build_tables(inputs, map_rows, as_of)
    write_tables(out, tables, force)
    return {name: len(tables[name][1]) for name in FILE_NAMES}
