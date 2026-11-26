import importlib.util
import json
import os
import re
import shutil
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from finkit import pbircontract
from finkit.cli import main
from finkit.contract import MAX_ITEMS, MAX_PROBLEM, MAX_SHOWN, MAX_TEXT
from finkit.files import check_folder
from finkit.pbircontract import (
    check_report,
    parse_report_contract,
    report_folder,
    report_lines,
    report_text,
)
from finkit.pbirread import NOTE, PBISM_SCHEMA, read_report
from finkit.tmdlread import read_model

ROOT = Path(__file__).resolve().parent.parent
MODEL = ROOT / "model" / "FinKit.SemanticModel"
REPORT = ROOT / "model" / "FinKit.Report"
CONTRACT = ROOT / "contract"
AMOUNTS = "definition/pages/statements/visuals/amounts/visual.json"

Work = tuple[Path, Path, Path]

ELSEWHERE = (
    "definition.pbir: path '../FinKit.SemanticModel' does not point to the "
    "checked model folder"
)


@pytest.fixture
def work(tmp_path: Path) -> Work:
    model = tmp_path / "model" / "FinKit.SemanticModel"
    report = tmp_path / "model" / "FinKit.Report"
    contract = tmp_path / "contract"
    shutil.copytree(MODEL, model)
    shutil.copytree(REPORT, report)
    shutil.copytree(CONTRACT, contract)
    return model, report, contract


def edit(path: Path, old: str, new: str, count: int = 1) -> None:
    text = path.read_text("utf-8")
    assert text.count(old) == count, old
    path.write_text(text.replace(old, new), encoding="utf-8")


def fails(message: str) -> pytest.RaisesExc:
    return pytest.raises(ValueError, match=f"^{re.escape(message)}\\. {NOTE}$")


def run(work: Work) -> int:
    return main(["check", str(work[0]), "--contract", str(work[2])])


def test_the_shipped_contract_matches_the_report() -> None:
    assert check_report(MODEL, None, CONTRACT) == []
    stored = (CONTRACT / "report.json").read_text("utf-8")
    assert stored == report_text(read_report(REPORT))


def test_the_contract_pins_pages_visuals_and_fields_by_hand() -> None:
    found = report_lines(read_report(REPORT))
    for line in (
        "active page statements",
        "page aging | position 1 | title Aging | size 1280x720 | no drillthrough",
        "page lineDetail | position 2 | title Line detail | size 1280x720 | "
        "drillthrough on column 'DimStatementLine'['label'] | filter lineFilter | "
        "binding lineBinding | parameter lineParameter",
        "visual statements.amounts | tableEx | tab 1 | at 260,20 | size 1000x330 | "
        "title Statement amounts in cents",
        "field statements.amounts | Values 1 | measure 'DimStatementLine'"
        "['Statement Amount']",
        "field lineDetail.trend | Category 0 | column 'DimDate'['period']",
    ):
        assert line in found
    assert sum(x.startswith("page ") for x in found) == 3
    assert sum(x.startswith("visual ") for x in found) == 7
    assert sum(x.startswith("alt ") for x in found) == 7
    assert sum(x.startswith("field ") for x in found) == 26


@pytest.mark.parametrize(
    ("file", "old", "new", "count", "start"),
    [
        (AMOUNTS, "Statement Amount", "Variance", 3, "field statements.amounts"),
        (AMOUNTS, "'Statement amounts in cents'", "'Amounts'", 1, "visual statements"),
        (AMOUNTS, '"width": 1000', '"width": 999', 1, "visual statements.amounts"),
        (AMOUNTS, "add lines up", "add up", 1, "alt statements.amounts"),
        ("definition/pages/aging/page.json", '"Aging"', '"Ages"', 1, "page aging"),
        (
            "definition/pages/pages.json",
            '"activePageName": "statements"',
            '"activePageName": "aging"',
            1,
            "active page",
        ),
    ],
)
def test_a_changed_report_fails_and_says_it_was_not_opened(
    work: Work,
    capsys: pytest.CaptureFixture[str],
    file: str,
    old: str,
    new: str,
    count: int,
    start: str,
) -> None:
    edit(work[1] / file, old, new, count)
    assert run(work) == 1
    out = capsys.readouterr().out.splitlines()
    assert out[:2] == ["files: PASS", "contract: PASS"]
    problems = out[2:]
    assert problems
    assert all(x.startswith("report: ") and x.endswith(f". {NOTE}") for x in problems)
    assert any(f"not in the contract: {start}" in x for x in problems)
    assert any(f"not in the report: {start}" in x for x in problems)


def test_a_broken_reference_fails_the_check(
    work: Work, capsys: pytest.CaptureFixture[str]
) -> None:
    edit(work[1] / AMOUNTS, "Statement Amount", "Statement Amont", 3)
    assert run(work) == 1
    assert capsys.readouterr().err == (
        "Error: visual 'statements'.'amounts': measure "
        f"'DimStatementLine[Statement Amont]' is not in the model. {NOTE}\n"
    )
    assert main(["check", str(work[0]), "--report", str(work[1])]) == 1
    capsys.readouterr()
    assert main(["check", str(work[0])]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "files: PASS",
        "report: not checked (give --contract or --report)",
    ]


