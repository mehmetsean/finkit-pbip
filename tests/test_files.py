import os
import tempfile
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from finkit.cli import main
from finkit.files import BOM, MAX_BYTES, Problem, check_folder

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
    missing = tmp_path / "nope"
    assert main(["check", str(missing)]) == 1
    assert capsys.readouterr().out == f"{missing}: folder does not exist\n"


def test_cli_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as info:
        main(["--version"])
    assert info.value.code == 0
    assert capsys.readouterr().out == "0.0.1\n"


def test_cli_needs_a_command() -> None:
    with pytest.raises(SystemExit) as info:
        main([])
    assert info.value.code == 2


def test_root_that_is_a_file(tmp_path: Path) -> None:
    path = tmp_path / "file.txt"
    path.write_text("x", encoding="utf-8")
    assert [p.message for p in check_folder(path)] == ["not a folder"]


def test_only_model_file_missing(tmp_path: Path) -> None:
    root = make_model(tmp_path)
    (root / "definition" / "model.tmdl").unlink()
    problems = check_folder(root)
    assert [(p.path, p.message) for p in problems] == [
        ("definition/model.tmdl", "file is missing")
    ]


def test_lowercase_pbit_is_reported(tmp_path: Path) -> None:
    root = make_model(tmp_path)
    (root / "x.pbit").write_bytes(b"PK")
    problems = check_folder(root)
    assert [(p.path, p.message) for p in problems] == [
        ("x.pbit", "binary Power BI file is not allowed")
    ]


def test_bom_and_bad_utf8_give_two_problems(tmp_path: Path) -> None:
    root = make_model(tmp_path)
    (root / "definition" / "model.tmdl").write_bytes(BOM + b"model \xff\n")
    problems = check_folder(root)
    assert [p.message for p in problems] == [
        "file starts with a BOM",
        "file is not valid UTF-8",
    ]


def test_nested_file_is_checked_and_other_suffix_ignored(tmp_path: Path) -> None:
    root = make_model(tmp_path)
    tables = root / "definition" / "tables"
    tables.mkdir()
    (tables / "T.tmdl").write_bytes(BOM + b"table T\n")
    (root / "notes.txt").write_bytes(b"\xff\xfe")
    problems = check_folder(root)
    assert [(p.path, p.message) for p in problems] == [
        ("definition/tables/T.tmdl", "file starts with a BOM")
    ]


@given(st.text(alphabet=st.characters(blacklist_categories=("Cs",)), max_size=40))
def test_bom_prefix_is_always_reported_once(text: str) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = make_model(Path(tmp) / "m")
        body = text.lstrip("\ufeff")
        (root / "definition" / "extra.tmdl").write_bytes(BOM + body.encode("utf-8"))
        problems = check_folder(root)
        assert [(p.path, p.message) for p in problems] == [
            ("definition/extra.tmdl", "file starts with a BOM")
        ]


@given(st.binary(max_size=20))
def test_invalid_bytes_are_always_reported(data: bytes) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = make_model(Path(tmp) / "m")
        (root / "definition" / "extra.tmdl").write_bytes(b"a" + data + b"\xff")
        problems = check_folder(root)
        assert [p.message for p in problems] == ["file is not valid UTF-8"]


def test_committed_model_has_the_table_and_the_measure() -> None:
    table = (MODEL / "definition" / "tables" / "FactGL.tmdl").read_text(
        encoding="utf-8"
    )
    model = (MODEL / "definition" / "model.tmdl").read_text(encoding="utf-8")
    assert "ref table FactGL" in model
    assert "measure 'Total Cents'" in table


def test_uppercase_suffix_is_checked(tmp_path: Path) -> None:
    root = make_model(tmp_path)
    (root / "definition" / "B.TMDL").write_bytes(BOM + b"table B\n")
    (root / "definition" / "C.Tmdl").write_bytes(b"table \xff\n")
    problems = check_folder(root)
    assert [(p.path, p.message) for p in problems] == [
        ("definition/B.TMDL", "file starts with a BOM"),
        ("definition/C.Tmdl", "file is not valid UTF-8"),
    ]


def test_symlink_and_dangling_symlink_are_reported(tmp_path: Path) -> None:
    root = make_model(tmp_path / "m")
    outside = tmp_path / "outside.tmdl"
    outside.write_text("table X\n", encoding="utf-8")
    (root / "definition" / "link.tmdl").symlink_to(outside)
    (root / "definition" / "dangling.tmdl").symlink_to(tmp_path / "missing")
    problems = check_folder(root)
    assert [(p.path, p.message) for p in problems] == [
        ("definition/dangling.tmdl", "symbolic link is not allowed"),
        ("definition/link.tmdl", "symbolic link is not allowed"),
    ]


def test_required_file_as_symlink_is_reported(tmp_path: Path) -> None:
    root = make_model(tmp_path / "m")
    target = tmp_path / "db.tmdl"
    target.write_text("database FinKit\n", encoding="utf-8")
    (root / "definition" / "database.tmdl").unlink()
    (root / "definition" / "database.tmdl").symlink_to(target)
    messages = [(p.path, p.message) for p in check_folder(root)]
    assert messages == [
        ("definition/database.tmdl", "file is missing"),
        ("definition/database.tmdl", "symbolic link is not allowed"),
    ]


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read any file")
def test_unreadable_file_is_reported(tmp_path: Path) -> None:
    root = make_model(tmp_path)
    path = root / "definition" / "locked.tmdl"
    path.write_text("table L\n", encoding="utf-8")
    path.chmod(0)
    try:
        problems = check_folder(root)
    finally:
        path.chmod(0o600)
    assert [(p.path, p.message) for p in problems] == [
        ("definition/locked.tmdl", "file cannot be read")
    ]


def test_large_file_is_reported(tmp_path: Path) -> None:
    root = make_model(tmp_path)
    (root / "definition" / "big.tmdl").write_bytes(b"a" * (MAX_BYTES + 1))
    problems = check_folder(root)
    assert [(p.path, p.message) for p in problems] == [
        ("definition/big.tmdl", "file is larger than 5 MB")
    ]


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read any folder")
def test_unreadable_folder_is_reported(tmp_path: Path) -> None:
    root = make_model(tmp_path)
    folder = root / "priv"
    folder.mkdir()
    (folder / "p.pbix").write_bytes(b"PK")
    folder.chmod(0)
    try:
        problems = check_folder(root)
    finally:
        folder.chmod(0o700)
    assert [(p.path, p.message) for p in problems] == [
        ("priv", "folder cannot be read")
    ]


def test_surrogate_in_a_name_does_not_crash_the_cli(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from finkit import cli

    problem = Problem("a\udcffb.pbix", "binary Power BI file is not allowed")
    original = cli.check_folder
    cli.check_folder = lambda _root: [problem]  # type: ignore[assignment]
    try:
        assert main(["check", "x"]) == 1
    finally:
        cli.check_folder = original
    assert capsys.readouterr().out == (
        "a\\udcffb.pbix: binary Power BI file is not allowed\n"
    )
