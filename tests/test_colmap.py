import os
import re
import tempfile
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

import finkit.colmap as colmap
from finkit.colmap import load_column_map, parse_column_map
from finkit.readfile import plain


def write(tmp_path: Path, data: bytes) -> Path:
    path = tmp_path / "cm.json"
    path.write_bytes(data)
    return path


def fail(text: str, message: str) -> None:
    with pytest.raises(ValueError, match="^" + re.escape(message) + "$"):
        parse_column_map(text, "cm.json")


def test_valid_map(tmp_path: Path) -> None:
    text = '{"journal_lines": {"line_id": "Line", "debit_cents": "Dr"}, "vendors": {}}'
    result = load_column_map(write(tmp_path, text.encode()))
    assert result == {
        "journal_lines": {"line_id": "Line", "debit_cents": "Dr"},
        "vendors": {},
    }


def test_empty_object_is_valid() -> None:
    assert parse_column_map("{}", "cm.json") == {}


def test_not_utf8(tmp_path: Path) -> None:
    with pytest.raises(
        ValueError, match="^" + re.escape("cm.json: not valid UTF-8") + "$"
    ):
        load_column_map(write(tmp_path, b"\xff\xfe{}"))


def test_missing_file(tmp_path: Path) -> None:
    message = "cm.json: required file not found"
    with pytest.raises(ValueError, match="^" + re.escape(message) + "$"):
        load_column_map(tmp_path / "cm.json")


def test_file_too_large(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(colmap, "MAX_BYTES", 5)
    message = "cm.json: file is larger than 5 bytes"
    with pytest.raises(ValueError, match="^" + re.escape(message) + "$"):
        load_column_map(write(tmp_path, b'{"a": 1}'))


def test_symlink_not_read(tmp_path: Path) -> None:
    real = write(tmp_path, b"{}")
    link = tmp_path / "link.json"
    link.symlink_to(real)
    message = "link.json: is a symbolic link, not read"
    with pytest.raises(ValueError, match="^" + re.escape(message) + "$"):
        load_column_map(link)


def test_fifo_not_read(tmp_path: Path) -> None:
    path = tmp_path / "cm.json"
    os.mkfifo(path)
    with pytest.raises(
        ValueError, match="^" + re.escape("cm.json: not a regular file") + "$"
    ):
        load_column_map(path)


def test_folder_not_read(tmp_path: Path) -> None:
    (tmp_path / "cm.json").mkdir()
    with pytest.raises(
        ValueError, match="^" + re.escape("cm.json: not a regular file") + "$"
    ):
        load_column_map(tmp_path / "cm.json")


def test_size_limit_applies_to_what_is_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(colmap, "MAX_BYTES", 8)
    ok = write(tmp_path, b'{"a":  1}'[:8].ljust(8, b" "))
    with pytest.raises(
        ValueError,
        match="^" + re.escape("cm.json: not valid JSON, Expecting ',' delimiter") + "$",
    ):
        load_column_map(ok)
    write(tmp_path, b" " * 9)
    message = "cm.json: file is larger than 8 bytes"
    with pytest.raises(ValueError, match="^" + re.escape(message) + "$"):
        load_column_map(tmp_path / "cm.json")


def test_two_columns_one_source() -> None:
    text = '{"journal_lines": {"line_id": "X", "je_id": "X"}}'
    message = (
        "cm.json: table journal_lines: columns line_id and je_id "
        "read the same source column 'X'"
    )
    fail(text, message)


def test_mapped_name_equal_to_unmapped_column() -> None:
    text = '{"journal_lines": {"line_id": "je_id"}}'
    message = (
        "cm.json: table journal_lines: columns line_id and je_id "
        "read the same source column 'je_id'"
    )
    fail(text, message)


def test_swap_is_allowed() -> None:
    text = '{"journal_lines": {"line_id": "je_id", "je_id": "line_id"}}'
    assert parse_column_map(text, "cm.json")["journal_lines"]["je_id"] == "line_id"


def test_bad_json() -> None:
    fail(
        "{",
        "cm.json: not valid JSON, Expecting property name enclosed in double quotes",
    )


def test_bom_text() -> None:
    fail(
        chr(0xFEFF) + "{}",
        "cm.json: not valid JSON, Unexpected UTF-8 BOM (decode using utf-8-sig)",
    )


def test_too_deep() -> None:
    fail("[" * 200000, "cm.json: not valid JSON, nested too deep")


def test_huge_integer() -> None:
    fail("1" * 5000, "cm.json: not valid JSON, number too long")


def test_duplicate_top_key() -> None:
    fail(
        '{"vendors": {}, "vendors": {}}',
        "cm.json: not valid JSON, duplicate key 'vendors'",
    )


def test_duplicate_nested_key() -> None:
    text = '{"vendors": {"vendor_id": "a", "vendor_id": "b"}}'
    fail(text, "cm.json: not valid JSON, duplicate key 'vendor_id'")


def test_top_level_shape() -> None:
    fail("[]", "cm.json: top level must be an object")
    fail('"x"', "cm.json: top level must be an object")


def test_unknown_table() -> None:
    fail('{"nope": {}}', "cm.json: unknown table 'nope'")


def test_table_shape() -> None:
    fail('{"vendors": []}', "cm.json: table vendors must map to an object")


def test_unknown_column() -> None:
    fail('{"vendors": {"zzz": "a"}}', "cm.json: table vendors: unknown column 'zzz'")


def test_source_name_shape() -> None:
    message = "cm.json: table vendors: column vendor_id must map to a non-empty text"
    fail('{"vendors": {"vendor_id": 5}}', message)
    fail('{"vendors": {"vendor_id": ""}}', message)
    fail('{"vendors": {"vendor_id": {"a": 1}}}', message)


def test_source_name_too_long() -> None:
    long = "a" * 129
    message = (
        "cm.json: table vendors: column vendor_id "
        "maps to a name longer than 128 characters"
    )
    fail('{"vendors": {"vendor_id": "' + long + '"}}', message)
    ok = "a" * 128
    parsed = parse_column_map('{"vendors": {"vendor_id": "' + ok + '"}}', "cm.json")
    assert parsed["vendors"]["vendor_id"] == ok


def test_plain_escapes() -> None:
    assert plain("a\x1b[2Jbé") == "a\\x1b[2Jb\\xe9"


@given(st.text(max_size=300))
def test_random_text_only_value_error(text: str) -> None:
    try:
        parse_column_map(text, "cm.json")
    except ValueError:
        pass


@given(st.binary(max_size=300))
def test_random_bytes_only_value_error(data: bytes) -> None:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "cm.json"
        path.write_bytes(data)
        try:
            load_column_map(path)
        except ValueError:
            pass
