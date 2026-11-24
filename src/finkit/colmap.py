"""Column map."""

import json
from pathlib import Path
from typing import Any

from finkit.tables import TABLES

ColumnMap = dict[str, dict[str, str]]

MAX_BYTES = 1_000_000
NAME_CAP = 128


def plain(text: str) -> str:
    keep = (
        c if 32 <= ord(c) < 127 else c.encode("unicode_escape").decode() for c in text
    )
    return "".join(keep)


class DuplicateKeyError(ValueError):
    pass


def _pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise DuplicateKeyError(f"duplicate key {ascii(key[:80])}")
        out[key] = value
    return out


def parse_column_map(text: str, name: str) -> ColumnMap:
    try:
        data = json.loads(text, object_pairs_hook=_pairs)
    except json.JSONDecodeError as e:
        raise ValueError(f"{name}: not valid JSON, {e.msg}") from None
    except RecursionError:
        raise ValueError(f"{name}: not valid JSON, nested too deep") from None
    except DuplicateKeyError as e:
        raise ValueError(f"{name}: not valid JSON, {e}") from None
    except ValueError:
        raise ValueError(f"{name}: not valid JSON, number too long") from None
    if not isinstance(data, dict):
        raise ValueError(f"{name}: top level must be an object")
    result: ColumnMap = {}
    for table, columns in data.items():
        if table not in TABLES:
            raise ValueError(f"{name}: unknown table {ascii(table[:80])}")
        if not isinstance(columns, dict):
            raise ValueError(f"{name}: table {table} must map to an object")
        known = {field for field, _ in TABLES[table]}
        entry: dict[str, str] = {}
        for model_column, source in columns.items():
            if model_column not in known:
                raise ValueError(
                    f"{name}: table {table}: unknown column {ascii(model_column[:80])}"
                )
            if not isinstance(source, str) or source == "":
                raise ValueError(
                    f"{name}: table {table}: column {model_column} "
                    "must map to a non-empty text"
                )
            if len(source) > NAME_CAP:
                raise ValueError(
                    f"{name}: table {table}: column {model_column} "
                    f"maps to a name longer than {NAME_CAP} characters"
                )
            entry[model_column] = source
        result[table] = entry
    return result


def load_column_map(path: Path) -> ColumnMap:
    name = plain(path.name)
    try:
        if path.stat().st_size > MAX_BYTES:
            raise ValueError(f"{name}: file is larger than {MAX_BYTES} bytes")
        raw = path.read_bytes()
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError(f"{name}: not valid UTF-8") from None
    except OSError as e:
        raise ValueError(f"{name}: could not read the file ({e.strerror})") from None
    return parse_column_map(text, name)
