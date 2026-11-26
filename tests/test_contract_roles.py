import hashlib
import json
import re
import shutil
from pathlib import Path

import pytest

from finkit import contract
from finkit.cli import main
from finkit.contract import (
    check_contract,
    contract_of,
    filter_snapshot_of,
    parse_snapshot,
)
from finkit.tmdlread import Column, Model, Permission, Role, Table, read_model

ROOT = Path(__file__).resolve().parent.parent
DEFINITION = ROOT / "model" / "FinKit.SemanticModel" / "definition"
FOLDER = ROOT / "contract"
GATE = (
    " expression changed. It is not verified on an engine until "
    "dax_snapshot.json changes in the same change"
)


def fails(message: str) -> pytest.RaisesExc:
    return pytest.raises(ValueError, match="^" + re.escape(message) + "$")


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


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
    snapshot = parse_snapshot(
        (folder / "dax_snapshot.json").read_text(encoding="utf-8"), "s"
    )
    snapshot["role_filters"] = filter_snapshot_of(found)
    (folder / "dax_snapshot.json").write_text(
        contract.to_text(snapshot), encoding="utf-8"
    )


def test_role_facts_by_hand() -> None:
    data = json.loads((FOLDER / "model.json").read_text(encoding="utf-8"))
    assert data["roles"] == [
        "Payables | filter on DimAccount",
        "Payables | filter on DimCustomer",
        "Payables | filter on FactAROpen",
        "Payables | modelPermission read",
        "ProfitAndLoss | filter on DimAccount",
        "ProfitAndLoss | filter on DimCustomer",
        "ProfitAndLoss | filter on DimVendor",
        "ProfitAndLoss | filter on FactAPOpen",
        "ProfitAndLoss | filter on FactAROpen",
        "ProfitAndLoss | modelPermission read",
        "Receivables | filter on DimAccount",
        "Receivables | filter on DimVendor",
        "Receivables | filter on FactAPOpen",
        "Receivables | modelPermission read",
    ]
    snap = json.loads((FOLDER / "dax_snapshot.json").read_text(encoding="utf-8"))
    filters = snap["role_filters"]
    assert len(filters) == 11
    assert filters["Payables on DimAccount"] == sha('[role] = "AP_CONTROL"')
    assert filters["Receivables on DimAccount"] == sha('[role] = "AR_CONTROL"')
    assert filters["ProfitAndLoss on DimAccount"] == sha('[statement] = "PL"')
    closed = [k for k, v in filters.items() if v == sha("FALSE()")]
    assert len(closed) == 8


def test_a_changed_filter_fails_until_the_snapshot_changes(
    work: tuple[Path, Path],
) -> None:
    model, folder = work
    edit(model / "roles" / "Payables.tmdl", '"AP_CONTROL"', '"CASH"')
    assert check_contract(model, folder) == [
        "snapshot: role filter Payables on DimAccount" + GATE
    ]
    rewrite(model, folder)
    assert check_contract(model, folder) == []
    edit(model / "roles" / "Payables.tmdl", '"CASH"', '"AP_CONTROL"')
    assert check_contract(model, folder) == [
        "snapshot: role filter Payables on DimAccount" + GATE
    ]
    assert check_contract(DEFINITION, folder) == [
        "snapshot: role filter Payables on DimAccount" + GATE
    ]


def test_a_filter_opened_from_false_fails(work: tuple[Path, Path]) -> None:
    model, folder = work
    edit(
        model / "roles" / "Payables.tmdl",
        "tablePermission FactAROpen = FALSE()",
        'tablePermission FactAROpen = [party_id] = "C1"',
    )
    assert check_contract(model, folder) == [
        "snapshot: role filter Payables on FactAROpen" + GATE
    ]


def test_a_deleted_filter_fails_until_the_contract_changes(
    work: tuple[Path, Path],
) -> None:
    model, folder = work
    edit(
        model / "roles" / "Payables.tmdl",
        "\ttablePermission FactAROpen = FALSE()\n\n",
        "",
    )
    assert check_contract(model, folder) == [
        "roles: in the contract, not in the model: Payables | filter on FactAROpen",
        "snapshot: role filter Payables on FactAROpen is not in the model",
    ]
    rewrite(model, folder)
    assert check_contract(model, folder) == []
    assert check_contract(DEFINITION, folder) == [
        "roles: in the model, not in the contract: Payables | filter on FactAROpen",
        "snapshot: role filter Payables on FactAROpen has no hash",
    ]


def test_an_added_filter_fails_until_the_contract_changes(
    work: tuple[Path, Path],
) -> None:
    model, folder = work
    path = model / "roles" / "Receivables.tmdl"
    with path.open("a", encoding="utf-8") as f:
        f.write('\ttablePermission DimStatementLine = [statement] = "BS"\n\n')
    assert check_contract(model, folder) == [
        "roles: in the model, not in the contract: "
        "Receivables | filter on DimStatementLine",
        "snapshot: role filter Receivables on DimStatementLine has no hash",
    ]
    rewrite(model, folder)
    assert check_contract(model, folder) == []


