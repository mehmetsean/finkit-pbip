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
    assert "    key 'REVENUE' period '2025-01' value 12509556" in text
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
    assert out[-2].endswith(NOTE)
    assert out[-1] == (
        "Decision support only. Not legal, tax, accounting or assurance advice. No "
        "guarantee of compliance or that the statements are correct for your "
        "business. Statements are an analysis of your ledger, not audited, reviewed "
        "or compiled financial statements."
    )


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


@pytest.mark.parametrize("month", ["0", "13", "x"])
def test_the_command_refuses_a_bad_month(
    month: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit, match="^2$"):
        main([str(GOLDEN), "--fiscal-start-month", month])
    assert "not a month number from 1 to 12" in capsys.readouterr().err


def test_an_empty_key_and_a_dash_key_print_differently() -> None:
    found = view(MODEL, REPORT, load_expected(GOLDEN))
    field = found[1].fields[1]
    made = replace(field, series={("", "2025-01"): 1, ("-", "2025-01"): None})
    text = lines((replace(found[1], fields=(made,)),))
    assert text[2:] == [
        "    key '' period '2025-01' value 1",
        "    key '-' period '2025-01' value blank",
    ]


@pytest.mark.parametrize(
    ("file", "old", "new", "message"),
    [
        (
            "FinKit.Report/definition.pbir",
            "../FinKit.SemanticModel",
            "../Other.SemanticModel",
            "definition.pbir: path '../Other.SemanticModel' does not point to the "
            "checked model folder",
        ),
        (
            "FinKit.SemanticModel/definition.pbism",
            '"4.0"',
            '"1.0"',
            "definition.pbism: version: must be '4.0', found '1.0'",
        ),
    ],
)
def test_the_command_checks_the_target_like_the_check(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    file: str,
    old: str,
    new: str,
    message: str,
) -> None:
    shutil.copytree(ROOT / "model", tmp_path / "model")
    path = tmp_path / "model" / file
    text = path.read_text("utf-8")
    assert text.count(old) == 1
    path.write_text(text.replace(old, new), "utf-8")
    model = str(tmp_path / "model" / "FinKit.SemanticModel")
    assert main([str(GOLDEN), "--model", model]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == f"Error: {message}. {NOTE}\n"
