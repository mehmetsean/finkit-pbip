import json
from pathlib import Path

import pytest

from finkit.cli import main
from finkit.refout import REFERENCE_FILES
from test_cli_reference import lines, setup

IDENTITIES = json.loads(
    (Path(__file__).parent / "golden" / "seed-42.json").read_text(encoding="utf-8")
)["files"]["identities.csv"]["rows"]


def run(args: list[str], out: Path, engine: str) -> int:
    return main([*args, "--out", str(out), "--engine", engine])


def test_both_engines_write_the_same_files_and_lines(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = setup(tmp_path)
    assert run(args, tmp_path / "py", "python") == 0
    python_lines = capsys.readouterr().out.splitlines()
    assert run(args, tmp_path / "sql", "sql") == 0
    sql_lines = capsys.readouterr().out.splitlines()
    assert [x.replace("/sql", "/py") for x in sql_lines] == python_lines
    assert len(python_lines) == len(IDENTITIES) + 1 > 1
    for name in REFERENCE_FILES:
        assert (tmp_path / "sql" / name).read_bytes() == (
            tmp_path / "py" / name
        ).read_bytes()


def test_the_sql_engine_matches_the_hand_derived_values(tmp_path: Path) -> None:
    args = setup(tmp_path)
    out = tmp_path / "out"
    assert run(args, out, "sql") == 0
    assert lines(out / "cash_flow.csv")[1:] == [
        "2025-01,4500,0,-500,0,0,4000",
        "2025-02,0,0,-5000,0,0,-5000",
    ]
    assert lines(out / "aging_ar.csv")[1:] == [
        "PARTY,C-1,0,3000,0,0,0,3000",
        "PARTY,C-2,2500,0,0,0,0,2500",
        "TOTAL,,2500,3000,0,0,0,5500",
    ]
    assert lines(out / "budget_vs_actual.csv")[1:3] == [
        "2025-01,REVENUE,Revenue,12500,12000,500,417",
        "2025-01,RENT,Rent,8000,8000,0,0",
    ]
    assert "BS,TOTAL_ASSETS,Total assets,2025-02,4500" in lines(out / "statements.csv")


def test_the_sql_engine_returns_one_on_a_failed_identity(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = setup(tmp_path)
    journal = tmp_path / "src" / "journal_lines.csv"
    text = journal.read_text(encoding="utf-8").replace(
        "JL-1,JE-1,2025-01-05,2025-01,1100,10000",
        "JL-1,JE-1,2025-01-05,2025-01,1100,10500",
    )
    journal.write_text(text, encoding="utf-8")
    assert run(args, tmp_path / "out", "sql") == 1
    assert "FAIL: journal entries balance: 'JE-1' off by 500" in capsys.readouterr().out


def test_the_sql_engine_reports_an_unmapped_account(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = setup(tmp_path)
    map_path = tmp_path / "map.csv"
    text = map_path.read_text(encoding="utf-8")
    map_path.write_text(text.replace("5000,PL,RENT,\n", ""), encoding="utf-8")
    assert run(args, tmp_path / "out", "sql") == 1
    assert capsys.readouterr().err == (
        "Error: statement map: no row for chart account '5000'\n"
    )


def test_the_sql_engine_needs_an_as_of_date_for_an_empty_journal(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = setup(tmp_path)
    journal = tmp_path / "src" / "journal_lines.csv"
    journal.write_text(
        journal.read_text(encoding="utf-8").split("\n")[0] + "\n", encoding="utf-8"
    )
    assert run(args, tmp_path / "out", "sql") == 1
    assert capsys.readouterr().err == "Error: no journal lines: give an as-of date\n"


def test_an_unknown_engine_is_refused(tmp_path: Path) -> None:
    args = setup(tmp_path)
    with pytest.raises(SystemExit) as stop:
        run(args, tmp_path / "out", "excel")
    assert stop.value.code == 2
    assert not (tmp_path / "out").exists()
