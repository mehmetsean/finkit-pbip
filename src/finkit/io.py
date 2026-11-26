"""CSV loader."""

import csv
import io
import re
from datetime import date
from pathlib import Path
from typing import Any, BinaryIO

from finkit.colmap import ColumnMap
from finkit.layout import Edge, LayoutLine
from finkit.model import (
    Account,
    BudgetLine,
    Customer,
    Inputs,
    Invoice,
    JournalLine,
    MapRow,
    Settlement,
    Vendor,
)
from finkit.readfile import cut, find_file, kind_of, open_regular, plain
from finkit.tables import (
    BRIDGE_SPEC,
    CENTS,
    CENTS_NONNEG,
    DATE,
    ENUM,
    ENUMS,
    ID,
    INT,
    LAYOUT_SPEC,
    MAP_SPEC,
    PERIOD,
    REQUIRED,
    TABLES,
    Spec,
)

MAX_ROWS_PER_FILE = 1_000_000
MAX_LAYOUT_ROWS = 10_000
MAX_TOTAL_ROWS = 2_000_000
MAX_FILE_BYTES = 200_000_000
MAX_TOTAL_BYTES = 400_000_000
FIELD_CAP = 128
NAME_CAP = 256

INT_RE = re.compile(r"-?[0-9]{1,18}")
ISO_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
PERIOD_RE = re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])")

Row = tuple[int, tuple[Any, ...]]


class _Budget:
    def __init__(self) -> None:
        self.rows = 0
        self.bytes = 0

    def add_bytes(self, name: str, count: int, file_size: int) -> None:
        if file_size > MAX_FILE_BYTES:
            raise ValueError(f"{name}: file is larger than {MAX_FILE_BYTES} bytes")
        self.bytes += count
        if self.bytes > MAX_TOTAL_BYTES:
            raise ValueError(f"{name}: folder has more than {MAX_TOTAL_BYTES} bytes")

    def add_row(self, name: str) -> None:
        self.rows += 1
        if self.rows > MAX_TOTAL_ROWS:
            raise ValueError(f"{name}: folder has more than {MAX_TOTAL_ROWS} rows")


class _Counted(io.RawIOBase):
    def __init__(self, raw: BinaryIO, budget: _Budget, name: str) -> None:
        super().__init__()
        self.raw = raw
        self.budget = budget
        self.name = name
        self.size = 0

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: Any) -> int:
        data = self.raw.read(len(buffer))
        self.size += len(data)
        self.budget.add_bytes(self.name, len(data), self.size)
        buffer[: len(data)] = data
        return len(data)

    def close(self) -> None:
        self.raw.close()
        super().close()


def _show(value: str) -> str:
    return ascii(cut(value, 40))


def _fail(name: str, line: int, column: str, message: str) -> ValueError:
    return ValueError(f"{name}: line {line}: column {column}: {message}")


def parse_date(value: str) -> date:
    if not ISO_RE.fullmatch(value):
        raise ValueError("not a date")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError("not a date") from None


def _convert(
    kind: str, field: str, value: str, name: str, line: int, column: str
) -> Any:
    if kind == ID:
        if value == "":
            raise _fail(name, line, column, "empty id")
        return value
    if kind == ENUM:
        if value not in ENUMS[field]:
            raise _fail(name, line, column, f"not an allowed value: {_show(value)}")
        return value
    if kind == DATE:
        try:
            return parse_date(value)
        except ValueError:
            raise _fail(
                name, line, column, f"not a date in the form YYYY-MM-DD: {_show(value)}"
            ) from None
    if kind == PERIOD:
        if not PERIOD_RE.fullmatch(value):
            raise _fail(
                name, line, column, f"not a period in the form YYYY-MM: {_show(value)}"
            )
        return value
    if kind == INT:
        if not INT_RE.fullmatch(value):
            raise _fail(name, line, column, f"not an integer: {_show(value)}")
        return int(value)
    if kind == CENTS_NONNEG and value == "":
        return 0
    if kind in (CENTS, CENTS_NONNEG):
        if not INT_RE.fullmatch(value):
            raise _fail(name, line, column, f"not an integer in cents: {_show(value)}")
        number = int(value)
        if kind == CENTS_NONNEG and number < 0:
            raise _fail(name, line, column, f"negative amount: {_show(value)}")
        return number
    return value


