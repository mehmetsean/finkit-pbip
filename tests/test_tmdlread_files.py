import os
import re
import shutil
from pathlib import Path

import pytest

from finkit.tmdlread import (
    MAX_FILES,
    parse_relationships,
    parse_table,
    read_model,
)

ROOT = Path(__file__).resolve().parent.parent
DEFINITION = ROOT / "model" / "FinKit.SemanticModel" / "definition"
EXTRA = "not an expected file or folder of the model definition"


def fails(message: str) -> pytest.RaisesExc:
    return pytest.raises(ValueError, match=f"^{re.escape(message)}$")


def copy_model(tmp_path: Path) -> Path:
    target = tmp_path / "definition"
    shutil.copytree(DEFINITION, target)
    return target


def test_the_copy_reads(tmp_path: Path) -> None:
    assert len(read_model(copy_model(tmp_path)).tables) == 13


@pytest.mark.parametrize(
    ("path", "shown"),
    [
        ("extra.tmdl", "extra.tmdl"),
        ("notes.txt", "notes.txt"),
        (".DS_Store", ".DS_Store"),
        ("Extra.TMDL", "Extra.TMDL"),
        ("cultures/x.tmdl", "cultures"),
        ("perspectives/p.tmdl", "perspectives"),
        ("tables/sub/x.tmdl", "tables/sub"),
        ("tables/x.TMDL", "tables/x.TMDL"),
        ("tables/x.Tmdl", "tables/x.Tmdl"),
        ("tables/notes.txt", "tables/notes.txt"),
        ("tables/DimDate.tmdl.bak", "tables/DimDate.tmdl.bak"),
        ("roles/sub/x.tmdl", "roles/sub"),
        ("roles/x.TMDL", "roles/x.TMDL"),
        ("roles/notes.md", "roles/notes.md"),
    ],
)
def test_an_unexpected_file_is_refused(tmp_path: Path, path: str, shown: str) -> None:
    target = copy_model(tmp_path)
    extra = target / path
    extra.parent.mkdir(exist_ok=True)
    extra.write_text("table x\n", encoding="utf-8")
    with fails(f"{shown}: {EXTRA}"):
        read_model(target)


@pytest.mark.parametrize("path", ["cultures", "roles/empty", "tables/empty"])
def test_an_unexpected_folder_is_refused_when_empty(tmp_path: Path, path: str) -> None:
    target = copy_model(tmp_path)
    (target / path).mkdir()
    with fails(f"{path}: {EXTRA}"):
        read_model(target)


@pytest.mark.parametrize("path", ["tables/x.tmdl", "roles/x.tmdl"])
def test_a_folder_with_a_tmdl_name_is_refused(tmp_path: Path, path: str) -> None:
    target = copy_model(tmp_path)
    (target / path).mkdir()
    with fails(f"{path}: not a regular file"):
        read_model(target)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("model.tmdl", "Model.tmdl"),
        ("tables", "Tables"),
        ("roles", "ROLES"),
        ("tables/DimDate.tmdl", "tables/DimDate.TMDL"),
    ],
)
def test_a_name_in_another_letter_case_is_refused(
    tmp_path: Path, old: str, new: str
) -> None:
    target = copy_model(tmp_path)
    (target / old).rename(target / "moved")
    (target / "moved").rename(target / new)
    with fails(f"{new}: {EXTRA}"):
        read_model(target)


@pytest.mark.parametrize("name", ["tables", "roles"])
def test_a_linked_folder_is_refused(tmp_path: Path, name: str) -> None:
    target = copy_model(tmp_path)
    (target / name).rename(tmp_path / "outside")
    (target / name).symlink_to(tmp_path / "outside")
    with fails(f"{name}: is a symbolic link, not read"):
        read_model(target)


def test_an_extra_link_is_refused(tmp_path: Path) -> None:
    target = copy_model(tmp_path)
    (target / "other").symlink_to(tmp_path)
    with fails(f"other: {EXTRA}"):
        read_model(target)


def test_a_hostile_name_is_escaped_and_cut(tmp_path: Path) -> None:
    target = copy_model(tmp_path)
    (target / "tables" / ("a\x1b" + "b" * 100)).write_text("x", encoding="utf-8")
    with fails("tables/a\\x1b" + "b" * 74 + f" ...: {EXTRA}"):
        read_model(target)


def test_a_missing_definition_folder_is_a_clean_error(tmp_path: Path) -> None:
    with fails("gone: could not list the folder (No such file or directory)"):
        read_model(tmp_path / "gone")


def relation(name: str, column: str) -> str:
    return f"relationship {name}\n\tfromColumn: A.{column}\n\ttoColumn: B.k\n\n"


