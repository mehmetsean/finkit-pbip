"""TMDL reader."""

import os
import re
from dataclasses import dataclass
from pathlib import Path

from finkit.readfile import FileTooLarge, find_file, plain, read_limited

MAX_BYTES = 5_000_000

TABLE_RE = re.compile(r"table ('[^']+'|\S+)")
MEASURE_RE = re.compile(r"\tmeasure ('[^']+'|[^ =']+) =(?: (.*))?")
COLUMN_RE = re.compile(r"\tcolumn ('[^']+'|\S+)")
PROPERTY_RE = re.compile(r"\t\t(\w+)(?:: (.*))?")
RELATION_RE = re.compile(r"relationship (\S+)")
PROP_RE = re.compile(r"\t(\w+): (\S+)")
DEFAULTS = {
    "fromCardinality": "many",
    "toCardinality": "one",
    "crossFilteringBehavior": "oneDirection",
    "isActive": "true",
}
ALLOWED: dict[str, tuple[str, ...]] = {
    "fromColumn": (),
    "toColumn": (),
    "fromCardinality": ("one", "many"),
    "toCardinality": ("one", "many"),
    "crossFilteringBehavior": ("oneDirection", "bothDirections", "automatic"),
    "isActive": ("true", "false"),
}


@dataclass(frozen=True)
class Column:
    name: str
    data_type: str
    format_string: str


@dataclass(frozen=True)
class Measure:
    name: str
    expression: str
    format_string: str
    hidden: bool


@dataclass(frozen=True)
class Table:
    name: str
    columns: tuple[Column, ...]
    measures: tuple[Measure, ...]


@dataclass(frozen=True)
class Relationship:
    from_column: str
    to_column: str
    from_cardinality: str
    to_cardinality: str
    direction: str
    active: bool


@dataclass(frozen=True)
class Model:
    tables: tuple[Table, ...]
    relationships: tuple[Relationship, ...]


def unquote(name: str) -> str:
    if name.startswith("'") and name.endswith("'"):
        return name[1:-1]
    return name


def _fail(file: str, number: int, message: str) -> ValueError:
    return ValueError(f"{plain(file)}: line {number}: {message}")


class _Item:
    def __init__(self, kind: str, name: str, lines: list[str]) -> None:
        self.kind = kind
        self.name = name
        self.lines = lines
        self.data_type = ""
        self.format_string = ""
        self.hidden = False


def _start(line: str) -> tuple[_Item | None, bool]:
    measure = MEASURE_RE.fullmatch(line)
    if measure is not None:
        first = measure.group(2)
        item = _Item("measure", unquote(measure.group(1)), [first] if first else [])
        return item, first is None
    column = COLUMN_RE.fullmatch(line)
    if column is not None:
        return _Item("column", unquote(column.group(1)), []), False
    return None, False


def _set(item: _Item, line: str) -> None:
    prop = PROPERTY_RE.fullmatch(line)
    if prop is None:
        return
    key, value = prop.group(1), prop.group(2) or ""
    if key == "formatString":
        item.format_string = value
    if key == "dataType":
        item.data_type = value
    if key == "isHidden":
        item.hidden = True


def parse_table(text: str, file: str) -> Table:
    lines = text.split("\n")
    found = TABLE_RE.fullmatch(lines[0])
    if found is None:
        raise _fail(file, 1, "expected a table line")
    items: list[_Item] = []
    current: _Item | None = None
    in_expression = False
    for number, line in enumerate(lines[1:], start=2):
        if line == "":
            in_expression = False
        elif not line.startswith("\t"):
            raise _fail(file, number, "unexpected text")
        elif in_expression and current is not None and line.startswith("\t\t\t"):
            current.lines.append(line[3:])
        elif not line.startswith("\t\t"):
            current, in_expression = _start(line)
            if current is not None:
                items.append(current)
        elif current is not None:
            in_expression = False
            _set(current, line)
    columns = tuple(
        Column(i.name, i.data_type, i.format_string)
        for i in items
        if i.kind == "column"
    )
    measures = []
    for item in items:
        if item.kind == "measure":
            if not item.lines:
                raise ValueError(
                    f"{plain(file)}: measure {ascii(item.name[:80])} is empty"
                )
            measures.append(
                Measure(
                    item.name, "\n".join(item.lines), item.format_string, item.hidden
                )
            )
    return Table(unquote(found.group(1)), columns, tuple(measures))


def _close(props: dict[str, str], file: str, number: int) -> Relationship:
    if "fromColumn" not in props or "toColumn" not in props:
        raise _fail(file, number, "relationship without both columns")
    return Relationship(
        props["fromColumn"],
        props["toColumn"],
        props.get("fromCardinality", DEFAULTS["fromCardinality"]),
        props.get("toCardinality", DEFAULTS["toCardinality"]),
        props.get("crossFilteringBehavior", DEFAULTS["crossFilteringBehavior"]),
        props.get("isActive", DEFAULTS["isActive"]) == "true",
    )


def parse_relationships(text: str, file: str) -> tuple[Relationship, ...]:
    result: list[Relationship] = []
    props: dict[str, str] | None = None
    lines = text.split("\n")
    for number, line in enumerate(lines, start=1):
        if line == "":
            continue
        if RELATION_RE.fullmatch(line):
            if props is not None:
                result.append(_close(props, file, number))
            props = {}
            continue
        found = PROP_RE.fullmatch(line)
        if found is None or props is None or found.group(1) not in ALLOWED:
            raise _fail(file, number, "unexpected text")
        key, value = found.group(1), found.group(2)
        if key in props:
            raise _fail(file, number, f"{key} appears twice")
        if ALLOWED[key] and value not in ALLOWED[key]:
            raise _fail(file, number, f"bad value for {key}")
        props[key] = value
    if props is not None:
        result.append(_close(props, file, len(lines)))
    return tuple(result)


def _read_text(path: Path) -> str:
    name = plain(path.name)
    try:
        raw = read_limited(find_file(path, True) or path, MAX_BYTES)
        return raw.decode("utf-8")
    except FileTooLarge:
        raise ValueError(f"{name}: file is larger than {MAX_BYTES} bytes") from None
    except UnicodeDecodeError:
        raise ValueError(f"{name}: not valid UTF-8") from None
    except OSError as e:
        raise ValueError(f"{name}: could not read the file ({e.strerror})") from None


def read_model(definition: Path) -> Model:
    folder = definition / "tables"
    try:
        with os.scandir(folder) as entries:
            names = sorted(e.name for e in entries if e.name.endswith(".tmdl"))
    except OSError as e:
        raise ValueError(f"tables: could not list the folder ({e.strerror})") from None
    tables = []
    for name in names:
        table = parse_table(_read_text(folder / name), name)
        if table.name + ".tmdl" != name:
            raise ValueError(
                f"{plain(name)}: table name {ascii(table.name[:80])} differs"
            )
        tables.append(table)
    relations = parse_relationships(
        _read_text(definition / "relationships.tmdl"), "relationships.tmdl"
    )
    return Model(tuple(tables), relations)
