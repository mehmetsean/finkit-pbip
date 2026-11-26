import errno
import os
import re
from datetime import date
from pathlib import Path

import pytest

import finkit.io as fio
from finkit.io import load_inputs, parse_date
from finkit.model import (
    Account,
    BudgetLine,
    Customer,
    Invoice,
    JournalLine,
    Settlement,
    Vendor,
)
from finkit.readfile import FileTooLarge, open_regular, read_limited
from helpers import (
    AP_INVOICES,
    AP_PAYMENTS,
    AR_INVOICES,
    AR_RECEIPTS,
    BUDGET,
    CHART,
    CUSTOMERS,
    FILES,
    JOURNAL,
    VENDORS,
    write_source,
)


def edit(text: str, old: str, new: str) -> str:
    assert old in text
    return text.replace(old, new, 1)


def fail(tmp_path: Path, message: str, **replace: str | None) -> None:
    folder = write_source(tmp_path / "src", **replace)
    with pytest.raises(ValueError, match="^" + re.escape(message) + "$"):
        load_inputs(folder)


def test_full_fixture(tmp_path: Path) -> None:
    inputs = load_inputs(write_source(tmp_path))
    assert len(inputs.accounts) == 5
    assert len(inputs.journal_lines) == 12
    assert len(inputs.customers) == 2
    assert len(inputs.vendors) == 1
    assert len(inputs.ar_invoices) == 2
    assert len(inputs.ar_receipts) == 2
    assert len(inputs.ap_invoices) == 1
    assert len(inputs.ap_payments) == 1
    assert len(inputs.budget_lines) == 2
    assert inputs.accounts[1] == Account(
        "1100", "Receivables", "ASSET", "DEBIT", "AR_CONTROL"
    )
    assert inputs.accounts[3].role == ""
    assert inputs.journal_lines[0] == JournalLine(
        "JL-1", "JE-1", date(2025, 1, 5), "1100", 10000, 0
    )
    assert sum(x.debit_cents for x in inputs.journal_lines) == 35500
    assert sum(x.credit_cents for x in inputs.journal_lines) == 35500
    assert inputs.customers[0] == Customer("C-1", "Atlas LLC")
    assert inputs.vendors[0] == Vendor("V-1", "Cedar Co")
    assert inputs.ar_invoices[1] == Invoice(
        "INV-2", "C-2", date(2025, 1, 8), date(2025, 2, 22), 2500
    )
    assert inputs.ar_receipts[1] == Settlement("R-2", "INV-1", date(2025, 2, 10), 3000)
    assert inputs.ap_invoices[0].party_id == "V-1"
    assert inputs.ap_payments[0] == Settlement(
        "PAY-1", "BILL-1", date(2025, 2, 1), 8000
    )
    assert inputs.budget_lines[1] == BudgetLine("B-2", "2025-01", "5000", 8000)


def test_optional_tables_missing(tmp_path: Path) -> None:
    names = [n.removesuffix(".csv") for n in FILES]
    optional = {
        n: None for n in names if n not in ("chart_of_accounts", "journal_lines")
    }
    inputs = load_inputs(write_source(tmp_path, **optional))
    assert len(inputs.journal_lines) == 12
    assert inputs.customers == ()
    assert inputs.ar_invoices == ()
    assert inputs.budget_lines == ()


def test_required_missing(tmp_path: Path) -> None:
    fail(
        tmp_path,
        "chart_of_accounts.csv: required file not found",
        chart_of_accounts=None,
    )


def test_folder_not_found(tmp_path: Path) -> None:
    with pytest.raises(
        ValueError,
        match="^" + re.escape("folder not found: " + str(tmp_path / "nope")) + "$",
    ):
        load_inputs(tmp_path / "nope")


def test_folder_name_is_plain(tmp_path: Path) -> None:
    message = f"folder not found: {tmp_path}/a\\x1bb"
    with pytest.raises(ValueError, match="^" + re.escape(message) + "$"):
        load_inputs(tmp_path / "a\x1bb")


def test_symlink_not_read(tmp_path: Path) -> None:
    folder = write_source(tmp_path / "src", customers=None)
    target = tmp_path / "real.csv"
    target.write_text(CUSTOMERS, encoding="utf-8")
    (folder / "customers.csv").symlink_to(target)
    with pytest.raises(
        ValueError,
        match="^" + re.escape("customers.csv: is a symbolic link, not read") + "$",
    ):
        load_inputs(folder)