@pytest.mark.parametrize(
    ("first", "second"), [("r1", "r1"), ("r1", "R1"), ("'r1'", "r1")]
)
def test_a_repeated_relationship_name_is_refused(first: str, second: str) -> None:
    text = relation(first, "a") + relation(second, "b")
    shown = second.strip("'")
    with fails(f"r.tmdl: line 5: relationship '{shown}' appears twice"):
        parse_relationships(text, "r.tmdl")


def test_two_relationship_names_are_accepted() -> None:
    text = relation("r1", "a") + relation("r2", "b")
    assert len(parse_relationships(text, "r.tmdl")) == 2


def test_a_long_repeated_relationship_name_is_cut() -> None:
    name = "r" * 100
    shown = "r" * 76 + " ..."
    with fails(f"r.tmdl: line 5: relationship '{shown}' appears twice"):
        parse_relationships(relation(name, "a") + relation(name, "b"), "r.tmdl")


@pytest.mark.parametrize("name", ["tables", "roles"])
def test_too_many_files_in_a_folder_are_refused(tmp_path: Path, name: str) -> None:
    target = copy_model(tmp_path)
    have = len(list((target / name).iterdir()))
    for number in range(MAX_FILES - have + 1):
        (target / name / f"x{number}.tmdl").write_text("x", encoding="utf-8")
    with fails(f"{name}: more than {MAX_FILES} files"):
        read_model(target)


def test_the_file_cap_itself_is_read(tmp_path: Path) -> None:
    target = copy_model(tmp_path)
    tables = target / "tables"
    model = target / "model.tmdl"
    refs = []
    for number in range(MAX_FILES - len(list(tables.iterdir()))):
        name = f"x{number}"
        (tables / f"{name}.tmdl").write_text(f"table {name}\n", encoding="utf-8")
        refs.append(f"ref table {name}\n")
    model.write_text(model.read_text("utf-8") + "".join(refs), encoding="utf-8")
    assert len(read_model(target).tables) == MAX_FILES == 200


def test_a_linked_definition_folder_is_refused(tmp_path: Path) -> None:
    target = copy_model(tmp_path)
    link = tmp_path / "linked"
    link.symlink_to(target)
    with fails("linked: is a symbolic link, not read"):
        read_model(link)


def test_a_link_to_nothing_is_refused_as_a_link(tmp_path: Path) -> None:
    link = tmp_path / "linked"
    link.symlink_to(tmp_path / "gone")
    with fails("linked: is a symbolic link, not read"):
        read_model(link)


def test_a_dot_file_in_the_tables_folder_is_refused(tmp_path: Path) -> None:
    target = copy_model(tmp_path)
    (target / "tables" / ".DS_Store").write_text("x", encoding="utf-8")
    with fails(f"tables/.DS_Store: {EXTRA}"):
        read_model(target)


def test_a_long_top_level_name_is_cut_at_80_characters(tmp_path: Path) -> None:
    target = copy_model(tmp_path)
    (target / ("n" * 81)).write_text("x", encoding="utf-8")
    with fails("n" * 76 + f" ...: {EXTRA}"):
        read_model(target)


def test_a_second_data_category_with_another_value_is_refused() -> None:
    text = "table T\n\tdataCategory: Time\n\tdataCategory: Other\n"
    with fails("T.tmdl: line 3: dataCategory appears twice"):
        parse_table(text, "T.tmdl")


@pytest.mark.parametrize("path", ["tables/DimDate.tmdl", "roles/x.tmdl"])
@pytest.mark.parametrize(
    ("kind", "message"),
    [
        ("link", "is a symbolic link, not read"),
        ("pipe", "not a regular file"),
        ("bytes", "not valid UTF-8"),
    ],
)
def test_a_bad_file_is_named_by_its_relative_path(
    tmp_path: Path, path: str, kind: str, message: str
) -> None:
    target = copy_model(tmp_path)
    bad = target / path
    bad.parent.mkdir(exist_ok=True)
    bad.unlink(missing_ok=True)
    if kind == "link":
        bad.symlink_to(tmp_path / "gone")
    elif kind == "pipe":
        os.mkfifo(bad)
    else:
        bad.write_bytes(b"\xff")
    with fails(f"{path}: {message}"):
        read_model(target)


def test_a_parse_error_names_the_relative_path(tmp_path: Path) -> None:
    target = copy_model(tmp_path)
    (target / "tables" / "x.tmdl").write_text("nothing\n", encoding="utf-8")
    with pytest.raises(ValueError, match="^" + re.escape("tables/x.tmdl: ")):
        read_model(target)
