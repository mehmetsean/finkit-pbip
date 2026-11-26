import re
from collections import Counter
from pathlib import Path

import pytest

from finkit.io import load_statement_map
from finkit.model import MapRow
from helpers import MAP

SHIPPED = Path(__file__).resolve().parent.parent / "mapping" / "statement_map.csv"


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "statement_map.csv"
    path.write_text(text, encoding="utf-8", newline="")
    return path


def fail(tmp_path: Path, text: str, message: str) -> None:
    with pytest.raises(ValueError, match="^" + re.escape(message) + "$"):
        load_statement_map(write(tmp_path, text))


def test_fixture_map(tmp_path: Path) -> None:
    rows = load_statement_map(write(tmp_path, MAP))
    assert len(rows) == 5
    assert rows[0] == MapRow("1000", "BS", "CASH", "CASH")
    assert rows[3] == MapRow("4000", "PL", "REVENUE", "")


def test_shipped_map() -> None:
    rows = load_statement_map(SHIPPED)
    assert [r.account_id for r in rows] == sorted(r.account_id for r in rows)
    assert len(rows) == 16
    assert Counter(r.statement for r in rows) == {"BS": 9, "PL": 7}
    assert Counter(r.cf_class for r in rows if r.statement == "BS") == {
        "OPERATING_WC": 3,
        "FINANCING": 3,
        "CASH": 1,
        "INVESTING": 1,
        "NON_CASH": 1,
    }


def test_extra_column_ignored(tmp_path: Path) -> None:
    text = "account_id,note,statement,line_id,cf_class\n4000,hi,PL,REVENUE,\n"
    assert load_statement_map(write(tmp_path, text))[0].line_id == "REVENUE"


def test_unknown_statement(tmp_path: Path) -> None:
    text = MAP.replace("4000,PL", "4000,IS")
    message = "statement_map.csv: line 5: column statement: not an allowed value: 'IS'"
    fail(tmp_path, text, message)


def test_unknown_cf_class(tmp_path: Path) -> None:
    text = MAP.replace("CASH,CASH", "CASH,BANK")
    message = "statement_map.csv: line 2: column cf_class: not an allowed value: 'BANK'"
    fail(tmp_path, text, message)


def test_bs_row_without_cf_class(tmp_path: Path) -> None:
    text = MAP.replace("1100,BS,AR,OPERATING_WC", "1100,BS,AR,")
    message = "statement_map.csv: line 3: column cf_class: a BS row needs a cf_class"
    fail(tmp_path, text, message)


def test_pl_row_with_cf_class(tmp_path: Path) -> None:
    text = MAP.replace("5000,PL,RENT,", "5000,PL,RENT,NON_CASH")
    message = (
        "statement_map.csv: line 6: column cf_class: "
        "a PL row must have an empty cf_class"
    )
    fail(tmp_path, text, message)


def test_duplicate_account(tmp_path: Path) -> None:
    text = MAP + "1000,BS,CASH,CASH\n"
    message = (
        "statement_map.csv: line 7: column account_id: "
        "duplicate value '1000', first seen on line 2"
    )
    fail(tmp_path, text, message)


def test_empty_line_id(tmp_path: Path) -> None:
    text = MAP.replace("4000,PL,REVENUE,", "4000,PL,,")
    fail(tmp_path, text, "statement_map.csv: line 5: column line_id: empty id")


def test_missing_column(tmp_path: Path) -> None:
    text = MAP.replace("cf_class", "cf")
    fail(tmp_path, text, "statement_map.csv: missing required column 'cf_class'")


def test_empty_file(tmp_path: Path) -> None:
    fail(tmp_path, "", "statement_map.csv: file is empty")


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(
        ValueError,
        match="^" + re.escape("statement_map.csv: required file not found") + "$",
    ):
        load_statement_map(tmp_path / "statement_map.csv")


def test_directory(tmp_path: Path) -> None:
    (tmp_path / "statement_map.csv").mkdir()
    message = "statement_map.csv: not a regular file"
    with pytest.raises(ValueError, match="^" + re.escape(message) + "$"):
        load_statement_map(tmp_path / "statement_map.csv")


def test_symlink(tmp_path: Path) -> None:
    real = write(tmp_path, MAP)
    link = tmp_path / "link.csv"
    link.symlink_to(real)
    message = "link.csv: is a symbolic link, not read"
    with pytest.raises(ValueError, match="^" + re.escape(message) + "$"):
        load_statement_map(link)


def test_error_after_a_multi_line_id_names_the_right_line(tmp_path: Path) -> None:
    text = 'account_id,statement,line_id,cf_class\n"1\n0",PL,REVENUE,\n2000,BS,AP,\n'
    fail(
        tmp_path,
        text,
        "statement_map.csv: line 4: column cf_class: a BS row needs a cf_class",
    )