def test_folder_in_place_of_file(tmp_path: Path) -> None:
    folder = write_source(tmp_path / "src", customers=None)
    (folder / "customers.csv").mkdir()
    with pytest.raises(
        ValueError, match="^" + re.escape("customers.csv: not a regular file") + "$"
    ):
        load_inputs(folder)


def test_unreadable_file(tmp_path: Path) -> None:
    folder = write_source(tmp_path / "src")
    path = folder / "vendors.csv"
    os.chmod(path, 0)
    try:
        message = "vendors.csv: could not read the file (Permission denied)"
        with pytest.raises(ValueError, match="^" + re.escape(message) + "$"):
            load_inputs(folder)
    finally:
        os.chmod(path, 0o644)


def test_empty_file(tmp_path: Path) -> None:
    fail(tmp_path, "vendors.csv: file is empty", vendors="")


def test_header_only_file_is_empty_table(tmp_path: Path) -> None:
    inputs = load_inputs(
        write_source(
            tmp_path,
            vendors="vendor_id,vendor_name\n",
            ap_invoices=None,
            ap_payments=None,
        )
    )
    assert inputs.vendors == ()


def test_missing_column(tmp_path: Path) -> None:
    text = edit(JOURNAL, "credit_cents", "credit")
    fail(
        tmp_path,
        "journal_lines.csv: missing required column 'credit_cents'",
        journal_lines=text,
    )


def test_duplicate_header(tmp_path: Path) -> None:
    text = edit(VENDORS, "vendor_name", "vendor_id")
    fail(tmp_path, "vendors.csv: column 'vendor_id' appears twice", vendors=text)


def test_duplicate_unused_header_is_fine(tmp_path: Path) -> None:
    text = "vendor_id,vendor_name,x,x\nV-1,Cedar,1,2\n"
    inputs = load_inputs(
        write_source(tmp_path, vendors=text, ap_invoices=None, ap_payments=None)
    )
    assert inputs.vendors == (Vendor("V-1", "Cedar"),)


def test_bom_and_extra_columns(tmp_path: Path) -> None:
    text = chr(0xFEFF) + "vendor_id,junk,vendor_name\nV-1,zzz,Cedar\n"
    inputs = load_inputs(
        write_source(tmp_path, vendors=text, ap_invoices=None, ap_payments=None)
    )
    assert inputs.vendors == (Vendor("V-1", "Cedar"),)


def test_blank_lines_skipped(tmp_path: Path) -> None:
    text = "vendor_id,vendor_name\n\nV-1,Cedar\n\n"
    inputs = load_inputs(
        write_source(tmp_path, vendors=text, ap_invoices=None, ap_payments=None)
    )
    assert len(inputs.vendors) == 1


def test_wrong_field_count(tmp_path: Path) -> None:
    text = "vendor_id,vendor_name\nV-1,Cedar\nV-2\n"
    fail(tmp_path, "vendors.csv: line 3: has 1 fields, expected 2", vendors=text)


def test_not_utf8(tmp_path: Path) -> None:
    folder = write_source(tmp_path / "src")
    (folder / "vendors.csv").write_bytes(b"vendor_id,vendor_name\nV-1,Ced\xffar\n")
    with pytest.raises(
        ValueError, match="^" + re.escape("vendors.csv: not valid UTF-8") + "$"
    ):
        load_inputs(folder)


def test_bad_csv_quote(tmp_path: Path) -> None:
    text = 'vendor_id,vendor_name\nV-1,"Cedar"x\n'
    fail(tmp_path, "vendors.csv: not valid CSV, ',' expected after '\"'", vendors=text)


def test_field_too_long(tmp_path: Path) -> None:
    fail(
        tmp_path,
        "vendors.csv: line 2: column vendor_id: longer than 128 characters",
        vendors="vendor_id,vendor_name\n" + "v" * 129 + ",A\n",
        ap_invoices=None,
        ap_payments=None,
    )
    fail(
        tmp_path,
        "vendors.csv: line 2: column vendor_name: longer than 256 characters",
        vendors="vendor_id,vendor_name\nV-1," + "n" * 257 + "\n",
    )


def test_field_at_cap_is_fine(tmp_path: Path) -> None:
    text = "vendor_id,vendor_name\n" + "v" * 128 + "," + "n" * 256 + "\n"
    inputs = load_inputs(
        write_source(tmp_path, vendors=text, ap_invoices=None, ap_payments=None)
    )
    assert len(inputs.vendors[0].vendor_name) == 256


