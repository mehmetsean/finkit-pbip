import json
import shutil
from dataclasses import replace
from pathlib import Path

import pytest

from finkit.compare import load_expected
from finkit.fieldview import DERIVED, NONE, STORED
from finkit.pbirread import NOTE, Field, read_report
from finkit.reportview import COLUMN, lines, main, view
from finkit.tmdlread import read_model

ROOT = Path(__file__).resolve().parent.parent
MODEL = read_model(ROOT / "model" / "FinKit.SemanticModel" / "definition")
REPORT = read_report(ROOT / "model" / "FinKit.Report")
GOLDEN = ROOT / "tests" / "golden" / "seed-42.json"


def test_the_view_lists_each_visual_with_its_fields() -> None:
    found = view(MODEL, REPORT, load_expected(GOLDEN))
    assert [(v.page, v.visual, len(v.fields)) for v in found] == [
        ("statements", "periodSlicer", 1),
        ("statements", "amounts", 2),
        ("statements", "budget", 5),
        ("aging", "receivables", 6),
        ("aging", "payables", 6),
        ("lineDetail", "trend", 2),
        ("lineDetail", "history", 4),
    ]
    sources = {f.field.name: f.source for v in found for f in v.fields}
    assert sources["label"] == COLUMN
    assert sources["Statement Amount"] == STORED
    assert sources["Prior Year"] == DERIVED
    assert NONE not in sources.values()


def test_the_values_are_the_golden_cells() -> None:
    rows = json.loads(GOLDEN.read_text("utf-8"))["files"]["statements.csv"]["rows"]
    wanted = {(line, period): int(cents) for _, line, _, period, cents in rows}
    found = view(MODEL, REPORT, load_expected(GOLDEN))
    amount = found[1].fields[1]
    assert amount.series == wanted
    assert wanted[("REVENUE", "2025-01")] == 12509556
    text = lines(found)
    assert "    REVENUE 2025-01 12509556" in text
    assert found[1].fields[0].series is None


def test_a_name_in_another_case_still_has_values() -> None:
    page = REPORT.pages[0]
    field = Field("measure", "dimstatementline", "statement amount")
    visual = replace(page.visuals[1], roles=(("Values", (field,)),))
    made = replace(page, visuals=(page.visuals[0], visual, page.visuals[2]))
    report = replace(REPORT, pages=(made, *REPORT.pages[1:]))
    found = view(MODEL, report, load_expected(GOLDEN))[1].fields[0]
    assert found.source == STORED and found.series


@pytest.mark.parametrize("month", [0, 13])
def test_the_view_refuses_a_bad_fiscal_month(month: int) -> None:
    with pytest.raises(ValueError, match="^fiscal start month must be from 1 to 12$"):
        view(MODEL, REPORT, load_expected(GOLDEN), month)


def test_the_command_prints_the_view(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(ROOT)
    assert main([str(GOLDEN)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "visual statements.periodSlicer (slicer): Period"
    assert sum(x.startswith("visual ") for x in out) == 7
    assert out[-1].endswith(NOTE)


def test_the_command_prints_one_error_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    model = str(ROOT / "model" / "FinKit.SemanticModel")
    assert main([str(tmp_path / "no\nne"), "--model", model]) == 1
    error = capsys.readouterr().err
    assert error.startswith("Error: ") and error.count("\n") == 1
    other = tmp_path / "model"
    shutil.copytree(model, other)
    assert main([str(GOLDEN), "--model", str(other)]) == 1
    assert capsys.readouterr().err == (
        "Error: the model folder name must end in .SemanticModel\n"
    )
