import json
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st
from synthbiz.generate import Params, generate
from synthbiz.io import write_dataset

from finkit.localcheck import run_json, run_local
from helpers import FILES, MAP

ROOT = Path(__file__).resolve().parent.parent
LAYOUT = (ROOT / "mapping" / "layout.csv").read_text(encoding="utf-8")
BRIDGE = (ROOT / "mapping" / "bridge.csv").read_text(encoding="utf-8")
SHIPPED_MAP = (ROOT / "mapping" / "statement_map.csv").read_text(encoding="utf-8")
TABLE_NAMES = tuple(n.removesuffix(".csv") for n in FILES)


def golden(seed: int) -> dict[str, dict[str, list[list[str]]]]:
    path = ROOT / "tests" / "golden" / f"seed-{seed}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    files: dict[str, dict[str, list[list[str]]]] = data["files"]
    return files


def synthbiz_files(seed: int, folder: Path) -> dict[str, str]:
    write_dataset(
        generate(Params(seed=seed, months=12, budget_and_cash_flow=True)), folder
    )
    return {
        p.stem: p.read_text(encoding="utf-8")
        for p in sorted(folder.glob("*.csv"))
        if p.stem in TABLE_NAMES
    }


def small_run(
    files: dict[str, str] | None = None, column_map: str = ""
) -> dict[str, object]:
    chosen = files or {k.removesuffix(".csv"): v for k, v in FILES.items()}
    text = run_local(chosen, column_map, MAP, LAYOUT_SMALL, BRIDGE_SMALL)
    result: dict[str, object] = json.loads(text)
    return result


LAYOUT_SMALL = """line_id,statement,label,order
REVENUE,PL,Revenue,10
RENT,PL,Rent,20
NET_INCOME,PL,Net income,30
CASH,BS,Cash,10
AR,BS,Receivables,20
TOTAL_ASSETS,BS,Total assets,30
AP,BS,Payables,40
CURRENT_EARNINGS,BS,Current earnings,50
TOTAL_LE,BS,Total liabilities and equity,60
"""

BRIDGE_SMALL = """parent_id,child_id,sign
NET_INCOME,REVENUE,1
NET_INCOME,RENT,-1
TOTAL_ASSETS,CASH,1
TOTAL_ASSETS,AR,1
CURRENT_EARNINGS,NET_INCOME,1
TOTAL_LE,AP,1
TOTAL_LE,CURRENT_EARNINGS,1
"""


@pytest.mark.parametrize("seed", [42, 101])
def test_the_local_run_equals_the_golden_file(seed: int, tmp_path: Path) -> None:
    files = synthbiz_files(seed, tmp_path)
    result = json.loads(run_local(files, "", SHIPPED_MAP, LAYOUT, BRIDGE))
    expected = golden(seed)
    assert result["ok"] is True
    assert result["error"] == ""
    assert len(result["statements"]) > 100
    assert result["statements"] == expected["statements.csv"]["rows"]
    assert result["cash_flow"] == [
        [r[0], r[6]] for r in expected["cash_flow.csv"]["rows"]
    ]
    assert result["identities"] == expected["identities.csv"]["rows"]
    assert result["failed"] == 0
    assert result["as_of"] == expected["as_of.csv"]["rows"][0][0]


def test_a_renamed_column_is_read_through_the_column_map() -> None:
    files = {k.removesuffix(".csv"): v for k, v in FILES.items()}
    plain = small_run(files)
    files["journal_lines"] = files["journal_lines"].replace("debit_cents", "Debit", 1)
    broken = small_run(files)
    assert broken["ok"] is False
    assert broken["error"] == (
        "journal_lines.csv: missing required column 'debit_cents'"
    )
    mapped = small_run(files, '{"journal_lines": {"debit_cents": "Debit"}}')
    assert mapped["ok"] is True
    assert mapped["statements"] == plain["statements"]
    assert len(mapped["statements"]) > 0  # type: ignore[arg-type]


def test_a_missing_required_file_is_a_clean_error() -> None:
    files = {k.removesuffix(".csv"): v for k, v in FILES.items()}
    del files["journal_lines"]
    result = small_run(files)
    assert result["ok"] is False
    assert result["error"] == "journal_lines.csv: required file not found"
    assert result["statements"] == []


def test_an_account_without_a_map_row_is_reported() -> None:
    files = {k.removesuffix(".csv"): v for k, v in FILES.items()}
    text = run_local(
        files, "", MAP.replace("5000,PL,RENT,\n", ""), LAYOUT_SMALL, BRIDGE_SMALL
    )
    result = json.loads(text)
    assert result["ok"] is False
    assert result["error"] == "statement map: no row for chart account '5000'"


def test_a_bad_column_map_is_a_clean_error() -> None:
    result = small_run(column_map="{not json")
    assert result["ok"] is False
    assert str(result["error"]).startswith("column map: ")