def test_empty_id(tmp_path: Path) -> None:
    fail(
        tmp_path,
        "vendors.csv: line 2: column vendor_id: empty id",
        vendors="vendor_id,vendor_name\n,A\n",
    )


def test_enum_values(tmp_path: Path) -> None:
    text = edit(CHART, "ASSET,DEBIT,CASH", "ASSETS,DEBIT,CASH")
    fail(
        tmp_path,
        "chart_of_accounts.csv: line 2: column account_type: not an allowed value: 'ASSETS'",
        chart_of_accounts=text,
    )
    text = edit(CHART, "ASSET,DEBIT,CASH", "ASSET,debit,CASH")
    fail(
        tmp_path,
        "chart_of_accounts.csv: line 2: column normal_balance: not an allowed value: 'debit'",
        chart_of_accounts=text,
    )
    text = edit(CHART, "ASSET,DEBIT,CASH", "ASSET,DEBIT,BANK")
    fail(
        tmp_path,
        "chart_of_accounts.csv: line 2: column role: not an allowed value: 'BANK'",
        chart_of_accounts=text,
    )


@pytest.mark.parametrize(
    "value",
    [
        "2025-1-5",
        "2025-02-30",
        "05/01/2025",
        "2025-01-05 ",
        "20250105",
        "２025-01-05",
        "2025-01-05\n",
        "",
    ],
)
def test_bad_dates(tmp_path: Path, value: str) -> None:
    text = edit(JOURNAL, "2025-01-05,2025-01,1100", f'"{value}",2025-01,1100')
    message = (
        "journal_lines.csv: line 2: column posting_date: "
        f"not a date in the form YYYY-MM-DD: {ascii(value)}"
    )
    fail(tmp_path, message, journal_lines=text)


def test_date_limits() -> None:
    assert parse_date("0001-01-01") == date(1, 1, 1)
    assert parse_date("9999-12-31") == date(9999, 12, 31)
    assert parse_date("2024-02-29") == date(2024, 2, 29)
    with pytest.raises(ValueError, match="^" + re.escape("not a date") + "$"):
        parse_date("2025-02-29")
    with pytest.raises(ValueError, match="^" + re.escape("not a date") + "$"):
        parse_date("0000-01-01")
    with pytest.raises(ValueError, match="^" + re.escape("not a date") + "$"):
        parse_date("2025-2-9")


@pytest.mark.parametrize(
    "value", ["10.5", "1e3", "-", "+5", "1" * 19, "1" * 100, "0x10", "1 0", "١"]
)
def test_bad_cents(tmp_path: Path, value: str) -> None:
    text = edit(AR_INVOICES, ",10000\n", f",{value}\n")
    message = (
        "ar_invoices.csv: line 2: column amount_cents: not an integer in cents: "
        + ascii(value if len(value) <= 40 else value[:36] + " ...")
    )
    fail(tmp_path, message, ar_invoices=text)


def test_huge_integer_text_is_cut_by_field_cap(tmp_path: Path) -> None:
    text = edit(AR_INVOICES, ",10000\n", "," + "1" * 5000 + "\n")
    message = "ar_invoices.csv: line 2: column amount_cents: longer than 128 characters"
    fail(tmp_path, message, ar_invoices=text)


def test_blank_cents_in_invoice_fails(tmp_path: Path) -> None:
    text = edit(AR_INVOICES, ",10000\n", ",\n")
    fail(
        tmp_path,
        "ar_invoices.csv: line 2: column amount_cents: not an integer in cents: ''",
        ar_invoices=text,
    )


def test_cents_extremes(tmp_path: Path) -> None:
    big = "9" * 18
    text = edit(AR_INVOICES, ",10000\n", f",{big}\n")
    text = edit(text, ",2500\n", f",-{big}\n")
    inputs = load_inputs(write_source(tmp_path, ar_invoices=text))
    assert inputs.ar_invoices[0].amount_cents == 999999999999999999
    assert inputs.ar_invoices[1].amount_cents == -999999999999999999


def test_blank_debit_and_credit_are_zero(tmp_path: Path) -> None:
    text = edit(JOURNAL, "1100,10000,0\n", "1100,10000,\n")
    text = edit(text, "4000,0,10000\n", "4000,,10000\n")
    lines = load_inputs(write_source(tmp_path, journal_lines=text)).journal_lines
    assert (lines[0].debit_cents, lines[0].credit_cents) == (10000, 0)
    assert (lines[1].debit_cents, lines[1].credit_cents) == (0, 10000)


