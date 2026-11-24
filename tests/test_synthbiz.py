import csv
import json
from importlib.metadata import version
from pathlib import Path

import pytest
from synthbiz.generate import Params, generate
from synthbiz.io import write_dataset

from finkit.cli import main
from finkit.io import load_inputs

SHIPPED_MAP = Path(__file__).resolve().parent.parent / "mapping" / "statement_map.csv"
OUTPUT_FILES = {
    "DimAccount.csv": "chart_of_accounts",
    "FactGL.csv": "journal_lines",
    "FactBudget.csv": "budget_lines",
    "DimCustomer.csv": "customers",
    "DimVendor.csv": "vendors",
    "FactAROpen.csv": "ar_invoices",
    "FactAPOpen.csv": "ap_invoices",
}


def read(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


@pytest.fixture(scope="module")
def sample(
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[Path, Path, dict[str, int]]:
    root = tmp_path_factory.mktemp("synthbiz")
    params = Params(seed=42, months=12, budget_and_cash_flow=True)
    dataset = generate(params)
    source = root / "source"
    source.mkdir()
    write_dataset(dataset, source)
    out = root / "out"
    code = main(
        ["build-data", str(source), "--map", str(SHIPPED_MAP), "--out", str(out)]
    )
    assert code == 0
    lengths = {name: len(dataset.tables[table]) for name, table in OUTPUT_FILES.items()}
    return source, out, lengths


def test_pinned_generator_version() -> None:
    assert version("synthbiz") == "0.3.0"


def test_manifest_says_seed_42_with_budget(
    sample: tuple[Path, Path, dict[str, int]],
) -> None:
    source, _, _ = sample
    manifest = json.loads((source / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["parameters"]["seed"] == 42
    assert manifest["parameters"]["months"] == 12
    assert manifest["parameters"]["budget_and_cash_flow"] is True


def test_row_counts_equal_generator_table_lengths(
    sample: tuple[Path, Path, dict[str, int]],
) -> None:
    _, out, lengths = sample
    for name, expected in lengths.items():
        assert expected > 0
        assert len(read(out / name)) == expected


def test_loader_reads_every_generated_row(
    sample: tuple[Path, Path, dict[str, int]],
) -> None:
    source, _, lengths = sample
    inputs = load_inputs(source)
    assert len(inputs.journal_lines) == lengths["FactGL.csv"]
    assert len(inputs.accounts) == lengths["DimAccount.csv"] == 16
    assert len(inputs.ap_payments) == len(read(source / "ap_payments.csv"))
    assert len(inputs.ar_receipts) == len(read(source / "ar_receipts.csv"))


def role_balance(source: Path, role: str) -> int:
    accounts = {
        r["account_id"]
        for r in read(source / "chart_of_accounts.csv")
        if r["role"] == role
    }
    assert len(accounts) == 1
    total = 0
    for row in read(source / "journal_lines.csv"):
        if row["account_id"] in accounts:
            total += int(row["debit_cents"]) - int(row["credit_cents"])
    return total


def test_open_ar_equals_control_account_balance(
    sample: tuple[Path, Path, dict[str, int]],
) -> None:
    source, out, _ = sample
    open_total = sum(int(r["open_cents"]) for r in read(out / "FactAROpen.csv"))
    assert open_total == role_balance(source, "AR_CONTROL")
    assert open_total > 0


def test_open_ap_equals_control_account_balance(
    sample: tuple[Path, Path, dict[str, int]],
) -> None:
    source, out, _ = sample
    open_total = sum(int(r["open_cents"]) for r in read(out / "FactAPOpen.csv"))
    assert open_total == -role_balance(source, "AP_CONTROL")
    assert open_total > 0


def test_general_ledger_balances(sample: tuple[Path, Path, dict[str, int]]) -> None:
    _, out, _ = sample
    rows = read(out / "FactGL.csv")
    assert sum(int(r["amount_cents"]) for r in rows) == 0
    assert all(r["period"] == r["posting_date"][:7] for r in rows)


def test_shipped_map_matches_account_roles(
    sample: tuple[Path, Path, dict[str, int]],
) -> None:
    _, out, _ = sample
    by_role = {r["role"]: r for r in read(out / "DimAccount.csv") if r["role"]}
    assert len(by_role) == 8
    expected = {
        "CASH": ("BS", "CASH"),
        "AR_CONTROL": ("BS", "OPERATING_WC"),
        "AP_CONTROL": ("BS", "OPERATING_WC"),
        "FIXED_ASSET": ("BS", "INVESTING"),
        "ACCUM_DEPRECIATION": ("BS", "NON_CASH"),
        "LOAN": ("BS", "FINANCING"),
        "EQUITY_CONTRIBUTION": ("BS", "FINANCING"),
        "DEPRECIATION": ("PL", ""),
    }
    for role, (statement, cf_class) in expected.items():
        assert (by_role[role]["statement"], by_role[role]["cf_class"]) == (
            statement,
            cf_class,
        )