def test_a_deleted_report_folder_fails_the_contract_check(
    work: Work, capsys: pytest.CaptureFixture[str]
) -> None:
    shutil.rmtree(work[1])
    assert run(work) == 1
    assert capsys.readouterr().err == (
        f"Error: FinKit.Report: report folder not found. {NOTE}\n"
    )
    assert main(["check", str(work[0])]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "files: PASS",
        "report: not checked (give --contract or --report)",
    ]


def test_a_model_folder_with_another_name_needs_the_report_option(
    work: Work, capsys: pytest.CaptureFixture[str]
) -> None:
    other = work[0].rename(work[0].parent / "other")
    assert report_folder(other) is None
    with fails("a .Report folder next to the model: report folder not found"):
        check_report(other, None, work[2])
    args = ["check", str(other), "--contract", str(work[2])]
    assert main([*args, "--report", str(work[1])]) == 1
    assert capsys.readouterr().err == f"Error: {ELSEWHERE}. {NOTE}\n"


def test_the_report_option_checks_that_folder(work: Work) -> None:
    moved = work[1].rename(work[1].parent / "Other.Report")
    assert check_report(work[0], moved, work[2]) == []
    with fails("FinKit.Report: report folder not found"):
        check_report(work[0], work[1], None)


def test_a_report_beside_another_model_is_refused(work: Work, tmp_path: Path) -> None:
    away = tmp_path / "away"
    away.mkdir()
    moved = work[1].rename(away / "FinKit.Report")
    with fails(ELSEWHERE):
        check_report(work[0], moved, work[2])


def test_a_report_without_a_contract_file_fails(work: Work) -> None:
    (work[2] / "report.json").unlink()
    with fails("contract/report.json: required file not found"):
        check_report(work[0], None, work[2])
    shutil.rmtree(work[1])
    assert check_report(work[0], None, work[2]) is None
    assert main(["check", str(work[0]), "--contract", str(work[2])]) == 0


def test_a_linked_report_folder_and_contract_file_are_refused(
    work: Work, tmp_path: Path
) -> None:
    moved = work[2] / "report.json"
    target = moved.rename(tmp_path / "stored.json")
    moved.symlink_to(target)
    with fails("contract/report.json: is a symbolic link, not read"):
        check_report(work[0], None, work[2])
    real = work[1].rename(tmp_path / "real")
    work[1].symlink_to(real)
    with fails("FinKit.Report: is a symbolic link, not read"):
        check_report(work[0], None, work[2])


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("{", "contract/report.json: not valid JSON, Expecting property name enclosed in double quotes"),
        ("[]", "contract/report.json: needs one key, report"),
        ('{"report": [], "x": 1}', "contract/report.json: needs one key, report"),
        ('{"report": 1}', f"contract/report.json: report must be a list of at most {MAX_ITEMS} items"),
        (json.dumps({"report": [str(x) for x in range(MAX_ITEMS + 1)]}), f"contract/report.json: report must be a list of at most {MAX_ITEMS} items"),
        ('{"report": [1]}', f"contract/report.json: report must hold non-empty text of at most {MAX_TEXT} characters"),
        ('{"report": [" "]}', f"contract/report.json: report must hold non-empty text of at most {MAX_TEXT} characters"),
        (json.dumps({"report": ["x" * (MAX_TEXT + 1)]}), f"contract/report.json: report must hold non-empty text of at most {MAX_TEXT} characters"),
        ('{"report": ["a", "a"]}', "contract/report.json: report has a repeated item"),
    ],
)  # fmt: skip
def test_a_bad_contract_file_is_one_clean_error(
    work: Work, text: str, message: str
) -> None:
    (work[2] / "report.json").write_text(text, encoding="utf-8")
    with fails(message):
        check_report(work[0], None, work[2])


def test_the_contract_limits_are_reached_exactly() -> None:
    items = ["x" * MAX_TEXT, *(str(x) for x in range(MAX_ITEMS - 1))]
    assert parse_report_contract(json.dumps({"report": items})) == items


@given(st.text(max_size=200))
def test_any_contract_text_parses_or_fails_cleanly(text: str) -> None:
    try:
        parse_report_contract(text)
    except ValueError as e:
        assert str(e).startswith("contract/report.json: ")


