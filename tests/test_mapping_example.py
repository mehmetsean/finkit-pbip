import csv
import re
from pathlib import Path

import pytest

from finkit.cli import main

ROOT = Path(__file__).resolve().parent.parent
GUIDE = (ROOT / "docs" / "mapping.md").read_text(encoding="utf-8")
BLOCK = re.compile(r"```example (\S+)\n(.*?)```", re.DOTALL)


def example_files() -> dict[str, str]:
    return {name: text for name, text in BLOCK.findall(GUIDE)}


def write_example(folder: Path) -> Path:
    source = folder / "src"
    source.mkdir()
    for name, text in example_files().items():
        in_source = name in ("chart_of_accounts.csv", "journal_lines.csv")
        target = (source if in_source else folder) / name
        target.write_text(text, encoding="utf-8", newline="\n")
    return source


def args(folder: Path, command: str, out: str) -> list[str]:
    return [
        command,
        str(folder / "src"),
        "--map",
        str(folder / "map.csv"),
        "--column-map",
        str(folder / "cm.json"),
        "--layout",
        str(folder / "layout.csv"),
        "--bridge",
        str(folder / "bridge.csv"),
        "--out",
        str(folder / out),
    ]


def read(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_the_guide_holds_all_the_example_files() -> None:
    assert sorted(example_files()) == [
        "bridge.csv",
        "chart_of_accounts.csv",
        "cm.json",
        "expected_statements.csv",
        "journal_lines.csv",
        "layout.csv",
        "map.csv",
    ]


def test_the_example_builds_and_the_reference_matches_the_guide(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_example(tmp_path)
    assert main(args(tmp_path, "build-data", "model-data")) == 0
    assert len(read(tmp_path / "model-data" / "FactGL.csv")) == 10
    assert main(args(tmp_path, "reference", "reference-out")) == 0
    out = capsys.readouterr().out
    assert out.count("PASS: ") == 4
    assert out.count("SKIP: ") == 4
    assert "FAIL" not in out
    got = (tmp_path / "reference-out" / "statements.csv").read_text(encoding="utf-8")
    assert got == example_files()["expected_statements.csv"]


def test_the_example_numbers_equal_hand_derived_sums(tmp_path: Path) -> None:
    write_example(tmp_path)
    assert main(args(tmp_path, "reference", "ref")) == 0
    rows = read(tmp_path / "ref" / "statements.csv")
    got = {(r["line_id"], r["period"]): int(r["amount_cents"]) for r in rows}
    assert len(got) == 18
    assert got[("NET_INCOME", "2025-01")] == 50000 - 20000
    assert got[("CASH", "2025-01")] == 100000 - 20000
    assert got[("CASH", "2025-02")] == 100000 - 20000 + 30000
    assert got[("ACCOUNTS_RECEIVABLE", "2025-02")] == 50000 - 30000 + 40000
    assert got[("TOTAL_ASSETS", "2025-02")] == 110000 + 60000
    assert got[("TOTAL_EQUITY", "2025-02")] == 100000 + 30000 + 40000
    assert got[("TOTAL_ASSETS", "2025-02")] == got[("TOTAL_EQUITY", "2025-02")]
    flow = read(tmp_path / "ref" / "cash_flow.csv")
    assert [int(r["net_change_cents"]) for r in flow] == [80000, 30000]


def test_a_decimal_amount_is_an_error_naming_file_line_and_column(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = write_example(tmp_path)
    path = source / "journal_lines.csv"
    text = path.read_text(encoding="utf-8")
    path.write_text(
        text.replace("1,JE1,2025-01-02,1000,100000,", "1,JE1,2025-01-02,1000,1000.50,"),
        encoding="utf-8",
    )
    assert main(args(tmp_path, "build-data", "out")) == 1
    err = capsys.readouterr().err
    assert err.startswith("Error: journal_lines.csv: line 2: column Debit:")
    assert not (tmp_path / "out").exists()


def test_a_journal_account_missing_from_the_chart_is_an_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = write_example(tmp_path)
    path = source / "journal_lines.csv"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace(",6100,20000,", ",6999,20000,"), encoding="utf-8")
    assert main(args(tmp_path, "build-data", "out")) == 1
    err = capsys.readouterr().err
    assert err == (
        "Error: journal_lines.csv: line 6: column Account No: "
        "account not found: '6999'\n"
    )


def test_a_chart_account_without_a_map_row_is_an_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_example(tmp_path)
    path = tmp_path / "map.csv"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("6100,PL,OPERATING_EXPENSE,\n", ""), encoding="utf-8")
    assert main(args(tmp_path, "build-data", "out")) == 1
    err = capsys.readouterr().err
    assert "6100" in err
    assert err.startswith("Error: ")
