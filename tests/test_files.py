import tempfile
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from finkit.cli import main
from finkit.files import BOM, check_folder

MODEL = Path(__file__).resolve().parent.parent / "model" / "FinKit.SemanticModel"


def make_model(root: Path) -> Path:
    definition = root / "definition"
    definition.mkdir(parents=True)
    (definition / "database.tmdl").write_text("database FinKit\n", encoding="utf-8")
    (definition / "model.tmdl").write_text("model Model\n", encoding="utf-8")
    return root


def test_committed_model_is_clean() -> None:
    assert check_folder(MODEL) == []


def test_missing_folder(tmp_path: Path) -> None:
    problems = check_folder(tmp_path / "nope")
    assert [p.message for p in problems] == ["folder does not exist"]


def test_missing_files(tmp_path: Path) -> None:
    (tmp_path / "definition").mkdir()
    messages = [(p.path, p.message) for p in check_folder(tmp_path)]
    assert messages == [
        ("definition/database.tmdl", "file is missing"),
        ("definition/model.tmdl", "file is missing"),
    ]


def test_bom_is_reported(tmp_path: Path) -> None:
    root = make_model(tmp_path)
    (root / "definition" / "model.tmdl").write_bytes(BOM + b"model Model\n")
    problems = check_folder(root)
    assert [(p.path, p.message) for p in problems] == [
        ("definition/model.tmdl", "file starts with a BOM")
    ]


def test_bad_utf8_is_reported(tmp_path: Path) -> None:
    root = make_model(tmp_path)
    (root / "definition" / "model.tmdl").write_bytes(b"model \xff\xfe\n")
    problems = check_folder(root)
    assert [p.message for p in problems] == ["file is not valid UTF-8"]


def test_binary_file_is_reported(tmp_path: Path) -> None:
    root = make_model(tmp_path)
    (root / "report.PBIX").write_bytes(b"PK")
    problems = check_folder(root)
    assert [(p.path, p.message) for p in problems] == [
        ("report.PBIX", "binary Power BI file is not allowed")
    ]


@given(st.text(alphabet=st.characters(blacklist_categories=("Cs",)), max_size=40))
def test_any_text_without_bom_passes(text: str) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = make_model(Path(tmp) / "m")
        body = text.lstrip("﻿")
        (root / "definition" / "extra.tmdl").write_bytes(body.encode("utf-8"))
        assert check_folder(root) == []


def test_cli_pass(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check", str(MODEL)]) == 0
    assert "files: PASS" in capsys.readouterr().out


def test_cli_fail(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check", str(tmp_path / "nope")]) == 1
    assert "folder does not exist" in capsys.readouterr().out
