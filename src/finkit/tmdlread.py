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
PARTITION_RE = re.compile(r"\tpartition ('[^']+'|\S+) = (\w+)")
TABLE_PROP_RE = re.compile(r"\t(dataCategory): (\S+)")
PROPERTY_RE = re.compile(r"\t\t(\w+)(?:: (.+))?")
RELATION_RE = re.compile(r"relationship (\S+)")
PROP_RE = re.compile(r"\t(\w+): (\S+)")
HEAD_RE = re.compile(r"(model|database) (\S+)")
REF_RE = re.compile(r"ref table ('[^']+'|\S+)")
EXPRESSION_RE = re.compile(r"expression (\S+) = (.*)")
FLAGS = {"isHidden", "isKey"}
VALUED = {
    "dataType",
    "formatString",
    "summarizeBy",
    "sourceColumn",
    "displayFolder",
    "description",
}
MEASURE_KEYS = {"formatString", "isHidden", "displayFolder", "description"}
COLUMN_KEYS = VALUED | FLAGS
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
    summarize_by: str = ""
    source: str = ""
    hidden: bool = False
    key: bool = False


@dataclass(frozen=True)
class Measure:
    name: str
    expression: str
    format_string: str
    hidden: bool


@dataclass(frozen=True)
class Partition:
    name: str
    kind: str
    mode: str
    source: str


@dataclass(frozen=True)
class Table:
    name: str
    columns: tuple[Column, ...]
    measures: tuple[Measure, ...]
    partitions: tuple[Partition, ...] = ()
    properties: tuple[str, ...] = ()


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
    settings: tuple[str, ...] = ()
    parameters: tuple[str, ...] = ()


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
        self.props: dict[str, str] = {}
        self.kind_text = ""
        self.in_source = False


def _start(line: str) -> tuple[_Item | None, bool]:
    measure = MEASURE_RE.fullmatch(line)
    if measure is not None:
        first = measure.group(2)
        item = _Item("measure", unquote(measure.group(1)), [first] if first else [])
        return item, first is None
    column = COLUMN_RE.fullmatch(line)
    if column is not None:
        return _Item("column", unquote(column.group(1)), []), False
    part = PARTITION_RE.fullmatch(line)
    if part is not None:
        item = _Item("partition", unquote(part.group(1)), [])
        item.kind_text = part.group(2)
        return item, False
    return None, False


def _set(item: _Item, line: str, file: str, number: int) -> None:
    if item.kind == "partition":
        if line == "\t\tsource =":
            item.in_source = True
            return
        found = re.fullmatch(r"\t\tmode: (\w+)", line)
        if found is None or item.props:
            raise _fail(file, number, "unexpected text")
        item.props["mode"] = found.group(1)
        return
    prop = PROPERTY_RE.fullmatch(line)
    allowed = MEASURE_KEYS if item.kind == "measure" else COLUMN_KEYS
    if prop is None or prop.group(1) not in allowed:
        raise _fail(file, number, "unexpected text")
    key, value = prop.group(1), prop.group(2)
    if (key in FLAGS) != (value is None):
        raise _fail(file, number, f"wrong form for {key}")
    if key in item.props:
        raise _fail(file, number, f"{key} appears twice")
    item.props[key] = value or "true"


def parse_table(text: str, file: str) -> Table:
    lines = text.split("\n")
    found = TABLE_RE.fullmatch(lines[0])
    if found is None:
        raise _fail(file, 1, "expected a table line")
    items: list[_Item] = []
    properties: list[str] = []
    current: _Item | None = None
    in_expression = False
    for number, line in enumerate(lines[1:], start=2):
        depth = len(line) - len(line.lstrip("\t"))
        if line == "":
            in_expression = False
        elif depth == 0:
            raise _fail(file, number, "unexpected text")
        elif depth == 1 and line.startswith("\t///"):
            continue
        elif depth == 1:
            current, in_expression = _start(line)
            prop = TABLE_PROP_RE.fullmatch(line)
            if current is not None:
                items.append(current)
            elif prop is not None:
                properties.append(f"{prop.group(1)}: {prop.group(2)}")
            else:
                raise _fail(file, number, "unexpected text")
        elif current is None:
            raise _fail(file, number, "unexpected text")
        elif depth == 2:
            in_expression = False
            _set(current, line, file, number)
        elif in_expression:
            current.lines.append(line[3:])
        elif current.kind == "partition" and current.in_source:
            current.lines.append(line.strip())
        else:
            raise _fail(file, number, "unexpected text")
    return _build(found.group(1), items, properties, file)


