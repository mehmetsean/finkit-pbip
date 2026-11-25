import csv
from pathlib import Path

import pytest
from synthbiz.generate import Params, generate
from synthbiz.io import write_dataset

from finkit.cli import main

ROOT = Path(__file__).resolve().parent.parent
MAPPING = ROOT / "mapping"
SEEDS = (42, 101, 102)
MONTHS = 12


def read(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def statement_values(out: Path) -> dict[tuple[str, str], int]:
    return {
        (r["line_id"], r["period"]): int(r["amount_cents"])
        for r in read(out / "statements.csv")
    }


def raw_by_period(source: Path, key: str) -> dict[str, dict[str, int]]:
    chart = {r["account_id"]: r[key] for r in read(source / "chart_of_accounts.csv")}
    result: dict[str, dict[str, int]] = {}
    for row in read(source / "journal_lines.csv"):
        period = row["posting_date"][:7]
        group = result.setdefault(period, {})
        name = chart[row["account_id"]]
        cents = int(row["debit_cents"]) - int(row["credit_cents"])
        group[name] = group.get(name, 0) + cents
    return result


def journal_periods(source: Path) -> list[str]:
    return sorted(raw_by_period(source, "account_type"))


@pytest.fixture(scope="module", params=SEEDS)
def sample(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> tuple[Path, Path, int]:
    root = tmp_path_factory.mktemp("synthbiz")
    dataset = generate(
        Params(seed=request.param, months=MONTHS, budget_and_cash_flow=True)
    )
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


def test_periods_come_from_the_data(sample: tuple[Path, Path, int]) -> None:
    source, out, _ = sample
    periods = journal_periods(source)
    assert len(periods) == MONTHS
    assert [r["period"] for r in read(out / "cash_flow.csv")] == periods


def test_every_period_equals_the_raw_ledger_sums(
    sample: tuple[Path, Path, int],
) -> None:
    source, out, _ = sample
    by_type = raw_by_period(source, "account_type")
    values = statement_values(out)
    periods = journal_periods(source)
    running = dict.fromkeys(("ASSET", "LIABILITY", "EQUITY", "REVENUE", "EXPENSE"), 0)
    checked = 0
    for period in periods:
        month = by_type[period]
        for kind in running:
            running[kind] += month.get(kind, 0)
        earnings = -(running["REVENUE"] + running["EXPENSE"])
        assert values["TOTAL_ASSETS", period] == running["ASSET"]
        assert values["TOTAL_LIABILITIES", period] == -running["LIABILITY"]
        assert values["CURRENT_EARNINGS", period] == earnings
        assert values["TOTAL_EQUITY", period] == -running["EQUITY"] + earnings
        assert values["TOTAL_LIABILITIES_AND_EQUITY", period] == running["ASSET"]
        assert values["REVENUE", period] == -month.get("REVENUE", 0)
        income = -(month.get("REVENUE", 0) + month.get("EXPENSE", 0))
        assert values["NET_INCOME", period] == income
        checked += 1
    assert checked == len(periods) > 0
    assert running["ASSET"] > 0


def test_cash_flow_equals_the_raw_cash_movement_in_every_period(
    sample: tuple[Path, Path, int],
) -> None:
    source, out, _ = sample
    by_role = raw_by_period(source, "role")
    by_type = raw_by_period(source, "account_type")
    flow = read(out / "cash_flow.csv")
    assert len(flow) == len(journal_periods(source)) > 0
    for row in flow:
        period = row["period"]
        assert int(row["net_change_cents"]) == by_role[period].get("CASH", 0)
        month = by_type[period]
        income = -(month.get("REVENUE", 0) + month.get("EXPENSE", 0))
        assert int(row["net_income_cents"]) == income
    assert sum(int(r["investing_cents"]) for r in flow) != 0
    assert sum(int(r["financing_cents"]) for r in flow) != 0
    assert sum(int(r["non_cash_cents"]) for r in flow) != 0
    cash_end = statement_values(out)["CASH", flow[-1]["period"]]
    assert sum(int(r["net_change_cents"]) for r in flow) == cash_end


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


def raw_budget(source: Path) -> dict[tuple[str, str], int]:
    lines = {r["account_id"]: r["line_id"] for r in read(MAPPING / "statement_map.csv")}
    result: dict[tuple[str, str], int] = {}
    for row in read(source / "budget_lines.csv"):
        key = (row["period"], lines[row["account_id"]])
        result[key] = result.get(key, 0) + int(row["amount_cents"])
    return result


def test_budget_rows_cover_every_period_and_pl_line(
    sample: tuple[Path, Path, int],
) -> None:
    source, out, _ = sample
    rows = read(out / "budget_vs_actual.csv")
    pl_lines = [r for r in read(MAPPING / "layout.csv") if r["statement"] == "PL"]
    periods = {p for p, _ in raw_budget(source)} | set(journal_periods(source))
    assert len(pl_lines) > 0
    assert len(periods) >= MONTHS
    assert len(rows) == len(periods) * len(pl_lines)
    assert any(int(r["variance_cents"]) != 0 for r in rows)
    assert all(
        int(r["actual_cents"]) - int(r["budget_cents"]) == int(r["variance_cents"])
        for r in rows
    )


def test_budget_equals_the_raw_budget_sums_with_the_actual_sign(
    sample: tuple[Path, Path, int],
) -> None:
    source, out, _ = sample
    rows = read(out / "budget_vs_actual.csv")
    planned = raw_budget(source)
    leaves = ("REVENUE", "COST_OF_GOODS", "OPERATING_EXPENSE", "DEPRECIATION")
    checked = 0
    for row in rows:
        if row["line_id"] not in leaves:
            continue
        budget = int(row["budget_cents"])
        assert budget == planned.get((row["period"], row["line_id"]), 0)
        assert budget >= 0
        assert int(row["actual_cents"]) >= 0
        checked += 1
    assert checked == len(leaves) * len({r["period"] for r in rows})
    assert sum(int(r["actual_cents"]) for r in rows if r["line_id"] == "REVENUE") > 0
    assert sum(int(r["budget_cents"]) for r in rows if r["line_id"] == "REVENUE") > 0