def _positions(
    name: str, header: list[str], spec: Spec, names: dict[str, str]
) -> list[str]:
    wanted_all = [names.get(field, field) for field, _ in spec]
    for wanted in wanted_all:
        if header.count(wanted) > 1:
            raise ValueError(f"{name}: column {ascii(wanted)} appears twice")
        if wanted not in header:
            raise ValueError(f"{name}: missing required column {ascii(wanted)}")
    return wanted_all


def _read_rows(
    path: Path,
    spec: Spec,
    names: dict[str, str],
    budget: _Budget,
    max_rows: int | None = None,
) -> list[Row]:
    name = plain(path.name)
    cap_rows = MAX_ROWS_PER_FILE if max_rows is None else max_rows
    rows: list[Row] = []
    try:
        counted = _Counted(open_regular(path), budget, name)
        with io.TextIOWrapper(
            io.BufferedReader(counted), encoding="utf-8-sig", newline=""
        ) as f:
            reader = csv.reader(f, strict=True)
            header = next(reader, None)
            if header is None:
                raise ValueError(f"{name}: file is empty")
            wanted = _positions(name, header, spec, names)
            index = [header.index(w) for w in wanted]
            before = reader.line_num
            for row in reader:
                line = before + 1
                before = reader.line_num
                if before > cap_rows + 1:
                    raise ValueError(f"{name}: more than {cap_rows} lines")
                if not row:
                    continue
                budget.add_row(name)
                if len(row) != len(header):
                    raise ValueError(
                        f"{name}: line {line}: has {len(row)} fields, "
                        f"expected {len(header)}"
                    )
                values = []
                for (field, kind), column, pos in zip(spec, wanted, index, strict=True):
                    cap = NAME_CAP if field.endswith("_name") else FIELD_CAP
                    if len(row[pos]) > cap:
                        raise _fail(name, line, column, f"longer than {cap} characters")
                    values.append(_convert(kind, field, row[pos], name, line, column))
                rows.append((line, tuple(values)))
    except UnicodeDecodeError:
        raise ValueError(f"{name}: not valid UTF-8") from None
    except csv.Error as e:
        raise ValueError(f"{name}: not valid CSV, {e}") from None
    except OSError as e:
        raise ValueError(f"{name}: could not read the file ({e.strerror})") from None
    return rows


def _unique(file: str, rows: list[Row], column: str, key: int = 0) -> dict[str, int]:
    seen: dict[str, int] = {}
    for line, values in rows:
        value = values[key]
        if value in seen:
            raise _fail(
                file,
                line,
                column,
                f"duplicate value {_show(value)}, first seen on line {seen[value]}",
            )
        seen[value] = line
    return seen


def _known(
    file: str, rows: list[Row], key: int, column: str, known: Any, what: str
) -> None:
    for line, values in rows:
        if values[key] not in known:
            raise _fail(file, line, column, f"{what} not found: {_show(values[key])}")


class _Source:
    def __init__(self, folder: Path, column_map: ColumnMap) -> None:
        self.folder = folder
        self.column_map = column_map
        self.budget = _Budget()

    def table(self, table: str) -> tuple[str, list[Row]]:
        file_name = f"{table}.csv"
        path = find_file(self.folder / file_name, table in REQUIRED)
        if path is None:
            return file_name, []
        names = self.column_map.get(table, {})
        rows = _read_rows(path, TABLES[table], names, self.budget)
        return plain(file_name), rows

    def column(self, table: str, field: str) -> str:
        return self.column_map.get(table, {}).get(field, field)


