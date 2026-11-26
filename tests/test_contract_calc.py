import hashlib
import json
import re
import shutil
from pathlib import Path

import pytest

from finkit import contract
from finkit.cli import main
from finkit.contract import (
    calc_snapshot_of,
    check_contract,
    contract_of,
    snapshots_of,
)
from finkit.tmdlread import CalcGroup, CalcItem, Model, Table, read_model

ROOT = Path(__file__).resolve().parent.parent
DEFINITION = ROOT / "model" / "FinKit.SemanticModel" / "definition"
FOLDER = ROOT / "contract"
FILE = "tables/TimeCalc.tmdl"
S = "SELECTEDMEASURE()"
GATE = (
    " expression changed. It was not run on an engine. It is not verified on an "
    "engine until dax_snapshot.json changes in the same change"
)


@pytest.fixture
def work(tmp_path: Path) -> tuple[Path, Path]:
    model = tmp_path / "definition"
    shutil.copytree(DEFINITION, model)
    shutil.copytree(FOLDER, tmp_path / "contract")
    return model, tmp_path / "contract"


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1
    path.write_text(text.replace(old, new), encoding="utf-8")


def rewrite(model: Path, folder: Path) -> None:
    found = read_model(model)
    (folder / "model.json").write_text(
        contract.to_text(contract_of(found)), encoding="utf-8"
    )
    (folder / "dax_snapshot.json").write_text(
        contract.to_text(snapshots_of(found)), encoding="utf-8"
    )


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_the_calculation_hashes_by_hand() -> None:
    snap = json.loads((FOLDER / "dax_snapshot.json").read_text("utf-8"))
    ytd = f"CALCULATE({S}, DATESYTD(DimDate[date]))"
    assert snap["calc_items"]["TimeCalc.YTD"] == sha(ytd)
    assert snap["calc_items"]["TimeCalc.Current"] == sha(S)
    assert snap["calc_formats"] == {"TimeCalc.YoYPercent": sha('"0.0%"')}


def test_a_model_without_groups_has_empty_parts() -> None:
    model = Model((Table("A", (), ()),), ())
    assert calc_snapshot_of(model) == {"calc_items": {}, "calc_formats": {}}
    assert contract_of(model)["calcGroups"] == []


G = Table(
    "G",
    (),
    (),
    group=CalcGroup(1, (CalcItem("A", S),)),
)


def fails(message: str) -> pytest.RaisesExc:
    return pytest.raises(ValueError, match=f"^{re.escape(message)}$")


def test_the_contract_runs_the_calculation_group_checks() -> None:
    with fails("model: a calculation group needs discourageImplicitMeasures"):
        contract_of(Model((G,), ()))


def test_the_calculation_hashes_run_the_name_checks() -> None:
    with fails("model: table 'A' appears twice"):
        calc_snapshot_of(Model((Table("A", (), ()), Table("A", (), ())), ()))


def test_the_calculation_hashes_run_the_calculation_group_checks() -> None:
    with fails("model: a calculation group needs discourageImplicitMeasures"):
        calc_snapshot_of(Model((G,), ()))


def test_a_changed_item_fails_until_the_snapshot_changes(
    work: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    model, folder = work
    edit(model / FILE, "DATESYTD(DimDate[date])", "DATEADD(DimDate[date], -1, YEAR)")
    line = "snapshot: calculation item TimeCalc.YTD" + GATE
    assert check_contract(model, folder) == [line]
    args = ["check", str(model.parent), "--contract", str(folder)]
    assert main(args) == 1
    assert "It was not run on an engine." in capsys.readouterr().out
    rewrite(model, folder)
    assert check_contract(model, folder) == []


def test_a_changed_format_string_fails(work: tuple[Path, Path]) -> None:
    model, folder = work
    edit(model / FILE, '"0.0%"', '"0.00%"')
    assert check_contract(model, folder) == [
        "snapshot: calculation format string TimeCalc.YoYPercent" + GATE
    ]


def test_a_removed_format_string_is_reported(work: tuple[Path, Path]) -> None:
    model, folder = work
    edit(model / FILE, '\n\t\t\tformatStringDefinition = "0.0%"\n', "")
    problems = check_contract(model, folder)
    assert (
        "snapshot: calculation format string TimeCalc.YoYPercent is not in the model"
        in problems
    )
    assert any("measure format" in p and "YoYPercent" in p for p in problems)


def test_an_added_item_is_reported(work: tuple[Path, Path]) -> None:
    model, folder = work
    edit(
        model / FILE,
        f"\t\tcalculationItem Current = {S}\n",
        f"\t\tcalculationItem Current = {S}\n\n\t\tcalculationItem Extra = {S}\n",
    )
    problems = check_contract(model, folder)
    assert "snapshot: calculation item TimeCalc.Extra has no hash" in problems
    assert (
        "calcGroups: in the model, not in the contract: "
        "TimeCalc.Extra | position 1 | measure format" in problems
    )


def test_a_changed_item_order_is_reported(work: tuple[Path, Path]) -> None:
    model, folder = work
    ytd = f"\t\tcalculationItem YTD = CALCULATE({S}, DATESYTD(DimDate[date]))\n\n"
    edit(model / FILE, ytd, "")
    edit(
        model / FILE, "\t\tcalculationItem Current", ytd + "\t\tcalculationItem Current"
    )
    problems = check_contract(model, folder)
    assert (
        "calcGroups: in the contract, not in the model: "
        "TimeCalc.YTD | position 1 | measure format" in problems
    )
    assert not any(p.startswith("snapshot:") for p in problems)


def test_a_changed_precedence_is_reported(work: tuple[Path, Path]) -> None:
    model, folder = work
    edit(model / FILE, "precedence: 10", "precedence: 20")
    assert check_contract(model, folder) == [
        "calcGroups: in the contract, not in the model: TimeCalc | precedence 10",
        "calcGroups: in the model, not in the contract: TimeCalc | precedence 20",
    ]


def test_a_refused_item_stops_the_check(work: tuple[Path, Path]) -> None:
    model, folder = work
    edit(model / FILE, "DATESYTD(DimDate[date])", "DATESMTD(DimDate[date])")
    message = (
        "tables/TimeCalc.tmdl: line 8: calculation expression is outside the grammar "
        "at position 30: 'DATESMTD(DimDate[date]))'"
    )
    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        check_contract(model, folder)
