import csv
import errno
import os
import re
from datetime import date
from pathlib import Path
from typing import BinaryIO

import pytest

import finkit.build as fb
from finkit.build import FILE_NAMES, build_data, build_tables, write_tables
from finkit.io import load_inputs, load_statement_map
from finkit.notice import DISCLAIMER, LICENSE_LINE, NAME, TEXT
from helpers import (
    AR_RECEIPTS,
    BUDGET,
    CHART,
    CUSTOMERS,
    JOURNAL,
    MAP,
    VENDORS,
    write_source,
)


def make(tmp_path: Path, **replace: str | None) -> tuple[Path, Path]:
    source = write_source(tmp_path / "src", **replace)
    map_path = tmp_path / "map.csv"
    map_path.write_text(replace.get("map") or MAP, encoding="utf-8", newline="")
    return source, map_path


def tables(
    tmp_path: Path, as_of: date | None = None, **replace: str | None
) -> dict[str, fb.Table]:
    source, map_path = make(tmp_path, **replace)
    return build_tables(load_inputs(source), load_statement_map(map_path), as_of)


def read(path: Path) -> list[list[str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.reader(f))


def test_dim_account_joined_to_map(tmp_path: Path) -> None:
    header, rows = tables(tmp_path)["DimAccount.csv"]
    assert header == (
        "account_id",
        "account_name",
        "account_type",
        "normal_balance",
        "role",
        "statement",
        "line_id",
        "cf_class",
    )
    assert rows == [
        ("1000", "Cash", "ASSET", "DEBIT", "CASH", "BS", "CASH", "CASH"),
        (
            "1100",
            "Receivables",
            "ASSET",
            "DEBIT",
            "AR_CONTROL",
            "BS",
            "AR",
            "OPERATING_WC",
        ),
        (
            "2000",
            "Payables",
            "LIABILITY",
            "CREDIT",
            "AP_CONTROL",
            "BS",
            "AP",
            "OPERATING_WC",
        ),
        ("4000", "Sales", "REVENUE", "CREDIT", "", "PL", "REVENUE", ""),
        ("5000", "Rent", "EXPENSE", "DEBIT", "", "PL", "RENT", ""),
    ]


def test_fact_gl(tmp_path: Path) -> None:
    header, rows = tables(tmp_path)["FactGL.csv"]
    assert header == (
        "line_id",
        "je_id",
        "posting_date",
        "period",
        "account_id",
        "debit_cents",
        "credit_cents",
        "amount_cents",
    )
    assert len(rows) == 12
    assert [r[0] for r in rows[:5]] == ["JL-1", "JL-10", "JL-11", "JL-12", "JL-2"]
    assert rows[0] == (
        "JL-1",
        "JE-1",
        "2025-01-05",
        "2025-01",
        "1100",
        "10000",
        "0",
        "10000",
    )
    by_id = {r[0]: r for r in rows}
    assert by_id["JL-4"][5:] == ("0", "4000", "-4000")
    assert by_id["JL-5"][3] == "2025-02"
    assert sum(int(r[7]) for r in rows) == 0


def test_both_debit_and_credit_amount(tmp_path: Path) -> None:
    text = JOURNAL.replace("1100,10000,0", "1100,700,250")
    rows = tables(tmp_path, journal_lines=text)["FactGL.csv"][1]
    assert rows[0][5:] == ("700", "250", "450")


def test_budget_and_masters(tmp_path: Path) -> None:
    result = tables(tmp_path)
    assert result["FactBudget.csv"][1] == [
        ("B-1", "2025-01", "4000", "12000"),
        ("B-2", "2025-01", "5000", "8000"),
    ]
    assert result["DimCustomer.csv"][1] == [("C-1", "Atlas LLC"), ("C-2", "Birch LLC")]
    assert result["DimVendor.csv"][1] == [("V-1", "Cedar Co")]


OPEN_HEADER = (
    "invoice_id",
    "party_id",
    "invoice_date",
    "due_date",
    "amount_cents",
    "settled_cents",
    "open_cents",
)


def test_open_default_as_of_is_last_posting_date(tmp_path: Path) -> None:
    result = tables(tmp_path)
    assert result["FactAROpen.csv"][0] == OPEN_HEADER
    assert result["FactAROpen.csv"][1] == [
        ("INV-1", "C-1", "2025-01-05", "2025-02-04", "10000", "7000", "3000"),
        ("INV-2", "C-2", "2025-01-08", "2025-02-22", "2500", "0", "2500"),
    ]
    assert result["FactAPOpen.csv"][1] == [
        ("BILL-1", "V-1", "2025-01-10", "2025-02-09", "8000", "8000", "0"),
    ]


def test_open_as_of_month_end(tmp_path: Path) -> None:
    result = tables(tmp_path, date(2025, 1, 31))
    assert [r[5:] for r in result["FactAROpen.csv"][1]] == [
        ("4000", "6000"),
        ("0", "2500"),
    ]
    assert result["FactAPOpen.csv"][1][0][5:] == ("0", "8000")


def test_open_settlement_on_as_of_date_counts(tmp_path: Path) -> None:
    rows = tables(tmp_path, date(2025, 1, 20))["FactAROpen.csv"][1]
    assert rows[0][5:] == ("4000", "6000")
    rows = tables(tmp_path, date(2025, 1, 19))["FactAROpen.csv"][1]
    assert rows[0][5:] == ("0", "10000")


def test_open_skips_invoice_dated_after_as_of(tmp_path: Path) -> None:
    rows = tables(tmp_path, date(2025, 1, 7))["FactAROpen.csv"][1]
    assert [r[0] for r in rows] == ["INV-1"]
    assert rows[0][5:] == ("0", "10000")
    assert tables(tmp_path, date(2025, 1, 4))["FactAROpen.csv"][1] == []


def test_open_overpayment_and_early_receipt(tmp_path: Path) -> None:
    text = AR_RECEIPTS.replace(
        "R-2,C-1,INV-1,2025-02-10,3000", "R-2,C-1,INV-1,2024-12-01,7000"
    )
    rows = tables(tmp_path, ar_receipts=text)["FactAROpen.csv"][1]
    assert rows[0][5:] == ("11000", "-1000")


def test_open_credit_note(tmp_path: Path) -> None:
    text = AR_RECEIPTS.replace(
        "R-1,C-1,INV-1,2025-01-20,4000", "R-1,C-1,INV-1,2025-01-20,-500"
    )
    rows = tables(tmp_path, ar_receipts=text)["FactAROpen.csv"][1]
    assert rows[0][5:] == ("2500", "7500")


def test_open_without_subledger_files(tmp_path: Path) -> None:
    none = {
        k: None for k in ("ar_invoices", "ar_receipts", "ap_invoices", "ap_payments")
    }
    result = tables(tmp_path, **none)
    assert result["FactAROpen.csv"][1] == []
    assert result["FactAPOpen.csv"][1] == []
    assert len(result["FactGL.csv"][1]) == 12


def test_map_missing_chart_account(tmp_path: Path) -> None:
    source, map_path = make(tmp_path)
    rows = tuple(r for r in load_statement_map(map_path) if r.account_id != "5000")
    message = "statement map: no row for chart account '5000'"
    with pytest.raises(ValueError, match="^" + re.escape(message) + "$"):
        build_tables(load_inputs(source), rows)


def test_map_unknown_account(tmp_path: Path) -> None:
    source, _ = make(tmp_path)
    path = tmp_path / "m2.csv"
    path.write_text(MAP + "9999,PL,X,\n", encoding="utf-8")
    message = "statement map: account '9999' is not in the chart of accounts"
    with pytest.raises(ValueError, match="^" + re.escape(message) + "$"):
        build_tables(load_inputs(source), load_statement_map(path))


def test_no_journal_needs_as_of(tmp_path: Path) -> None:
    header = JOURNAL.splitlines()[0] + "\n"
    source, map_path = make(tmp_path, journal_lines=header)
    inputs = load_inputs(source)
    rows = load_statement_map(map_path)
    with pytest.raises(
        ValueError, match="^" + re.escape("no journal lines: give an as-of date") + "$"
    ):
        build_tables(inputs, rows)
    result = build_tables(inputs, rows, date(2025, 3, 1))
    assert result["FactGL.csv"][1] == []
    assert len(result["FactAROpen.csv"][1]) == 2


def test_written_files(tmp_path: Path) -> None:
    source, map_path = make(tmp_path)
    out = tmp_path / "out"
    counts = build_data(source, map_path, out)
    assert counts == {
        "DimAccount.csv": 5,
        "FactGL.csv": 12,
        "FactBudget.csv": 2,
        "DimCustomer.csv": 2,
        "DimVendor.csv": 1,
        "FactAROpen.csv": 2,
        "FactAPOpen.csv": 1,
    }
    assert sorted(p.name for p in out.iterdir()) == sorted((*FILE_NAMES, NAME))
    assert (out / NAME).read_text(encoding="utf-8") == TEXT
    for name in FILE_NAMES:
        data = (out / name).read_bytes()
        assert not data.startswith(b"\xef\xbb\xbf")
        assert b"\r" not in data
        assert data.endswith(b"\n")
    first = (out / "FactAROpen.csv").read_text(encoding="utf-8").splitlines()[1]
    assert first == "INV-1,C-1,2025-01-05,2025-02-04,10000,7000,3000"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["map.csv", "out", "src"]


def test_names_with_commas_quotes_and_unicode(tmp_path: Path) -> None:
    text = 'customer_id,customer_name\nC-1,"Smith, ""Jr"" é"\nC-2,B\n'
    source, map_path = make(tmp_path, customers=text)
    out = tmp_path / "out"
    build_data(source, map_path, out)
    assert read(out / "DimCustomer.csv")[1] == ["C-1", 'Smith, "Jr" é']


def test_existing_empty_folder_is_used(tmp_path: Path) -> None:
    source, map_path = make(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    build_data(source, map_path, out)
    assert len(list(out.iterdir())) == 8


def test_non_empty_folder_needs_force(tmp_path: Path) -> None:
    source, map_path = make(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    (out / "notes.txt").write_text("keep", encoding="utf-8")
    message = (
        f"output folder is not empty: {out} (use --force to replace "
        "the model files and a NOTICE.txt this tool wrote, "
        "other files are left alone)"
    )
    with pytest.raises(ValueError, match="^" + re.escape(message) + "$"):
        build_data(source, map_path, out)
    assert [p.name for p in out.iterdir()] == ["notes.txt"]


def test_force_overwrites_known_files_only(tmp_path: Path) -> None:
    source, map_path = make(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    (out / "notes.txt").write_text("keep", encoding="utf-8")
    (out / "FactGL.csv").write_text("old", encoding="utf-8")
    build_data(source, map_path, out, force=True)
    assert (out / "notes.txt").read_text(encoding="utf-8") == "keep"
    assert read(out / "FactGL.csv")[0][0] == "line_id"
    assert len(list(out.iterdir())) == 9


def test_output_path_is_a_file(tmp_path: Path) -> None:
    source, map_path = make(tmp_path)
    out = tmp_path / "out"
    out.write_text("x", encoding="utf-8")
    with pytest.raises(
        ValueError, match="^" + re.escape(f"output path is not a folder: {out}") + "$"
    ):
        build_data(source, map_path, out)


def test_output_parent_missing(tmp_path: Path) -> None:
    source, map_path = make(tmp_path)
    out = tmp_path / "a" / "out"
    message = f"output parent folder not found: {out}"
    with pytest.raises(ValueError, match="^" + re.escape(message) + "$"):
        build_data(source, map_path, out)


def test_bad_input_writes_nothing(tmp_path: Path) -> None:
    source, map_path = make(tmp_path, vendors="vendor_id\n")
    out = tmp_path / "out"
    with pytest.raises(
        ValueError,
        match="^"
        + re.escape("vendors.csv: missing required column 'vendor_name'")
        + "$",
    ):
        build_data(source, map_path, out)
    assert not out.exists()


def good_output(tmp_path: Path) -> tuple[dict[str, fb.Table], Path, dict[str, bytes]]:
    source, map_path = make(tmp_path)
    out = tmp_path / "out"
    build_data(source, map_path, out)
    before = {n: (out / n).read_bytes() for n in FILE_NAMES}
    later = tables(
        tmp_path / "x",
        date(2025, 1, 31),
        chart_of_accounts=CHART.replace("Cash", "Cash2"),
        journal_lines=JOURNAL.replace("10000", "10001"),
        budget_lines=BUDGET.replace("12000", "12001"),
        customers=CUSTOMERS.replace("Atlas", "Atlx"),
        vendors=VENDORS.replace("Cedar", "Cedx"),
    )
    return later, out, before


def fail_on_call(monkeypatch: pytest.MonkeyPatch, target: str, count: int) -> None:
    module, name = target.split(".")
    holder = {"fb": fb, "os": os}[module]
    real = getattr(holder, name)
    state = {"calls": 0}

    def wrapper(*args: object, **kwargs: object) -> object:
        state["calls"] += 1
        if state["calls"] == count:
            raise OSError(errno.ENOSPC, "No space left on device")
        return real(*args, **kwargs)

    monkeypatch.setattr(holder, name, wrapper)


def test_failure_while_writing_keeps_old_set(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    later, out, before = good_output(tmp_path)
    fail_on_call(monkeypatch, "fb._write_csv", 4)
    message = f"could not write {out}: No space left on device"
    with pytest.raises(ValueError, match="^" + re.escape(message) + "$"):
        write_tables(out, later, force=True)
    assert {n: (out / n).read_bytes() for n in FILE_NAMES} == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ["map.csv", "out", "src", "x"]
    assert len(list(out.iterdir())) == 8
    assert (out / NAME).read_text(encoding="utf-8") == TEXT


def test_failure_while_writing_new_folder_leaves_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    later, _, _ = good_output(tmp_path)
    target = tmp_path / "fresh"
    fail_on_call(monkeypatch, "fb._write_csv", 7)
    with pytest.raises(
        ValueError,
        match="^"
        + re.escape(f"could not write {target}: No space left on device")
        + "$",
    ):
        write_tables(target, later, force=False)
    assert not target.exists()
    assert not any(p.name.startswith(".fresh") for p in tmp_path.iterdir())


def test_failure_while_replacing_is_clean(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    later, out, before = good_output(tmp_path)
    fail_on_call(monkeypatch, "os.replace", 3)
    with pytest.raises(
        ValueError,
        match="^" + re.escape(f"could not write {out}: No space left on device") + "$",
    ):
        write_tables(out, later, force=True)
    after = {n: (out / n).read_bytes() for n in FILE_NAMES}
    changed = [n for n in FILE_NAMES if after[n] != before[n]]
    assert changed == ["DimAccount.csv", "FactGL.csv"]
    assert not any(p.name.startswith(".out") for p in tmp_path.iterdir())


def test_unwritable_parent(tmp_path: Path) -> None:
    later, _, _ = good_output(tmp_path)
    parent = tmp_path / "locked"
    parent.mkdir()
    os.chmod(parent, 0o555)
    out = parent / "out"
    try:
        message = f"could not write {out}: Permission denied"
        with pytest.raises(ValueError, match="^" + re.escape(message) + "$"):
            write_tables(out, later, force=False)
    finally:
        os.chmod(parent, 0o755)
    assert list(parent.iterdir()) == []


def test_source_and_map_are_unchanged(tmp_path: Path) -> None:
    source, map_path = make(tmp_path)
    before = {p.name: p.read_bytes() for p in source.iterdir()}
    build_data(source, map_path, tmp_path / "out")
    assert {p.name: p.read_bytes() for p in source.iterdir()} == before
    assert CUSTOMERS.encode() == before["customers.csv"]


def test_force_refuses_directory_named_like_a_model_file(tmp_path: Path) -> None:
    source, map_path = make(tmp_path)
    out = tmp_path / "out"
    build_data(source, map_path, out)
    before = {n: (out / n).read_bytes() for n in FILE_NAMES}
    (out / "DimVendor.csv").unlink()
    (out / "DimVendor.csv").mkdir()
    message = "output file is not a regular file: DimVendor.csv"
    with pytest.raises(ValueError, match="^" + re.escape(message) + "$"):
        build_data(source, map_path, out, force=True)
    after = {n: (out / n).read_bytes() for n in FILE_NAMES if n != "DimVendor.csv"}
    assert after == {n: b for n, b in before.items() if n != "DimVendor.csv"}
    assert sorted(p.name for p in tmp_path.iterdir()) == ["map.csv", "out", "src"]


def test_force_refuses_symlink_named_like_a_model_file(tmp_path: Path) -> None:
    source, map_path = make(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    target = tmp_path / "elsewhere.csv"
    target.write_text("keep", encoding="utf-8")
    (out / "FactGL.csv").symlink_to(target)
    message = "output file is not a regular file: FactGL.csv"
    with pytest.raises(ValueError, match="^" + re.escape(message) + "$"):
        build_data(source, map_path, out, force=True)
    assert target.read_text(encoding="utf-8") == "keep"


def test_output_symlink_to_folder_is_refused(tmp_path: Path) -> None:
    source, map_path = make(tmp_path)
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "out"
    link.symlink_to(real)
    message = f"output path is a symbolic link: {link}"
    with pytest.raises(ValueError, match="^" + re.escape(message) + "$"):
        build_data(source, map_path, link)
    assert list(real.iterdir()) == []


def test_output_dangling_symlink_is_refused(tmp_path: Path) -> None:
    source, map_path = make(tmp_path)
    link = tmp_path / "out"
    link.symlink_to(tmp_path / "nowhere")
    message = f"output path is a symbolic link: {link}"
    with pytest.raises(ValueError, match="^" + re.escape(message) + "$"):
        build_data(source, map_path, link)
    assert not (tmp_path / "nowhere").exists()


def test_notice_has_license_and_disclaimer(tmp_path: Path) -> None:
    source, map_path = make(tmp_path)
    out = tmp_path / "out"
    build_data(source, map_path, out)
    text = (out / NAME).read_text(encoding="utf-8")
    assert NAME == "NOTICE.txt"
    assert text.startswith("All rights reserved by Mehmet Tuzunkan.")
    assert "https://www.linkedin.com/in/mstuzunkan" in text
    assert (
        "Decision support only. Not legal, tax, accounting or assurance advice." in text
    )
    assert LICENSE_LINE in text and DISCLAIMER in text
    assert text.endswith("\n") and "\r" not in text


def test_force_replaces_a_notice_the_tool_wrote_before(tmp_path: Path) -> None:
    source, map_path = make(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    old = "All rights reserved by Mehmet Tuzunkan. An older text.\n"
    (out / NAME).write_text(old, encoding="utf-8")
    build_data(source, map_path, out, force=True)
    assert (out / NAME).read_text(encoding="utf-8") == TEXT
    build_data(source, map_path, out, force=True)
    assert (out / NAME).read_text(encoding="utf-8") == TEXT


def test_notice_that_is_a_folder_is_refused(tmp_path: Path) -> None:
    source, map_path = make(tmp_path)
    out = tmp_path / "out"
    (out / NAME).mkdir(parents=True)
    with pytest.raises(
        ValueError,
        match="^" + re.escape("output file is not a regular file: NOTICE.txt") + "$",
    ):
        build_data(source, map_path, out, force=True)
    assert [p.name for p in out.iterdir()] == [NAME]


def foreign_message(out: Path) -> str:
    return (
        f"NOTICE.txt in {out} was not written by this tool "
        "(--force does not replace it, move or delete it first)"
    )


@pytest.mark.parametrize(
    "mine", ["mine", "", "all rights reserved by Mehmet Tuzunkan.", "All rights"]
)
def test_a_foreign_notice_is_never_replaced(tmp_path: Path, mine: str) -> None:
    source, map_path = make(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    (out / NAME).write_text(mine, encoding="utf-8")
    (out / "FactGL.csv").write_text("old", encoding="utf-8")
    message = (
        f"output folder is not empty: {out} (use --force to replace "
        "the model files and a NOTICE.txt this tool wrote, "
        "other files are left alone)"
    )
    with pytest.raises(ValueError, match="^" + re.escape(message) + "$"):
        build_data(source, map_path, out)
    with pytest.raises(ValueError, match="^" + re.escape(foreign_message(out)) + "$"):
        build_data(source, map_path, out, force=True)
    assert (out / NAME).read_text(encoding="utf-8") == mine
    assert (out / "FactGL.csv").read_text(encoding="utf-8") == "old"
    assert sorted(p.name for p in out.iterdir()) == ["FactGL.csv", NAME]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["map.csv", "out", "src"]


def test_a_notice_that_cannot_be_read_is_not_replaced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, map_path = make(tmp_path)
    out = tmp_path / "out"
    build_data(source, map_path, out)

    def failing(path: Path) -> BinaryIO:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(fb, "open_regular", failing)
    with pytest.raises(ValueError, match="^" + re.escape(foreign_message(out)) + "$"):
        build_data(source, map_path, out, force=True)
    assert (out / NAME).read_text(encoding="utf-8") == TEXT


@pytest.mark.parametrize("dangling", [False, True])
def test_a_linked_notice_is_refused_with_force(tmp_path: Path, dangling: bool) -> None:
    source, map_path = make(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    target = tmp_path / "target.txt"
    if not dangling:
        target.write_text(TEXT + "kept\n", encoding="utf-8")
    (out / NAME).symlink_to(target)
    with pytest.raises(
        ValueError,
        match="^" + re.escape("output file is not a regular file: NOTICE.txt") + "$",
    ):
        build_data(source, map_path, out, force=True)
    assert [p.name for p in out.iterdir()] == [NAME]
    assert (out / NAME).is_symlink()
    if dangling:
        assert not target.exists()
    else:
        assert target.read_text(encoding="utf-8") == TEXT + "kept\n"
    assert not any(p.name.startswith(".out") for p in tmp_path.iterdir())


def test_output_folder_cannot_be_the_source_folder(tmp_path: Path) -> None:
    source, map_path = make(tmp_path)
    before = sorted(p.name for p in source.iterdir())
    with pytest.raises(
        ValueError,
        match="^" + re.escape(f"output folder is the source folder: {source}") + "$",
    ):
        build_data(source, map_path, source, force=True)
    assert sorted(p.name for p in source.iterdir()) == before