def test_a_deleted_role_fails_until_the_contract_changes(
    work: tuple[Path, Path],
) -> None:
    model, folder = work
    (model / "roles" / "Receivables.tmdl").unlink()
    edit(model / "model.tmdl", "ref role Receivables\n", "")
    problems = check_contract(model, folder)
    assert problems == [
        "roles: in the contract, not in the model: Receivables | filter on DimAccount",
        "roles: in the contract, not in the model: Receivables | filter on DimVendor",
        "roles: in the contract, not in the model: Receivables | filter on FactAPOpen",
        "roles: in the contract, not in the model: Receivables | modelPermission read",
        "snapshot: role filter Receivables on DimAccount is not in the model",
        "snapshot: role filter Receivables on DimVendor is not in the model",
        "snapshot: role filter Receivables on FactAPOpen is not in the model",
    ]
    rewrite(model, folder)
    assert check_contract(model, folder) == []
    assert len(check_contract(DEFINITION, folder)) == 7


def test_deleting_every_role_fails(work: tuple[Path, Path]) -> None:
    model, folder = work
    shutil.rmtree(model / "roles")
    path = model / "model.tmdl"
    lines = path.read_text(encoding="utf-8").split("\n")
    path.write_text(
        "\n".join(x for x in lines if not x.startswith("ref role ")), encoding="utf-8"
    )
    problems = check_contract(model, folder)
    assert len(problems) == 14 + 11
    assert all("not in the model" in p for p in problems)


def test_an_added_role_fails_until_the_contract_changes(
    work: tuple[Path, Path],
) -> None:
    model, folder = work
    (model / "roles" / "Everything.tmdl").write_text(
        "role Everything\n\tmodelPermission: read\n\n", encoding="utf-8"
    )
    with (model / "model.tmdl").open("a", encoding="utf-8") as f:
        f.write("ref role Everything\n")
    assert check_contract(model, folder) == [
        "roles: in the model, not in the contract: Everything | modelPermission read"
    ]
    rewrite(model, folder)
    assert check_contract(model, folder) == []


def test_a_renamed_role_fails(work: tuple[Path, Path]) -> None:
    model, folder = work
    (model / "roles" / "Payables.tmdl").rename(model / "roles" / "Vendors.tmdl")
    edit(model / "roles" / "Vendors.tmdl", "role Payables", "role Vendors")
    edit(model / "model.tmdl", "ref role Payables", "ref role Vendors")
    problems = check_contract(model, folder)
    assert len(problems) == 4 + 4 + 3 + 3
    assert "snapshot: role filter Vendors on DimAccount has no hash" in problems
    assert (
        "snapshot: role filter Payables on DimAccount is not in the model" in problems
    )


def test_a_filter_outside_the_grammar_stops_the_check(
    work: tuple[Path, Path],
) -> None:
    model, folder = work
    edit(model / "roles" / "Payables.tmdl", '= "AP_CONTROL"', '=  "AP_CONTROL"')
    with fails(
        "roles/Payables.tmdl: line 4: filter is outside the grammar: "
        "'[role] =  \"AP_CONTROL\"'"
    ):
        check_contract(model, folder)


def test_a_filter_on_a_missing_column_stops_the_check(
    work: tuple[Path, Path],
) -> None:
    model, folder = work
    edit(model / "roles" / "ProfitAndLoss.tmdl", "[statement]", "[statment]")
    with fails(
        "role 'ProfitAndLoss': column 'DimAccount.statment' is not in the model"
    ):
        check_contract(model, folder)


def test_a_deleted_table_that_a_role_filters_stops_the_check(
    work: tuple[Path, Path],
) -> None:
    model, folder = work
    (model / "tables" / "DimVendor.tmdl").unlink()
    edit(model / "model.tmdl", "ref table DimVendor\n", "")
    with fails("role 'ProfitAndLoss': table 'DimVendor' is not in the model"):
        check_contract(model, folder)


def test_cli_check_prints_the_role_filter_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "FinKit.SemanticModel"
    shutil.copytree(ROOT / "model" / "FinKit.SemanticModel", root)
    edit(root / "definition" / "roles" / "ProfitAndLoss.tmdl", '"PL"', '"BS"')
    assert main(["check", str(root), "--contract", str(FOLDER)]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "files: PASS",
        "snapshot: role filter ProfitAndLoss on DimAccount" + GATE,
    ]
    edit(root / "definition" / "roles" / "ProfitAndLoss.tmdl", '"BS"', "PL")
    assert main(["check", str(root), "--contract", str(FOLDER)]) == 1
    captured = capsys.readouterr()
    assert captured.out.splitlines() == ["files: PASS"]
    assert captured.err == (
        "Error: roles/ProfitAndLoss.tmdl: line 4: filter is outside the grammar: "
        "'[statement] = PL'\n"
    )


T = Table("T", (Column("a", "string", ""),), ())


def test_contract_of_a_model_built_in_code() -> None:
    role = Role("R", (Permission("T", '[a] = "1"'), Permission("T", "FALSE()")))
    with fails("role 'R': table 'T' appears twice"):
        contract_of(Model((T,), (), roles=(role,)))
    with fails("role 'R': table 'T' appears twice"):
        filter_snapshot_of(Model((T,), (), roles=(role,)))
    with fails("model: role 'R' appears twice"):
        filter_snapshot_of(Model((T,), (), roles=(Role("R", ()), Role("R", ()))))
    one = Model((T,), (), roles=(Role("R", (Permission("T", '[a] = "1"'),)),))
    assert contract_of(one)["roles"] == ["R | filter on T", "R | modelPermission read"]
    assert filter_snapshot_of(one) == {"R on T": sha('[a] = "1"')}
