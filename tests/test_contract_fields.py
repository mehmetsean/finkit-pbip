import hashlib
import json
import re
import shutil
from dataclasses import replace
from pathlib import Path

import pytest

from finkit.cli import main
from finkit.contract import (
    check_contract,
    contract_of,
    field_snapshot_of,
    snapshots_of,
    to_text,
)
from finkit.tmdlread import Model, read_model

ROOT = Path(__file__).resolve().parent.parent
DEFINITION = ROOT / "model" / "FinKit.SemanticModel" / "definition"
FOLDER = ROOT / "contract"
FILE = "tables/MetricSelector.tmdl"
BUDGET = "(\"Budget\", NAMEOF('DimStatementLine'[Budget]), 1)"
GATE = (
    "snapshot: field parameter row MetricSelector.Budget expression changed. It "
    "was not run on an engine. It is not verified on an engine until "
    "dax_snapshot.json changes in the same change"
)
GONE = (
    "fieldParameters: in the contract, not in the model (it was not run on an engine): "
)
NEW = (
    "fieldParameters: in the model, not in the contract (it was not run on an engine): "
)


@pytest.fixture
def work(tmp_path: Path) -> tuple[Path, Path]:
    model = tmp_path / "definition"
    shutil.copytree(DEFINITION, model)
    shutil.copytree(FOLDER, tmp_path / "contract")
    return model, tmp_path / "contract"


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, old
    path.write_text(text.replace(old, new), encoding="utf-8")


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_the_contract_lines_by_hand() -> None:
    data = json.loads((FOLDER / "model.json").read_text("utf-8"))
    order = "sort by MetricSelector Order"
    assert data["fieldParameters"] == [
        "MetricSelector row Actual | position 0 | measure DimStatementLine.Actual "
        "| order 0",
        "MetricSelector row Budget | position 1 | measure DimStatementLine.Budget "
        "| order 1",
        "MetricSelector row Prior year | position 3 | measure "
        "DimStatementLine.Prior Year | order 3",
        "MetricSelector row Variance percent | position 2 | measure "
        "DimStatementLine.Variance Percent | order 2",
        "MetricSelector | field parameter",
        "column MetricSelector.MetricSelector Fields | no type | format none | "
        f"summarize none | source [Value2] | hidden | not key | {order} | group by "
        "none | metadata ParameterMetadata version 3 kind 2",
        "column MetricSelector.MetricSelector Order | no type | format 0 | "
        "summarize sum | source [Value3] | hidden | not key | group by none | "
        "metadata none",
        "column MetricSelector.MetricSelector | no type | format none | summarize "
        f"none | source [Value1] | visible | not key | {order} | group by "
        "MetricSelector Fields | metadata none",
    ]


def test_the_row_hashes_by_hand() -> None:
    snap = json.loads((FOLDER / "dax_snapshot.json").read_text("utf-8"))
    assert snap["field_rows"]["MetricSelector.Budget"] == sha(BUDGET)
    assert len(snap["field_rows"]) == 4


def test_a_model_without_the_table_has_no_rows() -> None:
    assert field_snapshot_of(Model((), ())) == {}
    assert contract_of(Model((), ()))["fieldParameters"] == []


def test_the_shipped_model_passes(work: tuple[Path, Path]) -> None:
    assert check_contract(*work) == []


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("[Budget]), 1)", "[Variance]), 1)"),
        ("[Budget]), 1)", "[Budget]), 7)"),
    ],
)
def test_a_changed_row_fails_with_the_not_run_line(
    work: tuple[Path, Path], old: str, new: str
) -> None:
    model, folder = work
    edit(model / FILE, old, new)
    problems = check_contract(model, folder)
    assert GATE in problems
    assert [p for p in problems if p.startswith((GONE, NEW))] != []
    assert all("not run on an engine" in p for p in problems if "field" in p)


def test_a_renamed_row_fails(work: tuple[Path, Path]) -> None:
    model, folder = work
    edit(model / FILE, '("Budget"', '("Plan"')
    problems = check_contract(model, folder)
    assert (
        "snapshot: field parameter row MetricSelector.Budget is not in the model"
        in (problems)
    )
    assert "snapshot: field parameter row MetricSelector.Plan has no hash" in problems
    assert (
        NEW + "MetricSelector row Plan | position 1 | measure "
        "DimStatementLine.Budget | order 1"
    ) in problems


