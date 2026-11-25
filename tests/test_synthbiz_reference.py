import csv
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
def sample(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> tuple[Path, Path, int]:
    root = tmp_path_factory.mktemp("synthbiz")
    dataset = generate(Params(seed=request.param, months=12, budget_and_cash_flow=True))
    source = root / "source"
    source.mkdir()
    write_dataset(dataset, source)
    out = root / "out"
    code = main(
        [
            "reference",
            str(source),
            "--map",
            str(MAPPING / "statement_map.csv"),
            "--layout",
            str(MAPPING / "layout.csv"),
            "--bridge",
            str(MAPPING / "bridge.csv"),
            "--out",
            str(out),
        ]
    )
    return source, out, code


def test_every_identity_holds(sample: tuple[Path, Path, int]) -> None:
    _, out, code = sample
    rows = read(out / "identities.csv")
    assert len(rows) == 8
    assert [r["name"] for r in rows if r["status"] != "PASS"] == []
    assert code == 0


def test_totals_equal_raw_ledger_sums(sample: tuple[Path, Path, int]) -> None:
    source, out, _ = sample
    types = {
        r["account_id"]: r["account_type"]
        for r in read(source / "chart_of_accounts.csv")
    }
    sums = dict.fromkeys(types.values(), 0)
    for row in read(source / "journal_lines.csv"):
        sums[types[row["account_id"]]] += int(row["debit_cents"]) - int(
            row["credit_cents"]
        )
    last = {}
    for row in read(out / "statements.csv"):
        last[row["line_id"]] = int(row["amount_cents"])
    assert sums["ASSET"] > 0
    assert last["TOTAL_ASSETS"] == sums["ASSET"]
    assert last["TOTAL_LIABILITIES"] == -sums["LIABILITY"]
    assert last["CURRENT_EARNINGS"] == -(sums["REVENUE"] + sums["EXPENSE"])
    assert last["TOTAL_LIABILITIES_AND_EQUITY"] == last["TOTAL_ASSETS"]


def test_twelve_periods_and_cash_flow_rows(sample: tuple[Path, Path, int]) -> None:
    _, out, _ = sample
    flow = read(out / "cash_flow.csv")
    assert len(flow) == 12
    assert sum(int(r["investing_cents"]) for r in flow) != 0
    assert sum(int(r["financing_cents"]) for r in flow) != 0
    assert sum(int(r["non_cash_cents"]) for r in flow) != 0
    cash = {}
    for row in read(out / "statements.csv"):
        if row["line_id"] == "CASH":
            cash[row["period"]] = int(row["amount_cents"])
    total = sum(int(r["net_change_cents"]) for r in flow)
    assert total == cash[max(cash)]


def test_aging_totals_match_the_control_accounts(
    sample: tuple[Path, Path, int],
) -> None:
    source, out, _ = sample
    roles = {r["account_id"]: r["role"] for r in read(source / "chart_of_accounts.csv")}
    control = {"AR_CONTROL": 0, "AP_CONTROL": 0}
    for row in read(source / "journal_lines.csv"):
        role = roles[row["account_id"]]
        if role in control:
            control[role] += int(row["debit_cents"]) - int(row["credit_cents"])
    ar = read(out / "aging_ar.csv")[-1]
    ap = read(out / "aging_ap.csv")[-1]
    assert ar["scope"] == ap["scope"] == "TOTAL"
    assert int(ar["total_cents"]) == control["AR_CONTROL"] > 0
    assert int(ap["total_cents"]) == -control["AP_CONTROL"] > 0


def test_budget_rows_have_variances(sample: tuple[Path, Path, int]) -> None:
    _, out, _ = sample
    rows = read(out / "budget_vs_actual.csv")
    assert len(rows) == 12 * 7
    assert any(int(r["variance_cents"]) != 0 for r in rows)
    assert all(
        int(r["actual_cents"]) - int(r["budget_cents"]) == int(r["variance_cents"])
        for r in rows
    )


def test_budget_uses_the_natural_sign(sample: tuple[Path, Path, int]) -> None:
    _, out, _ = sample
    rows = read(out / "budget_vs_actual.csv")
    for line_id in ("REVENUE", "COST_OF_GOODS", "OPERATING_EXPENSE"):
        mine = [r for r in rows if r["line_id"] == line_id]
        assert all(int(r["budget_cents"]) >= 0 for r in mine)
        budget = sum(int(r["budget_cents"]) for r in mine)
        actual = sum(int(r["actual_cents"]) for r in mine)
        assert actual > 0
        assert actual / 2 < budget < actual * 2