def _build(name: str, items: list[_Item], properties: list[str], file: str) -> Table:
    columns: list[Column] = []
    measures: list[Measure] = []
    partitions: list[Partition] = []
    seen: set[tuple[str, str]] = set()
    for item in items:
        if (item.kind, item.name) in seen:
            raise ValueError(
                f"{plain(file)}: {item.kind} {ascii(item.name[:80])} appears twice"
            )
        seen.add((item.kind, item.name))
        if item.kind == "measure":
            if not item.lines:
                raise ValueError(
                    f"{plain(file)}: measure {ascii(item.name[:80])} is empty"
                )
            measures.append(
                Measure(
                    item.name,
                    "\n".join(item.lines),
                    item.props.get("formatString", ""),
                    "isHidden" in item.props,
                )
            )
        elif item.kind == "column":
            p = item.props
            columns.append(
                Column(
                    item.name,
                    p.get("dataType", ""),
                    p.get("formatString", ""),
                    p.get("summarizeBy", ""),
                    p.get("sourceColumn", ""),
                    "isHidden" in p,
                    "isKey" in p,
                )
            )
        else:
            partitions.append(
                Partition(
                    item.name,
                    item.kind_text,
                    item.props.get("mode", ""),
                    " ".join(" ".join(item.lines).split()),
                )
            )
    return Table(
        unquote(name),
        tuple(columns),
        tuple(measures),
        tuple(partitions),
        tuple(properties),
    )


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


def parse_head(
    text: str, file: str, word: str
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    settings: list[str] = []
    refs: list[str] = []
    lines = text.split("\n")
    found = HEAD_RE.fullmatch(lines[0])
    if found is None or found.group(1) != word:
        raise _fail(file, 1, f"expected a {word} line")
    for number, line in enumerate(lines[1:], start=2):
        prop = PROP_RE.fullmatch(line)
        ref = REF_RE.fullmatch(line)
        if line == "":
            continue
        if prop is not None:
            settings.append(f"{word} {prop.group(1)}: {prop.group(2)}")
        elif ref is not None and word == "model":
            refs.append(unquote(ref.group(1)))
        else:
            raise _fail(file, number, "unexpected text")
    return tuple(settings), tuple(refs)


def parse_parameters(text: str, file: str) -> tuple[str, ...]:
    result = []
    for number, line in enumerate(text.split("\n"), start=1):
        found = EXPRESSION_RE.fullmatch(line)
        if line == "":
            continue
        if found is None:
            raise _fail(file, number, "unexpected text")
        value = found.group(2)
        meta = value.split(" meta ", 1)[1] if " meta " in value else ""
        result.append(f"{found.group(1)} | {meta}")
    return tuple(result)


def _first_repeat(names: list[str]) -> str | None:
    seen: set[str] = set()
    for name in names:
        if name in seen:
            return name
        seen.add(name)
    return None


def check_unique(model: Model) -> None:
    tables = [t.name for t in model.tables]
    measures = [m.name for t in model.tables for m in t.measures]
    relations = [f"{r.from_column} -> {r.to_column}" for r in model.relationships]
    for label, names in (
        ("table", tables),
        ("measure", measures),
        ("relationship", relations),
    ):
        again = _first_repeat(names)
        if again is not None:
            raise ValueError(f"model: {label} {ascii(again[:80])} appears twice")
    for table in model.tables:
        again = _first_repeat([c.name for c in table.columns])
        if again is not None:
            raise ValueError(
                f"model: column {ascii(again[:80])} appears twice in "
                f"{ascii(table.name[:80])}"
            )


def _read_text(path: Path) -> str:
    name = plain(path.name)
    try:
        raw = read_limited(find_file(path, True) or path, MAX_BYTES)
        return raw.decode("utf-8").replace("\r\n", "\n")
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
    settings, refs = parse_head(
        _read_text(definition / "model.tmdl"), "model.tmdl", "model"
    )
    more, _ = parse_head(
        _read_text(definition / "database.tmdl"), "database.tmdl", "database"
    )
    parameters = parse_parameters(
        _read_text(definition / "expressions.tmdl"), "expressions.tmdl"
    )
    if sorted(refs) != sorted(t.name for t in tables):
        raise ValueError("model.tmdl: the ref table lines differ from the table files")
    model = Model(tuple(tables), relations, (*settings, *more), parameters)
    check_unique(model)
    return model