def _invoices(
    src: _Source, table: str, party_field: str, parties: set[str]
) -> tuple[tuple[Invoice, ...], list[Row]]:
    file, rows = src.table(table)
    _unique(file, rows, src.column(table, "invoice_id"))
    _known(file, rows, 1, src.column(table, party_field), parties, "party")
    invoices = tuple(Invoice(v[0], v[1], v[2], v[3], v[4]) for _, v in rows)
    return invoices, rows


def _settlements(
    src: _Source, table: str, invoice_rows: list[Row]
) -> tuple[Settlement, ...]:
    file, rows = src.table(table)
    _unique(file, rows, src.column(table, TABLES[table][0][0]))
    ids = {v[0] for _, v in invoice_rows}
    _known(file, rows, 1, src.column(table, "invoice_id"), ids, "invoice")
    return tuple(Settlement(v[0], v[1], v[2], v[3]) for _, v in rows)


def load_inputs(folder: Path, column_map: ColumnMap | None = None) -> Inputs:
    if kind_of(folder, follow=True) != "folder":
        raise ValueError(f"folder not found: {plain(str(folder))}")
    src = _Source(folder, column_map or {})
    file, rows = src.table("chart_of_accounts")
    _unique(file, rows, src.column("chart_of_accounts", "account_id"))
    accounts = tuple(Account(*v) for _, v in rows)
    account_ids = {a.account_id for a in accounts}

    file, rows = src.table("journal_lines")
    _unique(file, rows, src.column("journal_lines", "line_id"))
    _known(
        file, rows, 3, src.column("journal_lines", "account_id"), account_ids, "account"
    )
    lines = tuple(JournalLine(*v) for _, v in rows)

    file, rows = src.table("customers")
    _unique(file, rows, src.column("customers", "customer_id"))
    customers = tuple(Customer(*v) for _, v in rows)
    file, rows = src.table("vendors")
    _unique(file, rows, src.column("vendors", "vendor_id"))
    vendors = tuple(Vendor(*v) for _, v in rows)

    ar_inv, ar_rows = _invoices(
        src, "ar_invoices", "customer_id", {c.customer_id for c in customers}
    )
    ar_rec = _settlements(src, "ar_receipts", ar_rows)
    ap_inv, ap_rows = _invoices(
        src, "ap_invoices", "vendor_id", {v.vendor_id for v in vendors}
    )
    ap_pay = _settlements(src, "ap_payments", ap_rows)

    file, rows = src.table("budget_lines")
    _unique(file, rows, src.column("budget_lines", "budget_id"))
    _known(
        file, rows, 2, src.column("budget_lines", "account_id"), account_ids, "account"
    )
    budget = tuple(BudgetLine(*v) for _, v in rows)
    return Inputs(
        accounts, lines, customers, vendors, ar_inv, ar_rec, ap_inv, ap_pay, budget
    )


def load_statement_map(path: Path) -> tuple[MapRow, ...]:
    name = plain(path.name)
    rows = _read_rows(find_file(path, True) or path, MAP_SPEC, {}, _Budget())
    _unique(name, rows, "account_id")
    for line, (_, statement, _, cf_class) in rows:
        if statement == "BS" and cf_class == "":
            raise _fail(name, line, "cf_class", "a BS row needs a cf_class")
        if statement == "PL" and cf_class != "":
            raise _fail(name, line, "cf_class", "a PL row must have an empty cf_class")
    return tuple(MapRow(*v) for _, v in rows)


def load_layout(path: Path) -> tuple[LayoutLine, ...]:
    rows = _read_rows(
        find_file(path, True) or path, LAYOUT_SPEC, {}, _Budget(), MAX_LAYOUT_ROWS
    )
    return tuple(LayoutLine(*v) for _, v in rows)


def load_bridge(path: Path) -> tuple[Edge, ...]:
    rows = _read_rows(
        find_file(path, True) or path, BRIDGE_SPEC, {}, _Budget(), MAX_LAYOUT_ROWS
    )
    return tuple(Edge(*v) for _, v in rows)
