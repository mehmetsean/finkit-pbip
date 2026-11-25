import csv
import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest
from synthbiz.generate import Params, generate
from synthbiz.io import write_dataset

ROOT = Path(__file__).resolve().parent.parent


def load_script() -> ModuleType:
    path = ROOT / "scripts" / "make_golden.py"
    spec = importlib.util.spec_from_file_location("make_golden", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


GOLDEN = load_script()


@pytest.fixture(scope="module", params=GOLDEN.SEEDS)
def runs(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> tuple[int, dict[str, object], dict[str, object]]:
    seed = request.param
    python = GOLDEN.run_seed(seed, tmp_path_factory.mktemp("python"), "python")
    sql = GOLDEN.run_seed(seed, tmp_path_factory.mktemp("sql"), "sql")
    return seed, python, sql


def test_the_seeds_are_the_three_from_the_spec() -> None:
    assert GOLDEN.SEEDS == (42, 101, 102)
    assert GOLDEN.MONTHS == 12


def test_every_golden_file_exists_and_is_small() -> None:
    for seed in GOLDEN.SEEDS:
        path = GOLDEN.golden_path(seed)
        assert path.parent == ROOT / "tests" / "golden"
        assert 0 < len(path.read_text(encoding="utf-8").splitlines()) < 800


def test_the_python_reference_equals_the_golden_file(
    runs: tuple[int, dict[str, object], dict[str, object]],
) -> None:
    seed, python, _ = runs
    golden = json.loads(GOLDEN.golden_path(seed).read_text(encoding="utf-8"))
    assert python == golden
    with (ROOT / "mapping" / "layout.csv").open(newline="", encoding="utf-8") as f:
        layout_lines = len(list(csv.DictReader(f)))
    assert layout_lines > 0
    rows = golden["files"]["statements.csv"]["rows"]
    assert len(rows) == layout_lines * GOLDEN.MONTHS


def test_the_sql_reference_equals_the_golden_file(
    runs: tuple[int, dict[str, object], dict[str, object]],
) -> None:
    seed, _, sql = runs
    golden = json.loads(GOLDEN.golden_path(seed).read_text(encoding="utf-8"))
    assert sql == golden


def test_the_script_writes_the_committed_text(
    runs: tuple[int, dict[str, object], dict[str, object]],
) -> None:
    seed, python, _ = runs
    committed = GOLDEN.golden_path(seed).read_text(encoding="utf-8")
    assert GOLDEN.to_text(python) == committed


def test_the_golden_numbers_match_the_raw_ledger(
    runs: tuple[int, dict[str, object], dict[str, object]],
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    seed, python, _ = runs
    files = python["files"]
    assert isinstance(files, dict)
    rows = files["statements.csv"]["rows"]
    source = tmp_path_factory.mktemp("raw")
    write_dataset(
        generate(Params(seed=seed, months=GOLDEN.MONTHS, budget_and_cash_flow=True)),
        source,
    )
    with (source / "chart_of_accounts.csv").open(newline="", encoding="utf-8") as f:
        kind = {r["account_id"]: r["account_type"] for r in csv.DictReader(f)}
    assets = 0
    with (source / "journal_lines.csv").open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if kind[r["account_id"]] == "ASSET":
                assets += int(r["debit_cents"]) - int(r["credit_cents"])
    last = max(r[3] for r in rows)
    golden_assets = [int(r[4]) for r in rows if r[1] == "TOTAL_ASSETS" and r[3] == last]
    assert golden_assets == [assets]
    assert assets > 0
