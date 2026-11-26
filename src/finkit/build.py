"""Model files."""

import csv
import os
import secrets
from datetime import date
from pathlib import Path

from finkit.colmap import load_column_map
from finkit.datedim import HEADER as DATE_HEADER
from finkit.datedim import date_range, date_rows
from finkit.io import load_bridge, load_inputs, load_layout, load_statement_map
from finkit.layout import Edge, LayoutLine, build_layout, leaf_factors
from finkit.model import Inputs, Invoice, MapRow, Settlement
from finkit.notice import NAME as NOTICE_NAME
from finkit.notice import OWN_START, SAMPLE_TEXT
from finkit.notice import TEXT as NOTICE_TEXT
from finkit.readfile import kind_of, open_regular, plain
from finkit.statements import check_map

FILE_NAMES = (
    "DimAccount.csv",
    "FactGL.csv",
    "FactBudget.csv",
    "DimCustomer.csv",
    "DimVendor.csv",
    "FactAROpen.csv",
    "FactAPOpen.csv",
)

EXTRA_FILE_NAMES = (
    "DimDate.csv",
    "DimStatementLine.csv",
    "BridgeStatementLine.csv",
    "BridgeLeaf.csv",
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


def _as_of(inputs: Inputs, as_of: date | None) -> date:
    if as_of is not None:
        return as_of
    if not inputs.journal_lines:
        raise ValueError("no journal lines: give an as-of date")
    return max(line.posting_date for line in inputs.journal_lines)


def _all_dates(inputs: Inputs, as_of: date) -> list[date]:
    days = [as_of]
    days.extend(x.posting_date for x in inputs.journal_lines)
    for b in inputs.budget_lines:
        days.append(date(int(b.period[:4]), int(b.period[5:7]), 1))
    for invoices in (inputs.ar_invoices, inputs.ap_invoices):
        for inv in invoices:
            days.extend((inv.invoice_date, inv.due_date))
    for settlements in (inputs.ar_receipts, inputs.ap_payments):
        days.extend(s.settle_date for s in settlements)
    return days


def build_tables(
    inputs: Inputs, map_rows: tuple[MapRow, ...], as_of: date | None = None
) -> dict[str, Table]:
    by_account = check_map(inputs, map_rows)
    as_of = _as_of(inputs, as_of)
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


def extra_tables(
    inputs: Inputs,
    map_rows: tuple[MapRow, ...],
    lines: tuple[LayoutLine, ...],
    edges: tuple[Edge, ...],
    as_of: date | None = None,
) -> dict[str, Table]:
    layout = build_layout(lines, edges, map_rows)
    first, last = date_range(_all_dates(inputs, _as_of(inputs, as_of)))
    return {
        "DimDate.csv": (DATE_HEADER, date_rows(first, last)),
        "DimStatementLine.csv": (
            ("line_id", "statement", "label", "sort_order"),
            [
                (x.line_id, x.statement, x.label, str(x.order))
                for x in sorted(lines, key=lambda x: x.line_id)
            ],
        ),
        "BridgeStatementLine.csv": (
            ("parent_id", "child_id", "sign"),
            [
                (e.parent_id, e.child_id, str(e.sign))
                for e in sorted(edges, key=lambda e: (e.parent_id, e.child_id))
            ],
        ),
        "BridgeLeaf.csv": (
            ("line_id", "leaf_id", "factor"),
            [(a, b, str(c)) for a, b, c in leaf_factors(layout)],
        ),
    }


def _write_csv(path: Path, table: Table) -> None:
    with path.open("x", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(table[0])
        writer.writerows(table[1])


def _write_notice(path: Path) -> None:
    with path.open("x", newline="", encoding="utf-8") as f:
        f.write(NOTICE_TEXT)


def _own_notice(path: Path) -> bool:
    start = OWN_START.encode("utf-8")
    try:
        with open_regular(path) as f:
            return f.read(len(start)) == start
    except OSError:
        return False


def write_sample_notice(folder: Path) -> None:
    path = folder / NOTICE_NAME
    if kind_of(path) != "missing":
        if kind_of(path) != "file" or not _own_notice(path):
            raise ValueError(f"{NOTICE_NAME} there was not written by this tool")
    path.write_text(SAMPLE_TEXT, encoding="utf-8", newline="\n")


def _clean(folder: Path) -> None:
    try:
        for path in folder.iterdir():
            path.unlink()
        folder.rmdir()
    except OSError:
        pass


def write_tables(
    out: Path,
    tables: dict[str, Table],
    force: bool,
    names: tuple[str, ...] = FILE_NAMES,
) -> None:
    shown = plain(str(out))
    if kind_of(out) == "link":
        raise ValueError(f"output path is a symbolic link: {shown}")
    kind = kind_of(out, follow=True)
    if kind not in ("missing", "folder"):
        raise ValueError(f"output path is not a folder: {shown}")
    if kind_of(out.parent, follow=True) != "folder":
        raise ValueError(f"output parent folder not found: {shown}")
    for name in (*names, NOTICE_NAME):
        if kind_of(out / name) not in ("missing", "file"):
            raise ValueError(f"output file is not a regular file: {name}")
    try:
        if kind == "folder" and any(out.iterdir()) and not force:
            raise ValueError(
                f"output folder is not empty: {shown} (use --force to replace "
                "the model files and a NOTICE.txt this tool wrote, "
                "other files are left alone)"
            )
        if kind_of(out / NOTICE_NAME) == "file" and not _own_notice(out / NOTICE_NAME):
            raise ValueError(
                f"NOTICE.txt in {shown} was not written by this tool "
                "(--force does not replace it, move or delete it first)"
            )
        stage = out.parent / f".{out.name}.tmp-{secrets.token_hex(4)}"
        stage.mkdir()
    except OSError as e:
        raise ValueError(f"could not write {shown}: {e.strerror}") from None
    try:
        for name in names:
            _write_csv(stage / name, tables[name])
        _write_notice(stage / NOTICE_NAME)
        if kind == "missing":
            os.rename(stage, out)
        else:
            for name in (*names, NOTICE_NAME):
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
    layout_path: Path | None = None,
    bridge_path: Path | None = None,
) -> dict[str, int]:
    if (layout_path is None) != (bridge_path is None):
        raise ValueError("give both the layout file and the bridge file, or neither")
    if out.resolve() == source.resolve():
        raise ValueError(f"output folder is the source folder: {plain(str(out))}")
    column_map = load_column_map(column_map_path) if column_map_path else None
    inputs = load_inputs(source, column_map)
    map_rows = load_statement_map(map_path)
    tables = build_tables(inputs, map_rows, as_of)
    names: tuple[str, ...] = FILE_NAMES
    if layout_path is not None and bridge_path is not None:
        lines = load_layout(layout_path)
        edges = load_bridge(bridge_path)
        tables.update(extra_tables(inputs, map_rows, lines, edges, as_of))
        names = FILE_NAMES + EXTRA_FILE_NAMES
    write_tables(out, tables, force, names)
    return {name: len(tables[name][1]) for name in names}