def test_negative_debit_and_credit(tmp_path: Path) -> None:
    text = edit(JOURNAL, "1100,10000,0\n", "1100,-10000,0\n")
    fail(
        tmp_path,
        "journal_lines.csv: line 2: column debit_cents: negative amount: '-10000'",
        journal_lines=text,
    )
    text = edit(JOURNAL, "4000,0,10000\n", "4000,0,-1\n")
    fail(
        tmp_path,
        "journal_lines.csv: line 3: column credit_cents: negative amount: '-1'",
        journal_lines=text,
    )


def test_both_debit_and_credit_allowed(tmp_path: Path) -> None:
    text = edit(JOURNAL, "1100,10000,0\n", "1100,700,250\n")
    line = load_inputs(write_source(tmp_path, journal_lines=text)).journal_lines[0]
    assert (line.debit_cents, line.credit_cents, line.amount_cents) == (700, 250, 450)


@pytest.mark.parametrize(
    "value", ["2025-13", "2025-1", "2025-00", "25-01", "2025-01-01"]
)
def test_bad_period(tmp_path: Path, value: str) -> None:
    text = edit(BUDGET, "2025-01,4000", f"{value},4000")
    message = (
        "budget_lines.csv: line 2: column period: not a period in the form YYYY-MM: "
        + ascii(value)
    )
    fail(tmp_path, message, budget_lines=text)


def test_wrong_period_column_in_journal_is_ignored(tmp_path: Path) -> None:
    text = edit(JOURNAL, "2025-01-05,2025-01,1100", "2025-01-05,1999-09,1100")
    lines = load_inputs(write_source(tmp_path, journal_lines=text)).journal_lines
    assert lines[0].period == "2025-01"


DUPLICATES = [
    ("chart_of_accounts", CHART, "account_id", "1000"),
    ("journal_lines", JOURNAL, "line_id", "JL-1"),
    ("customers", CUSTOMERS, "customer_id", "C-1"),
    ("vendors", VENDORS, "vendor_id", "V-1"),
    ("ar_invoices", AR_INVOICES, "invoice_id", "INV-1"),
    ("ar_receipts", AR_RECEIPTS, "receipt_id", "R-1"),
    ("ap_invoices", AP_INVOICES, "invoice_id", "BILL-1"),
    ("ap_payments", AP_PAYMENTS, "payment_id", "PAY-1"),
    ("budget_lines", BUDGET, "budget_id", "B-1"),
]


@pytest.mark.parametrize(("table", "text", "column", "key"), DUPLICATES)
def test_duplicate_primary_key(
    tmp_path: Path, table: str, text: str, column: str, key: str
) -> None:
    lines = text.splitlines(keepends=True)
    doubled = "".join([lines[0], lines[1], lines[1], *lines[2:]])
    message = f"{table}.csv: line 3: column {column}: duplicate value {ascii(key)}, first seen on line 2"
    fail(tmp_path, message, **{table: doubled})


def test_journal_account_not_in_chart(tmp_path: Path) -> None:
    text = edit(JOURNAL, "1000,4000,0", "9999,4000,0")
    fail(
        tmp_path,
        "journal_lines.csv: line 4: column account_id: account not found: '9999'",
        journal_lines=text,
    )


def test_budget_account_not_in_chart(tmp_path: Path) -> None:
    text = edit(BUDGET, "5000,8000", "9999,8000")
    fail(
        tmp_path,
        "budget_lines.csv: line 3: column account_id: account not found: '9999'",
        budget_lines=text,
    )


def test_invoice_party_not_in_master(tmp_path: Path) -> None:
    text = edit(AR_INVOICES, "INV-2,C-2", "INV-2,C-9")
    fail(
        tmp_path,
        "ar_invoices.csv: line 3: column customer_id: party not found: 'C-9'",
        ar_invoices=text,
    )
    text = edit(AP_INVOICES, "BILL-1,V-1", "BILL-1,V-9")
    fail(
        tmp_path,
        "ap_invoices.csv: line 2: column vendor_id: party not found: 'V-9'",
        ap_invoices=text,
    )


def test_missing_master_file_fails_invoices(tmp_path: Path) -> None:
    fail(
        tmp_path,
        "ar_invoices.csv: line 2: column customer_id: party not found: 'C-1'",
        customers=None,
    )


