import calendar
import csv
import json
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import pytest
from synthbiz.generate import Params, generate
from synthbiz.io import write_dataset

from finkit.cli import main

ROOT = Path(__file__).resolve().parent.parent
MAPPING = ROOT / "mapping"
SEEDS = (42, 101, 102)


def read(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


@pytest.fixture(scope="module", params=SEEDS)
def model(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> tuple[Path, dict[str, list[list[str]]]]:
    seed = request.param
    root = tmp_path_factory.mktemp("mirror")
    source = root / "source"
    source.mkdir()
    write_dataset(
        generate(Params(seed=seed, months=12, budget_and_cash_flow=True)), source
    )
    out = root / "out"
    args = ["build-data", str(source), "--map", str(MAPPING / "statement_map.csv")]
    args += [
        "--layout",
        str(MAPPING / "layout.csv"),
        "--bridge",
        str(MAPPING / "bridge.csv"),
    ]
    assert main([*args, "--out", str(out)]) == 0
    path = ROOT / "tests" / "golden" / f"seed-{seed}.json"
    files = json.loads(path.read_text(encoding="utf-8"))["files"]
    return out, {name: table["rows"] for name, table in files.items()}


def month_end(period: str) -> date:
    year, month = int(period[:4]), int(period[5:])
    return date(year, month, calendar.monthrange(year, month)[1])


def test_statement_amount_walk_on_the_model_files_equals_the_reference(
    model: tuple[Path, dict[str, list[list[str]]]],
) -> None:
    folder, golden = model
    accounts = {r["account_id"]: r for r in read(folder / "DimAccount.csv")}
    statement = {
        r["line_id"]: r["statement"] for r in read(folder / "DimStatementLine.csv")
    }
    leaves = defaultdict(list)
    for r in read(folder / "BridgeLeaf.csv"):
        leaves[r["line_id"]].append((r["leaf_id"], int(r["factor"])))
    posted = []
    for r in read(folder / "FactGL.csv"):
        a = accounts[r["account_id"]]
        sign = 1 if a["normal_balance"] == "DEBIT" else -1
        posted.append(
            (
                a["line_id"],
                date.fromisoformat(r["posting_date"]),
                r["period"],
                sign * int(r["amount_cents"]),
            )
        )
    checked = 0
    for _, line, _, period, wanted in golden["statements.csv"]:
        total = 0
        for leaf, factor in leaves[line]:
            if statement[line] == "BS":
                part = sum(
                    v for ln, d, _, v in posted if ln == leaf and d <= month_end(period)
                )
            else:
                part = sum(v for ln, _, p, v in posted if ln == leaf and p == period)
            total += factor * part
        assert total == int(wanted), (line, period)
        checked += 1
    assert checked == len(golden["statements.csv"]) > 100


def test_budget_walk_on_the_model_files_equals_the_reference(
    model: tuple[Path, dict[str, list[list[str]]]],
) -> None:
    folder, golden = model
    line_of = {r["account_id"]: r["line_id"] for r in read(folder / "DimAccount.csv")}
    leaves = defaultdict(list)
    for r in read(folder / "BridgeLeaf.csv"):
        leaves[r["line_id"]].append((r["leaf_id"], int(r["factor"])))
    budget = [
        (line_of[r["account_id"]], r["period"], int(r["amount_cents"]))
        for r in read(folder / "FactBudget.csv")
    ]
    checked = 0
    for period, line, _, _, wanted, *_ in golden["budget_vs_actual.csv"]:
        total = 0
        for leaf, factor in leaves[line]:
            total += factor * sum(
                v for ln, p, v in budget if ln == leaf and p == period
            )
        assert total == int(wanted), (line, period)
        checked += 1
    assert checked == 84
    assert any(int(r[4]) != 0 for r in golden["budget_vs_actual.csv"])


def test_cash_flow_net_change_on_the_model_files_equals_the_reference(
    model: tuple[Path, dict[str, list[list[str]]]],
) -> None:
    folder, golden = model
    accounts = {r["account_id"]: r for r in read(folder / "DimAccount.csv")}
    sections = {"NON_CASH", "OPERATING_WC", "INVESTING", "FINANCING"}
    change: dict[str, int] = defaultdict(int)
    for r in read(folder / "FactGL.csv"):
        a = accounts[r["account_id"]]
        income = a["account_type"] in ("REVENUE", "EXPENSE")
        balance = a["account_type"] in ("ASSET", "LIABILITY", "EQUITY")
        if income or (balance and a["statement"] == "BS" and a["cf_class"] in sections):
            change[r["period"]] -= int(r["amount_cents"])
    assert len(golden["cash_flow.csv"]) == 12
    for row in golden["cash_flow.csv"]:
        assert change[row[0]] == int(row[6]), row[0]


def test_aging_conditions_on_the_model_files_equal_the_reference(
    model: tuple[Path, dict[str, list[list[str]]]],
) -> None:
    folder, golden = model
    as_of = max(
        date.fromisoformat(r["posting_date"]) for r in read(folder / "FactGL.csv")
    )
    for table, name in (("FactAROpen", "aging_ar.csv"), ("FactAPOpen", "aging_ap.csv")):
        totals = [0] * 5
        for r in read(folder / f"{table}.csv"):
            due = date.fromisoformat(r["due_date"])
            cond = [
                due >= as_of,
                as_of - timedelta(days=30) <= due < as_of,
                as_of - timedelta(days=60) <= due < as_of - timedelta(days=30),
                as_of - timedelta(days=90) <= due < as_of - timedelta(days=60),
                due < as_of - timedelta(days=90),
            ]
            assert sum(cond) == 1
            totals[cond.index(True)] += int(r["open_cents"])
        total_row = next(r for r in golden[name] if r[0] == "TOTAL")
        assert [str(x) for x in totals] == total_row[2:7]
        assert any(totals)