def test_an_unbalanced_journal_runs_and_counts_the_failure() -> None:
    files = {k.removesuffix(".csv"): v for k, v in FILES.items()}
    files["journal_lines"] = files["journal_lines"].replace(
        "JL-2,JE-1,2025-01-05,2025-01,4000,0,10000",
        "JL-2,JE-1,2025-01-05,2025-01,4000,0,9000",
    )
    result = small_run(files)
    assert result["ok"] is True
    assert result["failed"] >= 1
    statuses = {row[0]: row[1] for row in result["identities"]}  # type: ignore[attr-defined]
    assert statuses["journal entries balance"] == "FAIL"


def test_the_small_run_has_hand_derived_numbers() -> None:
    result = small_run()
    rows = {(r[1], r[3]): r[4] for r in result["statements"]}  # type: ignore[attr-defined]
    assert rows[("REVENUE", "2025-01")] == "12500"
    assert rows[("RENT", "2025-01")] == "8000"
    assert rows[("NET_INCOME", "2025-01")] == "4500"


@given(
    st.dictionaries(st.sampled_from(TABLE_NAMES), st.text(max_size=200), max_size=4),
    st.text(max_size=100),
)
def test_a_run_never_raises_on_random_text(files: dict[str, str], cmap: str) -> None:
    result = json.loads(run_local(files, cmap, MAP, LAYOUT_SMALL, BRIDGE_SMALL))
    assert result["ok"] in (True, False)
    assert isinstance(result["error"], str)


def payload(**change: object) -> str:
    data: dict[str, object] = {
        "files": {k.removesuffix(".csv"): v for k, v in FILES.items()},
        "column_map": "",
        "map": MAP,
        "layout": LAYOUT_SMALL,
        "bridge": BRIDGE_SMALL,
    }
    data.update(change)
    return json.dumps(data)


def test_the_json_request_gives_the_same_answer() -> None:
    result = json.loads(run_json(payload()))
    assert result == small_run()
    assert result["ok"] is True


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ("{nope", "the request is not valid JSON"),
        ("[1]", "the request is not an object"),
        (payload(files=[1]), "the request has the wrong shape"),
        (payload(files={"journal_lines": 5}), "the request has the wrong shape"),
        (payload(map=None), "the request has the wrong shape"),
        (payload(bridge=3), "the request has the wrong shape"),
    ],
)
def test_a_bad_json_request_is_a_clean_error(text: str, error: str) -> None:
    result = json.loads(run_json(text))
    assert result["ok"] is False
    assert result["error"] == error


def test_files_over_the_text_limit_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("finkit.localcheck.MAX_TEXT", 100)
    result = small_run()
    assert result["ok"] is False
    assert result["error"] == "the files are larger than 100 characters"


@pytest.mark.parametrize(
    "name", ["../../evil", "a/b", "", "map", "journal_lines.csv", "x" * 200]
)
def test_a_table_name_that_is_not_a_known_table_is_refused(
    name: str, tmp_path: Path
) -> None:
    files = {k.removesuffix(".csv"): v for k, v in FILES.items()}
    files[name] = "x"
    result = small_run(files)
    assert result["ok"] is False
    assert (
        result["error"]
        == f"unknown table name {ascii(name if len(name) <= 80 else name[:76] + ' ...')}"
    )
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("table", ["journal_lines", "chart_of_accounts"])
def test_a_lone_surrogate_is_a_clean_message(table: str) -> None:
    files = {k.removesuffix(".csv"): v for k, v in FILES.items()}
    files[table] = files[table] + "\ud800"
    result = small_run(files)
    assert result["ok"] is False
    assert result["error"] == "text is not valid UTF-8"
    payload_text = json.dumps(
        {
            "files": files,
            "column_map": "",
            "map": MAP,
            "layout": LAYOUT_SMALL,
            "bridge": BRIDGE_SMALL,
        }
    )
    assert json.loads(run_json(payload_text))["error"] == "text is not valid UTF-8"


def test_a_line_with_a_debit_and_a_credit_and_empty_cells_are_accepted() -> None:
    files = {k.removesuffix(".csv"): v for k, v in FILES.items()}
    files["journal_lines"] = (
        files["journal_lines"]
        .replace(
            "JL-1,JE-1,2025-01-05,2025-01,1100,10000,0",
            "JL-1,JE-1,2025-01-05,2025-01,1100,10000,500",
        )
        .replace(
            "JL-3,JE-2,2025-01-20,2025-01,1000,4000,0",
            "JL-3,JE-2,2025-01-20,2025-01,1000,4000,",
        )
    )
    result = small_run(files)
    assert result["ok"] is True
    statuses = {row[0]: row[1] for row in result["identities"]}  # type: ignore[attr-defined]
    assert statuses["journal entries balance"] == "FAIL"


def test_a_period_that_disagrees_with_the_posting_date_is_not_checked() -> None:
    files = {k.removesuffix(".csv"): v for k, v in FILES.items()}
    plain = small_run(files)
    files["journal_lines"] = files["journal_lines"].replace(
        "JL-1,JE-1,2025-01-05,2025-01,", "JL-1,JE-1,2025-01-05,2031-12,"
    )
    assert small_run(files) == plain