def test_settlement_invoice_not_found(tmp_path: Path) -> None:
    text = edit(AR_RECEIPTS, "R-2,C-1,INV-1", "R-2,C-1,INV-9")
    fail(
        tmp_path,
        "ar_receipts.csv: line 3: column invoice_id: invoice not found: 'INV-9'",
        ar_receipts=text,
    )
    text = edit(AP_PAYMENTS, "BILL-1", "BILL-9")
    fail(
        tmp_path,
        "ap_payments.csv: line 2: column invoice_id: invoice not found: 'BILL-9'",
        ap_payments=text,
    )


def test_receipt_cannot_point_at_payable_invoice(tmp_path: Path) -> None:
    text = edit(AR_RECEIPTS, "R-1,C-1,INV-1", "R-1,C-1,BILL-1")
    fail(
        tmp_path,
        "ar_receipts.csv: line 2: column invoice_id: invoice not found: 'BILL-1'",
        ar_receipts=text,
    )


def test_settlement_without_invoice_file(tmp_path: Path) -> None:
    fail(
        tmp_path,
        "ap_payments.csv: line 2: column invoice_id: invoice not found: 'BILL-1'",
        ap_invoices=None,
    )


def test_negative_invoice_and_settlement_allowed(tmp_path: Path) -> None:
    inv = edit(AR_INVOICES, ",2500\n", ",-2500\n")
    rec = edit(AR_RECEIPTS, ",3000\n", ",-3000\n")
    inputs = load_inputs(write_source(tmp_path, ar_invoices=inv, ar_receipts=rec))
    assert inputs.ar_invoices[1].amount_cents == -2500
    assert inputs.ar_receipts[1].amount_cents == -3000


def test_column_map_renames(tmp_path: Path) -> None:
    text = "Id,Entry,Day,Acct,Dr,Cr\nA1,E1,2025-03-01,1000,500,0\nA2,E1,2025-03-01,4000,0,500\n"
    cmap = {
        "journal_lines": {
            "line_id": "Id",
            "je_id": "Entry",
            "posting_date": "Day",
            "account_id": "Acct",
            "debit_cents": "Dr",
            "credit_cents": "Cr",
        }
    }
    inputs = load_inputs(write_source(tmp_path, journal_lines=text), cmap)
    assert inputs.journal_lines[1] == JournalLine(
        "A2", "E1", date(2025, 3, 1), "4000", 0, 500
    )


def test_column_map_names_source_column_in_errors(tmp_path: Path) -> None:
    cmap = {"journal_lines": {"debit_cents": "Dr", "credit_cents": "Cr"}}
    text = "line_id,je_id,posting_date,account_id,Dr,Cr\nA1,E1,2025-03-01,1000,x,0\n"
    folder = write_source(tmp_path / "a", journal_lines=text)
    message = "journal_lines.csv: line 2: column Dr: not an integer in cents: 'x'"
    with pytest.raises(ValueError, match="^" + re.escape(message) + "$"):
        load_inputs(folder, cmap)
    folder = write_source(tmp_path / "b")
    message = "journal_lines.csv: missing required column 'Dr'"
    with pytest.raises(ValueError, match="^" + re.escape(message) + "$"):
        load_inputs(folder, cmap)


def test_column_map_names_source_column_in_duplicate_error(tmp_path: Path) -> None:
    cmap = {"vendors": {"vendor_id": "VID"}}
    text = "VID,vendor_name\nV-1,A\nV-1,B\n"
    folder = write_source(tmp_path, vendors=text, ap_invoices=None, ap_payments=None)
    message = (
        "vendors.csv: line 3: column VID: duplicate value 'V-1', first seen on line 2"
    )
    with pytest.raises(ValueError, match="^" + re.escape(message) + "$"):
        load_inputs(folder, cmap)


def test_column_map_names_source_column_in_cross_checks(tmp_path: Path) -> None:
    cmap = {
        "ar_invoices": {"customer_id": "Cust"},
        "ar_receipts": {"invoice_id": "Inv"},
    }
    inv = edit(AR_INVOICES, "customer_id", "Cust")
    inv = edit(inv, "INV-2,C-2", "INV-2,C-9")
    folder = write_source(tmp_path / "a", ar_invoices=inv)
    message = "ar_invoices.csv: line 3: column Cust: party not found: 'C-9'"
    with pytest.raises(ValueError, match="^" + re.escape(message) + "$"):
        load_inputs(folder, cmap)
    rec = edit(AR_RECEIPTS, "invoice_id", "Inv")
    rec = edit(rec, "R-2,C-1,INV-1", "R-2,C-1,INV-9")
    folder = write_source(tmp_path / "b", ar_receipts=rec)
    message = "ar_receipts.csv: line 3: column Inv: invoice not found: 'INV-9'"
    with pytest.raises(ValueError, match="^" + re.escape(message) + "$"):
        load_inputs(folder, {"ar_receipts": {"invoice_id": "Inv"}})