def test_the_contract_script_writes_the_report_file() -> None:
    spec = importlib.util.spec_from_file_location(
        "make_contract", ROOT / "scripts" / "make_contract.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    made = module.texts()
    assert sorted(made) == ["dax_snapshot.json", "model.json", "report.json"]
    assert made["report.json"] == (CONTRACT / "report.json").read_text("utf-8")


def test_a_parent_that_cannot_be_compared_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(*args: object) -> bool:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(os.path, "samefile", broken)
    with fails(ELSEWHERE):
        check_report(MODEL, None, CONTRACT)


def test_a_long_difference_line_is_cut_and_keeps_the_note(work: Work) -> None:
    items = ["\x01" * MAX_TEXT]
    (work[2] / "report.json").write_text(json.dumps({"report": items}), "utf-8")
    found = check_report(work[0], None, work[2])
    assert found is not None
    assert all(x.isprintable() and x.endswith(f" {NOTE}") for x in found)
    longest = max(found, key=len)
    assert len(longest) == MAX_PROBLEM + len(f" {NOTE}")
    assert longest.endswith(f" ... {NOTE}")
    assert all(x.endswith(f". {NOTE}") for x in found if x != longest)


@pytest.mark.parametrize("extra", [0, 1, 500])
def test_the_report_difference_lines_are_capped(work: Work, extra: int) -> None:
    pinned = report_lines(read_report(REPORT))
    added = [f"x{n:05d}" for n in range(MAX_SHOWN + extra)]
    text = json.dumps({"report": [*pinned, *added]})
    (work[2] / "report.json").write_text(text, "utf-8")
    found = check_report(work[0], None, work[2])
    assert found is not None
    assert len(found) == MAX_SHOWN + (1 if extra else 0)
    assert all(x.endswith(f". {NOTE}") for x in found)
    if extra:
        assert found[-1] == f"report: {extra} more differences not shown. {NOTE}"


def test_the_report_contract_has_a_size_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pbircontract, "MAX_BYTES", 10)
    message = "contract/report.json: file is larger than 10 bytes"
    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        report_text(read_report(REPORT))


def test_a_linked_contract_folder_is_refused(work: Work, tmp_path: Path) -> None:
    link = tmp_path / "linked"
    link.symlink_to(work[2])
    with fails("linked: is a symbolic link, not read"):
        check_report(work[0], None, link)


def test_without_a_folder_or_a_contract_nothing_is_read(work: Work) -> None:
    (work[1] / ".DS_Store").write_text("", encoding="utf-8")
    assert check_report(work[0]) is None
    assert main(["check", str(work[0])]) == 0
    with fails(".DS_Store: not an expected file or folder of the report"):
        check_report(work[0], None, work[2])


@pytest.mark.parametrize("suffix", [".semanticmodel", ".Model"])
def test_another_model_folder_suffix_says_not_checked(
    work: Work, capsys: pytest.CaptureFixture[str], suffix: str
) -> None:
    other = work[0].rename(work[0].parent / f"FinKit{suffix}")
    (work[2] / "report.json").unlink()
    assert main(["check", str(other), "--contract", str(work[2])]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == (
        "report: not checked (no .Report folder next to the model and no "
        "report.json to match)"
    )


def linked_models(work: Work, tmp_path: Path) -> Path:
    other = tmp_path / "other"
    (other / "sub").mkdir(parents=True)
    shutil.copytree(MODEL, other / "FinKit.SemanticModel")
    (work[0].parent / "jump").symlink_to(other / "sub")
    return work[0].parent / "jump" / ".." / "FinKit.SemanticModel"


def test_the_report_is_looked_up_beside_the_model_that_is_read(
    work: Work, tmp_path: Path
) -> None:
    path = linked_models(work, tmp_path)
    assert os.path.samefile(path, tmp_path / "other" / "FinKit.SemanticModel")
    with fails("FinKit.Report: report folder not found"):
        check_report(path, None, work[2])
    with fails(ELSEWHERE):
        check_report(path, work[1], work[2])
    shutil.copytree(REPORT, tmp_path / "other" / "FinKit.Report")
    assert check_report(path, None, work[2]) == []


def test_a_model_without_the_pbism_file_fails(work: Work) -> None:
    (work[0] / "definition.pbism").unlink()
    with fails("definition.pbism: required file not found"):
        check_report(work[0], None, work[2])


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        (
            '"version": "4.0"',
            '"version": "1.0"',
            "definition.pbism: version: must be '4.0', found '1.0'",
        ),
        (
            '"version": "4.0"',
            '"version": "4.0", "settings": {}',
            "definition.pbism: unknown key 'settings'",
        ),
        (
            "semanticModel/definitionProperties/1.0.0",
            "semanticModel/definitionProperties/2.0.0",
            "definition.pbism: $schema: must be "
            f"'{PBISM_SCHEMA}', found "
            f"'{PBISM_SCHEMA.replace('1.0.0', '2.0.0')[:76]} ...'",
        ),
    ],
)
def test_the_pbism_file_has_one_form(
    work: Work, old: str, new: str, message: str
) -> None:
    edit(work[0] / "definition.pbism", old, new)
    with fails(message):
        check_report(work[0], None, work[2])


def test_the_pbism_file_is_pinned_and_beside_the_definition() -> None:
    stored = json.loads((MODEL / "definition.pbism").read_text("utf-8"))
    assert stored == {"$schema": PBISM_SCHEMA, "version": "4.0"}
    assert "semantic model | pbism 4.0" in report_lines(read_report(REPORT))
    assert not (MODEL / "definition" / "definition.pbism").exists()
    read_model(MODEL / "definition")
    assert check_folder(MODEL) == []
