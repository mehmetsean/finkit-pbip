import csv
import errno
import json
import re
from pathlib import Path

import pytest

import finkit.build as fb
from finkit.build import build_data
from finkit.cli import main
from finkit.refout import REFERENCE_FILES
from helpers import BUDGET, LAYOUT_EDGES, LAYOUT_LINES, MAP, write_source


def setup(tmp_path: Path) -> list[str]:
    source = write_source(tmp_path / "src")
    (tmp_path / "map.csv").write_text(MAP, encoding="utf-8")
    with (tmp_path / "layout.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["line_id", "statement", "label", "order"])
        w.writerows((x.line_id, x.statement, x.label, x.order) for x in LAYOUT_LINES)
    with (tmp_path / "bridge.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["parent_id", "child_id", "sign"])
        w.writerows((x.parent_id, x.child_id, x.sign) for x in LAYOUT_EDGES)
    return [
        "reference",
        str(source),
        "--map",
        str(tmp_path / "map.csv"),
        "--layout",
        str(tmp_path / "layout.csv"),
        "--bridge",
        str(tmp_path / "bridge.csv"),
    ]


EMPTY = {
    "ar_invoices": "invoice_id,customer_id,invoice_date,due_date,amount_cents\n",
    "ar_receipts": "receipt_id,invoice_id,receipt_date,amount_cents\n",
    "ap_invoices": "invoice_id,vendor_id,invoice_date,due_date,amount_cents\n",
    "ap_payments": "payment_id,invoice_id,payment_date,amount_cents\n",
}


def lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()


def test_reference_prints_one_line_per_identity(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = setup(tmp_path)
    out = tmp_path / "out"
    assert main([*args, "--out", str(out)]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "PASS: journal entries balance: 6 entries",
        "PASS: assets equal liabilities plus equity plus current earnings: 2 periods",
        "PASS: layout totals equal the account type totals: lines checked: 1",
        "PASS: cash flow equals the change in cash: 2 periods",
        "PASS: aging buckets equal open receivables: aging buckets and subledger are 5500",
        "PASS: aging buckets equal open payables: aging buckets and subledger are 0",
        "PASS: open receivables equal the control account: subledger and control account are 5500",
        "PASS: open payables equal the control account: subledger and control account are 0",
        f"reference: wrote 8 files to {out}",
        "Decision support only. Not legal, tax, accounting or assurance advice. No guarantee of compliance or that the statements are correct for your business. Statements are an analysis of your ledger, not audited, reviewed or compiled financial statements.",
    ]
    assert sorted(p.name for p in out.iterdir()) == sorted(
        [*REFERENCE_FILES, "NOTICE.txt"]
    )


def test_output_files_by_hand(tmp_path: Path) -> None:
    args = setup(tmp_path)
    out = tmp_path / "out"
    assert main([*args, "--out", str(out)]) == 0
    assert lines(out / "cash_flow.csv") == [
        "period,net_income_cents,non_cash_cents,operating_wc_cents,investing_cents,financing_cents,net_change_cents",
        "2025-01,4500,0,-500,0,0,4000",
        "2025-02,0,0,-5000,0,0,-5000",
    ]
    header = "scope,party_id,current_cents,d1_30_cents,d31_60_cents,d61_90_cents,over_90_cents,total_cents"
    assert lines(out / "aging_ar.csv") == [
        header,
        "PARTY,C-1,0,3000,0,0,0,3000",
        "PARTY,C-2,2500,0,0,0,0,2500",
        "TOTAL,,2500,3000,0,0,0,5500",
    ]
    assert lines(out / "aging_ap.csv") == [header, "TOTAL,,0,0,0,0,0,0"]
    statements = lines(out / "statements.csv")
    assert statements[:4] == [
        "statement,line_id,label,period,amount_cents",
        "PL,REVENUE,Revenue,2025-01,12500",
        "PL,REVENUE,Revenue,2025-02,0",
        "PL,RENT,Rent,2025-01,8000",
    ]
    assert "BS,TOTAL_ASSETS,Total assets,2025-02,4500" in statements
    assert len(statements) == 1 + 9 * 2
    assert lines(out / "budget_vs_actual.csv")[:3] == [
        "period,line_id,label,actual_cents,budget_cents,variance_cents,variance_bp",
        "2025-01,REVENUE,Revenue,12500,12000,500,417",
        "2025-01,RENT,Rent,8000,8000,0,0",
    ]
    assert "2025-02,REVENUE,Revenue,0,0,0," in lines(out / "budget_vs_actual.csv")
    assert lines(out / "identities.csv")[:2] == [
        "name,status,detail",
        "journal entries balance,PASS,6 entries",
    ]


def test_as_of_option(tmp_path: Path) -> None:
    args = setup(tmp_path)
    out = tmp_path / "out"
    assert main([*args, "--out", str(out), "--as-of", "2025-01-31"]) == 0
    assert lines(out / "aging_ar.csv")[-1] == "TOTAL,,8500,0,0,0,0,8500"
    assert main([*args, "--out", str(out), "--as-of", "2025-03-10", "--force"]) == 0
    assert lines(out / "aging_ar.csv")[-1] == "TOTAL,,0,2500,3000,0,0,5500"


def test_failed_identity_returns_one_and_still_writes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = setup(tmp_path)
    journal = tmp_path / "src" / "journal_lines.csv"
    text = journal.read_text(encoding="utf-8").replace(
        "JL-1,JE-1,2025-01-05,2025-01,1100,10000",
        "JL-1,JE-1,2025-01-05,2025-01,1100,10500",
    )
    journal.write_text(text, encoding="utf-8")
    out = tmp_path / "out"
    assert main([*args, "--out", str(out)]) == 1
    printed = capsys.readouterr().out.splitlines()
    assert "FAIL: journal entries balance: 'JE-1' off by 500" in printed
    assert "journal entries balance,FAIL,'JE-1' off by 500" in lines(
        out / "identities.csv"
    )


def test_error_line(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    args = setup(tmp_path)
    (tmp_path / "layout.csv").unlink()
    assert main([*args, "--out", str(tmp_path / "out")]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "Error: layout.csv: required file not found\n"
    assert not (tmp_path / "out").exists()


def test_layout_error_names_the_lines(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = setup(tmp_path)
    with (tmp_path / "bridge.csv").open("a", encoding="utf-8") as f:
        f.write("RENT,NET_INCOME,1\n")
    assert main([*args, "--out", str(tmp_path / "out")]) == 1
    err = capsys.readouterr().err
    assert err == "Error: layout: line 'RENT' has map accounts and also children\n"


def test_cycle_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    args = setup(tmp_path)
    with (tmp_path / "bridge.csv").open("a", encoding="utf-8") as f:
        f.write("CURRENT_EARNINGS,TOTAL_LE,1\n")
    assert main([*args, "--out", str(tmp_path / "out")]) == 1
    err = capsys.readouterr().err
    assert (
        err
        == "Error: layout: cycle: 'CURRENT_EARNINGS' -> 'TOTAL_LE' -> 'CURRENT_EARNINGS'\n"
    )


def test_no_overwrite_without_force(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = setup(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    (out / "note.txt").write_text("keep", encoding="utf-8")
    assert main([*args, "--out", str(out)]) == 1
    assert "Error: output folder is not empty" in capsys.readouterr().err
    assert main([*args, "--out", str(out), "--force"]) == 0
    assert (out / "note.txt").read_text(encoding="utf-8") == "keep"
    assert (out / "statements.csv").exists()


def test_output_must_not_be_a_symlink(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = setup(tmp_path)
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real)
    assert main([*args, "--out", str(link), "--force"]) == 1
    assert capsys.readouterr().err == f"Error: output path is a symbolic link: {link}\n"
    assert list(real.iterdir()) == []


@pytest.mark.parametrize("missing", ["--map", "--layout", "--bridge", "--out"])
def test_required_options(tmp_path: Path, missing: str) -> None:
    args = setup(tmp_path) + ["--out", str(tmp_path / "out")]
    at = args.index(missing)
    del args[at : at + 2]
    with pytest.raises(SystemExit, match="^" + re.escape("2") + "$"):
        main(args)


def test_empty_journal_needs_an_as_of_date(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = setup(tmp_path)
    journal = tmp_path / "src" / "journal_lines.csv"
    journal.write_text(
        "line_id,je_id,posting_date,account_id,debit_cents,credit_cents\n",
        encoding="utf-8",
    )
    for name, header in EMPTY.items():
        (tmp_path / "src" / f"{name}.csv").write_text(header, encoding="utf-8")
    assert main([*args, "--out", str(tmp_path / "out")]) == 1
    assert capsys.readouterr().err == "Error: no journal lines: give an as-of date\n"
    assert main([*args, "--out", str(tmp_path / "out"), "--as-of", "2025-01-31"]) == 0


def test_layout_without_total_lines_prints_skip(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = setup(tmp_path)
    for name in ("layout.csv", "bridge.csv"):
        path = tmp_path / name
        text = path.read_text(encoding="utf-8")
        text = text.replace("TOTAL_ASSETS", "ASSET_SUM").replace("TOTAL_LE", "LE_SUM")
        path.write_text(text, encoding="utf-8")
    out = tmp_path / "out"
    assert main([*args, "--out", str(out)]) == 0
    skip = (
        "SKIP: layout totals equal the account type totals: "
        "none of the four total lines is in the layout"
    )
    printed = capsys.readouterr().out.splitlines()
    assert skip in printed
    assert len([x for x in printed if x.startswith("PASS: ")]) == 7
    assert (
        "layout totals equal the account type totals,SKIP,"
        "none of the four total lines is in the layout"
    ) in lines(out / "identities.csv")


def test_empty_journal_with_as_of_skips_and_exits_zero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = setup(tmp_path)
    journal = tmp_path / "src" / "journal_lines.csv"
    journal.write_text(
        "line_id,je_id,posting_date,account_id,debit_cents,credit_cents\n",
        encoding="utf-8",
    )
    for name, header in EMPTY.items():
        (tmp_path / "src" / f"{name}.csv").write_text(header, encoding="utf-8")
    out = tmp_path / "out"
    assert main([*args, "--out", str(out), "--as-of", "2025-01-31"]) == 0
    printed = capsys.readouterr().out.splitlines()
    assert printed[:2] == [
        "SKIP: journal entries balance: no journal lines",
        "SKIP: assets equal liabilities plus equity plus current earnings: no periods",
    ]
    assert len([x for x in printed if x.startswith("SKIP: ")]) == 8
    assert [x for x in printed if x.startswith(("PASS", "FAIL"))] == []
    rows = lines(out / "identities.csv")
    assert len(rows) == 9
    assert all(",SKIP," in row for row in rows[1:])


def test_skip_does_not_hide_a_failure(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = setup(tmp_path)
    assert main([*args, "--out", str(tmp_path / "out"), "--as-of", "2025-01-01"]) == 0
    skips = [x for x in capsys.readouterr().out.splitlines() if x.startswith("SKIP")]
    assert len(skips) == 4
    journal = tmp_path / "src" / "journal_lines.csv"
    text = journal.read_text(encoding="utf-8")
    journal.write_text(text.replace(",1100,10000,0", ",1100,10500,0"), encoding="utf-8")
    out = tmp_path / "out2"
    assert main([*args, "--out", str(out), "--as-of", "2025-01-01"]) == 1
    printed = capsys.readouterr().out
    assert "FAIL: journal entries balance" in printed
    assert "SKIP: aging buckets equal open receivables" in printed


def test_column_map_option(tmp_path: Path) -> None:
    args = setup(tmp_path)
    plain_out = tmp_path / "plain"
    assert main([*args, "--out", str(plain_out)]) == 0
    journal = tmp_path / "src" / "journal_lines.csv"
    text = journal.read_text(encoding="utf-8")
    first, rest = text.split("\n", 1)
    first = first.replace("debit_cents", "Debit").replace("credit_cents", "Credit")
    journal.write_text(first + "\n" + rest, encoding="utf-8")
    cmap = tmp_path / "cm.json"
    cmap.write_text(
        json.dumps(
            {"journal_lines": {"debit_cents": "Debit", "credit_cents": "Credit"}}
        )
    )
    assert main([*args, "--out", str(tmp_path / "bad")]) == 1
    mapped = tmp_path / "mapped"
    assert main([*args, "--column-map", str(cmap), "--out", str(mapped)]) == 0
    for name in REFERENCE_FILES:
        assert (mapped / name).read_bytes() == (plain_out / name).read_bytes()


def test_bad_column_map_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = setup(tmp_path)
    cmap = tmp_path / "cm.json"
    cmap.write_text("[]")
    assert main([*args, "--column-map", str(cmap), "--out", str(tmp_path / "o")]) == 1
    assert capsys.readouterr().err == "Error: cm.json: top level must be an object\n"
    assert not (tmp_path / "o").exists()


def test_budget_only_period_is_listed_in_budget_against_actual(
    tmp_path: Path,
) -> None:
    args = setup(tmp_path)
    budget = tmp_path / "src" / "budget_lines.csv"
    budget.write_text(BUDGET + "B-3,2025-03,4000,500\n", encoding="utf-8")
    out = tmp_path / "out"
    assert main([*args, "--out", str(out)]) == 0
    rows = lines(out / "budget_vs_actual.csv")
    assert "2025-03,REVENUE,Revenue,0,500,-500,-10000" in rows
    assert "2025-03,RENT,Rent,0,0,0," in rows
    assert "2025-03,NET_INCOME,Net income,0,500,-500,-10000" in rows
    assert len(rows) == 1 + 3 * 3
    assert not any("2025-03" in x for x in lines(out / "statements.csv"))
    assert not any("2025-03" in x for x in lines(out / "cash_flow.csv"))


def test_reference_keeps_build_data_files_in_the_same_folder(
    tmp_path: Path,
) -> None:
    args = setup(tmp_path)
    out = tmp_path / "out"
    source = tmp_path / "src"
    build_data(source, tmp_path / "map.csv", out)
    built = {p.name: p.read_bytes() for p in out.iterdir()}
    assert len(built) == 8
    assert main([*args, "--out", str(out)]) == 1
    assert main([*args, "--out", str(out), "--force"]) == 0
    for name, data in built.items():
        assert (out / name).read_bytes() == data
    assert len(list(out.iterdir())) == 15
    assert not any(p.name.startswith(".out") for p in tmp_path.iterdir())


def test_failed_write_keeps_the_old_reference_and_build_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    args = setup(tmp_path)
    out = tmp_path / "out"
    build_data(tmp_path / "src", tmp_path / "map.csv", out)
    assert main([*args, "--out", str(out), "--force"]) == 0
    before = {p.name: p.read_bytes() for p in out.iterdir()}
    journal = tmp_path / "src" / "journal_lines.csv"
    text = journal.read_text(encoding="utf-8")
    journal.write_text(text.replace(",1000,4000,0", ",1000,4400,0"), encoding="utf-8")
    real = fb._write_csv
    calls = {"count": 0}

    def fail_third(path: Path, table: fb.Table) -> None:
        calls["count"] += 1
        if calls["count"] == 3:
            raise OSError(errno.ENOSPC, "No space left on device")
        real(path, table)

    monkeypatch.setattr(fb, "_write_csv", fail_third)
    assert main([*args, "--out", str(out), "--force"]) == 1
    assert calls["count"] == 3
    assert {p.name: p.read_bytes() for p in out.iterdir()} == before
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "bridge.csv",
        "layout.csv",
        "map.csv",
        "out",
        "src",
    ]