def vendors_text(count: int) -> str:
    rows = "".join(f"V-{n},Name\n" for n in range(count))
    return "vendor_id,vendor_name\n" + rows


def test_row_cap_per_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fio, "MAX_ROWS_PER_FILE", 12)
    fail(tmp_path, "vendors.csv: more than 12 lines", vendors=vendors_text(13))


def test_row_cap_at_limit_is_fine(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fio, "MAX_ROWS_PER_FILE", 12)
    folder = write_source(tmp_path, vendors=vendors_text(12), ap_invoices=None)
    (folder / "ap_payments.csv").unlink()
    assert len(load_inputs(folder).vendors) == 12


def test_total_row_cap(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fio, "MAX_TOTAL_ROWS", 6)
    fail(tmp_path, "journal_lines.csv: folder has more than 6 rows")


def test_file_byte_cap(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fio, "MAX_FILE_BYTES", len(CHART) - 1)
    fail(tmp_path, f"chart_of_accounts.csv: file is larger than {len(CHART) - 1} bytes")


def test_file_byte_cap_at_limit_is_fine(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fio, "MAX_FILE_BYTES", len(JOURNAL))
    assert len(load_inputs(write_source(tmp_path)).journal_lines) == 12


def test_total_byte_cap(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    limit = len(CHART) + len(JOURNAL)
    monkeypatch.setattr(fio, "MAX_TOTAL_BYTES", limit)
    fail(tmp_path, f"customers.csv: folder has more than {limit} bytes")


def test_negative_budget_allowed(tmp_path: Path) -> None:
    text = edit(BUDGET, ",8000\n", ",-8000\n")
    inputs = load_inputs(write_source(tmp_path, budget_lines=text))
    assert inputs.budget_lines[1].amount_cents == -8000


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores file modes")
def test_unreadable_folder(tmp_path: Path) -> None:
    folder = write_source(tmp_path / "src")
    os.chmod(folder, 0)
    try:
        message = "chart_of_accounts.csv: could not read the file"
        with pytest.raises(ValueError, match="^" + re.escape(message) + "$"):
            load_inputs(folder)
    finally:
        os.chmod(folder, 0o755)


def test_fifo_is_not_a_regular_file(tmp_path: Path) -> None:
    folder = write_source(tmp_path / "src", customers=None)
    os.mkfifo(folder / "customers.csv")
    with pytest.raises(
        ValueError, match="^" + re.escape("customers.csv: not a regular file") + "$"
    ):
        load_inputs(folder)


def test_open_regular_refuses_symlink_and_fifo(tmp_path: Path) -> None:
    real = tmp_path / "real.csv"
    real.write_text("x", encoding="utf-8")
    link = tmp_path / "link.csv"
    link.symlink_to(real)
    with pytest.raises(
        OSError,
        match="^"
        + re.escape(
            f"[Errno {errno.ELOOP}] Too many levels of symbolic links: "
            + repr(str(link))
        )
        + "$",
    ):
        open_regular(link)
    fifo = tmp_path / "pipe.csv"
    os.mkfifo(fifo)
    with pytest.raises(
        OSError,
        match="^" + re.escape(f"[Errno {errno.EINVAL}] not a regular file") + "$",
    ):
        open_regular(fifo)
    with open_regular(real) as f:
        assert f.read() == b"x"


def test_read_limited_counts_what_it_reads(tmp_path: Path) -> None:
    path = tmp_path / "a.bin"
    path.write_bytes(b"abcd")
    assert read_limited(path, 4) == b"abcd"
    with pytest.raises(
        FileTooLarge, match="^" + re.escape("larger than 3 bytes") + "$"
    ):
        read_limited(path, 3)


def test_error_after_a_multi_line_account_name_names_the_right_line(
    tmp_path: Path,
) -> None:
    chart = CHART.replace("Cash,", '"Ca\nsh",').replace("Rent,EXPENSE", "Rent,EXPENS")
    fail(
        tmp_path,
        "chart_of_accounts.csv: line 7: column account_type: not an allowed value: "
        "'EXPENS'",
        chart_of_accounts=chart,
    )
