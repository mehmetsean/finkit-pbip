"""Column map."""

from pathlib import Path

from finkit.jsonread import parse_json
from finkit.readfile import FileTooLarge, cut, find_file, plain, read_limited
from finkit.tables import TABLES

ColumnMap = dict[str, dict[str, str]]

MAX_BYTES = 1_000_000
NAME_CAP = 128


def parse_column_map(text: str, name: str) -> ColumnMap:
    data = parse_json(text, name)
    if not isinstance(data, dict):
        raise ValueError(f"{name}: top level must be an object")
    result: ColumnMap = {}
    for table, columns in data.items():
        if table not in TABLES:
            raise ValueError(f"{name}: unknown table {ascii(cut(table))}")
        if not isinstance(columns, dict):
            raise ValueError(f"{name}: table {table} must map to an object")
        known = {field for field, _ in TABLES[table]}
        entry: dict[str, str] = {}
        for model_column, source in columns.items():
            if model_column not in known:
                raise ValueError(
                    f"{name}: table {table}: unknown column {ascii(cut(model_column))}"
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
        seen: dict[str, str] = {}
        for field, _ in TABLES[table]:
            source_name = entry.get(field, field)
            if source_name in seen:
                raise ValueError(
                    f"{name}: table {table}: columns {seen[source_name]} and "
                    f"{field} read the same source column {ascii(source_name)}"
                )
            seen[source_name] = field
        result[table] = entry
    return result


def load_column_map(path: Path) -> ColumnMap:
    name = plain(path.name)
    try:
        raw = read_limited(find_file(path, True) or path, MAX_BYTES)
        text = raw.decode("utf-8")
    except FileTooLarge:
        raise ValueError(f"{name}: file is larger than {MAX_BYTES} bytes") from None
    except UnicodeDecodeError:
        raise ValueError(f"{name}: not valid UTF-8") from None
    except OSError as e:
        raise ValueError(f"{name}: could not read the file ({e.strerror})") from None
    return parse_column_map(text, name)