def test_an_added_row_fails(work: tuple[Path, Path]) -> None:
    model, folder = work
    edit(
        model / FILE,
        "[Prior Year]), 3)",
        "[Prior Year]), 3),\n\t\t\t\t    (\"Plan\", NAMEOF('DimStatementLine'[YTD]), 4)",
    )
    problems = check_contract(model, folder)
    assert "snapshot: field parameter row MetricSelector.Plan has no hash" in problems


def test_swapped_rows_fail(work: tuple[Path, Path]) -> None:
    model, folder = work
    first = "\t\t\t\t    (\"Actual\", NAMEOF('DimStatementLine'[Actual]), 0),\n"
    second = f"\t\t\t\t    {BUDGET},\n"
    edit(model / FILE, first + second, second + first)
    problems = check_contract(model, folder)
    assert [p for p in problems if p.startswith(NEW)] != []


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (
            "\t\tisHidden\n\t\tsummarizeBy: none\n\t\tsourceColumn: [Value2]",
            "\t\tsummarizeBy: none\n\t\tsourceColumn: [Value2]",
        ),
        ("summarizeBy: sum", "summarizeBy: none"),
        (
            "\t\tsourceColumn: [Value3]",
            "\t\tisKey\n\t\tsourceColumn: [Value3]",
        ),
        ("formatString: 0", "formatString: #,0"),
        (
            "\t\tsourceColumn: [Value1]",
            "\t\tdataType: string\n\t\tsourceColumn: [Value1]",
        ),
    ],
)
def test_a_changed_column_setting_fails_with_the_not_run_line(
    work: tuple[Path, Path], old: str, new: str
) -> None:
    model, folder = work
    edit(model / FILE, old, new)
    problems = check_contract(model, folder)
    assert [p for p in problems if p.startswith(NEW + "column MetricSelector.")] != []
    assert [p for p in problems if p.startswith(GONE + "column MetricSelector.")] != []


def test_a_deleted_table_fails(work: tuple[Path, Path]) -> None:
    model, folder = work
    (model / FILE).unlink()
    edit(model / "model.tmdl", "ref table MetricSelector\n", "")
    problems = check_contract(model, folder)
    assert GONE + "MetricSelector | field parameter" in problems
    assert (
        "snapshot: field parameter row MetricSelector.Actual is not in the model"
        in (problems)
    )


def test_a_new_contract_alone_does_not_pass_a_changed_row(
    work: tuple[Path, Path],
) -> None:
    model, folder = work
    edit(model / FILE, "[Budget]), 1)", "[Variance]), 1)")
    made = to_text(contract_of(read_model(model)))
    (folder / "model.json").write_text(made, encoding="utf-8")
    problems = check_contract(model, folder)
    assert GATE in problems
    assert [
        p for p in problems if p.startswith(("fieldParameters", "partitions"))
    ] == []
    made = to_text(snapshots_of(read_model(model)))
    (folder / "dax_snapshot.json").write_text(made, encoding="utf-8")
    assert check_contract(model, folder) == []


def test_the_command_prints_the_line(
    work: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    model, folder = work
    edit(model / FILE, "[Budget]), 1)", "[Variance]), 1)")
    assert main(["check", str(model.parent), "--contract", str(folder)]) == 1
    assert GATE in capsys.readouterr().out


def test_contract_and_snapshot_run_the_field_checks() -> None:
    shipped = read_model(DEFINITION)
    selector = next(t for t in shipped.tables if t.name == "MetricSelector")
    part = replace(selector.partitions[0], mode="directQuery")
    broken = replace(selector, partitions=(part,))
    model = replace(
        shipped,
        tables=tuple(broken if t is selector else t for t in shipped.tables),
    )
    for made in (contract_of, field_snapshot_of):
        message = (
            "field parameter 'MetricSelector': needs one calculated partition "
            "named like the table, in import mode. The field parameter was not run "
            "on an engine"
        )
        with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
            made(model)
