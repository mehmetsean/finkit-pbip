import json
import re
from pathlib import Path

import pytest

from finkit.cli import main
from helpers import AR_INVOICES, MAP, write_source


def setup(tmp_path: Path) -> tuple[Path, Path]:
    source = write_source(tmp_path / "src")
    map_path = tmp_path / "map.csv"
    map_path.write_text(MAP, encoding="utf-8")
    return source, map_path


def test_build_data_prints_counts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source, map_path = setup(tmp_path)
    out = tmp_path / "out"
    code = main(["build-data", str(source), "--map", str(map_path), "--out", str(out)])
    assert code == 0
    assert capsys.readouterr().out.splitlines() == [
        "DimAccount.csv: 5 rows",
        "FactGL.csv: 12 rows",
        "FactBudget.csv: 2 rows",
        "DimCustomer.csv: 2 rows",
        "DimVendor.csv: 1 rows",
        "FactAROpen.csv: 2 rows",
        "FactAPOpen.csv: 1 rows",
        f"build-data: wrote 8 files to {out}",
        "Decision support only. Not legal, tax, accounting or assurance advice. No guarantee of compliance or that the statements are correct for your business. Statements are an analysis of your ledger, not audited, reviewed or compiled financial statements.",
    ]


def test_as_of_option(tmp_path: Path) -> None:
    source, map_path = setup(tmp_path)
    out = tmp_path / "out"
    args = ["build-data", str(source), "--map", str(map_path), "--out", str(out)]
    assert main([*args, "--as-of", "2025-01-07"]) == 0
    lines = (out / "FactAROpen.csv").read_text(encoding="utf-8").splitlines()
    assert lines[1:] == ["INV-1,C-1,2025-01-05,2025-02-04,10000,0,10000"]


def test_bad_as_of_is_a_usage_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source, map_path = setup(tmp_path)
    args = ["build-data", str(source), "--map", str(map_path), "--out", "o"]
    with pytest.raises(SystemExit, match="^" + re.escape("2") + "$") as stop:
        main([*args, "--as-of", "2025-02-30"])
    assert stop.value.code == 2
    assert "not a date in the form YYYY-MM-DD" in capsys.readouterr().err


def test_missing_map_option_is_a_usage_error(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="^" + re.escape("2") + "$") as stop:
        main(["build-data", str(tmp_path), "--out", "o"])
    assert stop.value.code == 2


def test_error_line_and_exit_code(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source, map_path = setup(tmp_path)
    (source / "customers.csv").write_text("customer_id\n", encoding="utf-8")
    args = ["build-data", str(source), "--map", str(map_path), "--out"]
    code = main([*args, str(tmp_path / "out")])
    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    assert captured.err == (
        "Error: customers.csv: missing required column 'customer_name'\n"
    )
    assert not (tmp_path / "out").exists()


def test_error_text_is_plain(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source, map_path = setup(tmp_path)
    out = tmp_path / "a\x1b[2Jb"
    out.write_text("x", encoding="utf-8")
    args = ["build-data", str(source), "--map", str(map_path), "--out", str(out)]
    assert main(args) == 1
    err = capsys.readouterr().err
    assert "\x1b" not in err
    assert err == f"Error: output path is not a folder: {tmp_path}/a\\x1b[2Jb\n"


def test_non_empty_output_and_force(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source, map_path = setup(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    (out / "x.txt").write_text("x", encoding="utf-8")
    args = ["build-data", str(source), "--map", str(map_path), "--out", str(out)]
    assert main(args) == 1
    assert "Error: output folder is not empty" in capsys.readouterr().err
    assert main([*args, "--force"]) == 0


def test_column_map_option(tmp_path: Path) -> None:
    source, map_path = setup(tmp_path)
    text = AR_INVOICES.replace("amount_cents", "Total")
    (source / "ar_invoices.csv").write_text(text, encoding="utf-8")
    cmap = tmp_path / "cm.json"
    cmap.write_text(json.dumps({"ar_invoices": {"amount_cents": "Total"}}))
    out = tmp_path / "out"
    args = ["build-data", str(source), "--map", str(map_path), "--out", str(out)]
    assert main([*args, "--column-map", str(cmap)]) == 0
    assert main([*args, "--force"]) == 1


def test_bad_column_map_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source, map_path = setup(tmp_path)
    cmap = tmp_path / "cm.json"
    cmap.write_text("[]")
    args = ["build-data", str(source), "--map", str(map_path), "--out", "o"]
    assert main([*args, "--column-map", str(cmap)]) == 1
    assert capsys.readouterr().err == "Error: cm.json: top level must be an object\n"
