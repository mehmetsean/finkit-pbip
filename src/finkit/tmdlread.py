"""TMDL reader."""

import os
import re
from dataclasses import dataclass
from itertools import islice
from pathlib import Path

from finkit.calcgroup import check_format_string, columns_of, parse_calculation
from finkit.fieldparam import METADATA, parse_rows, refuse, shown_target
from finkit.mquery import Query, check_queries, check_query
from finkit.readfile import (
    FileTooLarge,
    cut,
    find_file,
    kind_of,
    plain,
    read_limited,
    refuse_link,
)
from finkit.rolefilter import parse_filter

MAX_BYTES = 5_000_000
MAX_FILES = 200
MAX_TOTAL = 20_000_000
MAX_NAME = 100
MAX_VALUE = 100
MAX_META = 300
TOP_FILES = (
    "database.tmdl",
    "expressions.tmdl",
    "model.tmdl",
    "relationships.tmdl",
)
TOP_FOLDERS = ("tables", "roles")

NAME = r"(?:'[^']+'|[^\s'.=:]+)"
NAME_RE = re.compile(NAME)
END_RE = re.compile(rf"({NAME})\.({NAME})")
PARTITION_KINDS = ("m", "calculated")
VALUE_KEYS = {"dataType", "formatString", "summarizeBy", "sourceColumn"}
DESCRIPTION = (
    "a /// line is accepted only directly before a column, measure or partition"
)
TABLE_RE = re.compile(r"table ('[^']+'|\S+)")
MEASURE_RE = re.compile(r"\tmeasure ('[^']+'|[^ =']+) =(?: (.*))?")
COLUMN_RE = re.compile(r"\tcolumn ('[^']+'|\S+)")
PARTITION_RE = re.compile(r"\tpartition ('[^']+'|\S+) = (\w+)")
TABLE_PROP_RE = re.compile(r"\t(dataCategory): (\S+)")
PROPERTY_RE = re.compile(r"\t\t(\w+)(?:: (.+))?")
RELATION_RE = re.compile(r"relationship (\S+)")
PROP_RE = re.compile(r"\t(\w+): (\S+)")
END_PROP_RE = re.compile(r"\t(\w+): ((?:'[^'\t]*'|[^\s'])+)")
HEAD_RE = re.compile(r"(model|database) (\S+)")
GROUP_LINE = "\tcalculationGroup"
PRECEDENCE_RE = re.compile(r"\t\tprecedence: (0|[1-9][0-9]{0,3})")
ITEM_RE = re.compile(r"\t\tcalculationItem ([A-Za-z][A-Za-z0-9_]*) = (\S.*)")
FORMAT_LINE_RE = re.compile(r"\t\t\tformatStringDefinition = (\S.*)")
MAX_ITEMS = 50
MAX_ITEM_NAME = 100
MAX_GROUPS = 10
DISCOURAGE = "discourageImplicitMeasures"
CALCULATED = "calculated"
MAX_FIELDS = 10
SOURCE_INDENT = "\t\t\t\t"
RELATED_LINE = "\t\trelatedColumnDetails"
METADATA_LINE = "\t\textendedProperty ParameterMetadata ="
GROUP_BY_RE = re.compile(r"\t\t\tgroupByColumn: (.+)")
METADATA_BLOCK = [SOURCE_INDENT + x for x in METADATA]
METADATA_TEXT = "ParameterMetadata version 3 kind 2"
GROUP_COLUMNS = (
    ("Name", "string", "", "none", "Name", False, False, "Ordinal"),
    ("Ordinal", "int64", "0", "none", "Ordinal", True, False, ""),
)
REF_RE = re.compile(r"ref (table|role) ('[^']+'|\S+)")
ROLE_RE = re.compile(r"role ([A-Za-z][A-Za-z0-9_]*)")
PERMISSION_RE = re.compile(r"\ttablePermission ('[^']+'|[^ =']+) = (.+)")
READ_LINE = "\tmodelPermission: read"
EXPRESSION_RE = re.compile(r"expression (\S+) =(?: (.+))?")
BODY_INDENT = "\t\t"
FLAGS = {"isHidden", "isKey"}
VALUED = {
    "dataType",
    "formatString",
    "summarizeBy",
    "sourceColumn",
    "sortByColumn",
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
    sort_by: str = ""
    group_by: str = ""
    metadata: str = ""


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
class CalcItem:
    name: str
    expression: str
    format_string: str = ""


@dataclass(frozen=True)
class CalcGroup:
    precedence: int
    items: tuple[CalcItem, ...]


@dataclass(frozen=True)
class Table:
    name: str
    columns: tuple[Column, ...]
    measures: tuple[Measure, ...]
    partitions: tuple[Partition, ...] = ()
    properties: tuple[str, ...] = ()
    group: CalcGroup | None = None


@dataclass(frozen=True)
class Relationship:
    from_column: str
    to_column: str
    from_cardinality: str
    to_cardinality: str
    direction: str
    active: bool


@dataclass(frozen=True)
class Permission:
    table: str
    filter: str


@dataclass(frozen=True)
class Role:
    name: str
    permissions: tuple[Permission, ...]


@dataclass(frozen=True)
class Model:
    tables: tuple[Table, ...]
    relationships: tuple[Relationship, ...]
    settings: tuple[str, ...] = ()
    parameters: tuple[str, ...] = ()
    roles: tuple[Role, ...] = ()
    queries: tuple[Query, ...] = ()


def fold(name: str) -> str:
    return name.lower() if name.isascii() else name


def unquote(name: str) -> str:
    if NAME_RE.fullmatch(name) is None:
        raise ValueError(f"name {_shown(name)} must be in single quotes")
    inner = name[1:-1] if name.startswith("'") else name
    plain_text = inner.isascii() and inner.isprintable() and "|" not in inner
    if not plain_text or inner != inner.strip():
        raise ValueError(
            f"name {_shown(inner)} must be printable ASCII with no | and no space "
            "at either end"
        )
    if len(inner) > MAX_NAME:
        raise ValueError(f"name is longer than {MAX_NAME} characters")
    return inner


def check_value(key: str, value: str, limit: int = MAX_VALUE) -> None:
    if len(value) > limit:
        raise ValueError(f"{_shown(key)} is longer than {limit} characters")
    if "|" in value and key in VALUE_KEYS:
        raise ValueError(f"{_shown(key)} cannot hold the character |")


def split_end(end: str) -> tuple[str, str]:
    found = END_RE.fullmatch(end)
    if found is None:
        raise ValueError(f"relationship end {_shown(end)} is not table.column")
    return unquote(found.group(1)), unquote(found.group(2))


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
        self.raw: list[str] = []
        self.blocks: dict[str, list[str]] = {}
        self.open: str | None = None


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
        if part.group(2) not in PARTITION_KINDS:
            raise ValueError(
                f"partition kind must be m or calculated: {_shown(part.group(2))}"
            )
        item = _Item("partition", unquote(part.group(1)), [])
        item.kind_text = part.group(2)
        return item, False
    return None, False


def _set(item: _Item, line: str, file: str, number: int) -> None:
    if item.kind == "partition":
        if line == "\t\tsource =":
            if item.in_source:
                raise _fail(file, number, "source appears twice")
            if "mode" not in item.props:
                raise _fail(file, number, "mode must come before source")
            item.in_source = True
            return
        found = re.fullmatch(r"\t\tmode: (\w+)", line)
        if found is None or item.props:
            raise _fail(file, number, "unexpected text")
        try:
            check_value("mode", found.group(1))
        except ValueError as e:
            raise _fail(file, number, str(e)) from None
        item.props["mode"] = found.group(1)
        return
    item.open = None
    if item.kind == "column" and line in (RELATED_LINE, METADATA_LINE):
        if line in item.blocks:
            raise _fail(file, number, f"{line.split()[0]} appears twice")
        item.blocks[line] = []
        item.open = line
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
    try:
        if key in VALUE_KEYS:
            check_value(key, value)
        if key == "sortByColumn":
            unquote(value)
    except ValueError as e:
        raise _fail(file, number, str(e)) from None
    item.props[key] = value or "true"


def _check_item_name(name: str) -> None:
    if len(name) > MAX_ITEM_NAME:
        raise ValueError(
            f"calculation item name is longer than {MAX_ITEM_NAME} characters"
        )


class _Group:
    def __init__(self) -> None:
        self.precedence: int | None = None
        self.items: list[CalcItem] = []

    def add(self, line: str, depth: int, file: str, number: int) -> None:
        if line.lstrip("\t").startswith("ordinal"):
            raise _fail(
                file,
                number,
                "ordinal lines are not accepted, the order of the items is the order",
            )
        precedence = PRECEDENCE_RE.fullmatch(line)
        if depth == 2 and precedence is not None:
            if self.precedence is not None:
                raise _fail(file, number, "precedence appears twice")
            if self.items:
                raise _fail(file, number, "precedence must come before the items")
            self.precedence = int(precedence.group(1))
            return
        item = ITEM_RE.fullmatch(line)
        if depth == 2 and item is not None:
            self._item(item.group(1), item.group(2), file, number)
            return
        shown = FORMAT_LINE_RE.fullmatch(line)
        if depth == 3 and shown is not None:
            self._format(shown.group(1), file, number)
            return
        raise _fail(file, number, "unexpected text")

    def _item(self, name: str, expression: str, file: str, number: int) -> None:
        if len(self.items) == MAX_ITEMS:
            raise _fail(file, number, f"more than {MAX_ITEMS} calculation items")
        if any(x.name.casefold() == name.casefold() for x in self.items):
            raise _fail(file, number, f"calculation item {_shown(name)} appears twice")
        try:
            _check_item_name(name)
            parse_calculation(expression)
        except ValueError as e:
            raise _fail(file, number, str(e)) from None
        self.items.append(CalcItem(name, expression))

    def _format(self, text: str, file: str, number: int) -> None:
        if not self.items:
            raise _fail(file, number, "formatStringDefinition has no item")
        last = self.items[-1]
        if last.format_string:
            raise _fail(file, number, "formatStringDefinition appears twice")
        try:
            check_format_string(text)
        except ValueError as e:
            raise _fail(file, number, str(e)) from None
        self.items[-1] = CalcItem(last.name, last.expression, text)

    def close(self, file: str) -> CalcGroup:
        if self.precedence is None:
            raise ValueError(f"{plain(file)}: calculation group has no precedence")
        if not self.items:
            raise ValueError(f"{plain(file)}: calculation group has no items")
        return CalcGroup(self.precedence, tuple(self.items))


def _is_object(line: str) -> bool:
    return any(x.fullmatch(line) for x in (MEASURE_RE, COLUMN_RE, PARTITION_RE))


def parse_table(text: str, file: str) -> Table:
    lines = text.split("\n")
    found = TABLE_RE.fullmatch(lines[0])
    if found is None:
        raise _fail(file, 1, "expected a table line")
    try:
        name = unquote(found.group(1))
    except ValueError as e:
        raise _fail(file, 1, str(e)) from None
    items: list[_Item] = []
    properties: list[str] = []
    current: _Item | None = None
    in_expression = False
    group: _Group | None = None
    in_group = False
    described = 0
    for number, line in enumerate(lines[1:], start=2):
        depth = len(line) - len(line.lstrip("\t"))
        note = depth == 1 and line.startswith("\t///")
        if described and not note:
            if not _is_object(line):
                raise _fail(file, described, DESCRIPTION)
            described = 0
        if line == "":
            in_expression = False
            if current is not None:
                current.open = None
                if current.in_source and current.kind_text == CALCULATED:
                    current.raw.append(line)
        elif depth == 0:
            raise _fail(file, number, "unexpected text")
        elif note:
            described, current = number, None
            in_expression = in_group = False
        elif line == GROUP_LINE:
            if group is not None:
                raise _fail(file, number, "calculationGroup appears twice")
            group, in_group, current = _Group(), True, None
        elif in_group and group is not None and depth > 1:
            group.add(line, depth, file, number)
        elif depth == 1:
            in_group = False
            try:
                current, in_expression = _start(line)
            except ValueError as e:
                raise _fail(file, number, str(e)) from None
            prop = TABLE_PROP_RE.fullmatch(line)
            if current is not None:
                items.append(current)
            elif prop is not None:
                if any(x.startswith(f"{prop.group(1)}: ") for x in properties):
                    raise _fail(file, number, f"{prop.group(1)} appears twice")
                try:
                    check_value(prop.group(1), prop.group(2))
                except ValueError as e:
                    raise _fail(file, number, str(e)) from None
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
        elif current.open is not None:
            current.blocks[current.open].append(line)
        elif current.kind == "partition" and current.in_source:
            current.lines.append(line.strip())
            current.raw.append(line)
        else:
            raise _fail(file, number, "unexpected text")
    if described:
        raise _fail(file, described, DESCRIPTION)
    closed = None if group is None else group.close(file)
    return _build(name, items, properties, closed, file)


def _details(item: _Item, file: str) -> tuple[str, str]:
    group_by = ""
    related = item.blocks.get(RELATED_LINE)
    if related is not None:
        found = GROUP_BY_RE.fullmatch(related[0]) if len(related) == 1 else None
        if found is None:
            raise refuse(f"{plain(file)}: relatedColumnDetails needs one groupByColumn")
        try:
            group_by = unquote(found.group(1))
        except ValueError as e:
            raise refuse(f"{plain(file)}: {e}") from None
    metadata = item.blocks.get(METADATA_LINE)
    if metadata is None:
        return group_by, ""
    if metadata != METADATA_BLOCK:
        raise refuse(f"{plain(file)}: ParameterMetadata must be version 3 and kind 2")
    return group_by, METADATA_TEXT


def _source(item: _Item) -> str:
    if item.kind_text != CALCULATED:
        return " ".join(" ".join(item.lines).split())
    lines = list(item.raw)
    while lines and lines[-1] == "":
        lines.pop()
    return "\n".join(x.removeprefix(SOURCE_INDENT) for x in lines)


def _build(
    name: str,
    items: list[_Item],
    properties: list[str],
    group: CalcGroup | None,
    file: str,
) -> Table:
    columns: list[Column] = []
    measures: list[Measure] = []
    partitions: list[Partition] = []
    seen: set[tuple[str, str]] = set()
    for item in items:
        if (item.kind, fold(item.name)) in seen:
            raise ValueError(
                f"{plain(file)}: {item.kind} {ascii(cut(item.name))} appears twice"
            )
        seen.add((item.kind, fold(item.name)))
        if item.kind == "measure":
            if not item.lines:
                raise ValueError(
                    f"{plain(file)}: measure {ascii(cut(item.name))} is empty"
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
                    unquote(p["sortByColumn"]) if "sortByColumn" in p else "",
                    *_details(item, file),
                )
            )
        else:
            partitions.append(
                Partition(
                    item.name,
                    item.kind_text,
                    item.props.get("mode", ""),
                    _source(item),
                )
            )
    table = Table(
        name,
        tuple(columns),
        tuple(measures),
        tuple(partitions),
        tuple(properties),
        group,
    )
    for part in table.partitions:
        if part.kind == CALCULATED:
            try:
                parse_rows(part.source)
            except ValueError as e:
                raise ValueError(f"{plain(file)}: {e}") from None
    return table


def is_field(table: Table) -> bool:
    return any(p.kind == CALCULATED for p in table.partitions) or any(
        c.group_by or c.metadata for c in table.columns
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
    names: set[str] = set()
    lines = text.split("\n")
    for number, line in enumerate(lines, start=1):
        if line == "":
            continue
        head = RELATION_RE.fullmatch(line)
        if head is not None:
            try:
                name = unquote(head.group(1))
            except ValueError as e:
                raise _fail(file, number, str(e)) from None
            if fold(name) in names:
                raise _fail(file, number, f"relationship {_shown(name)} appears twice")
            names.add(fold(name))
            if props is not None:
                result.append(_close(props, file, number))
            props = {}
            continue
        found = PROP_RE.fullmatch(line) or END_PROP_RE.fullmatch(line)
        if found is None or props is None or found.group(1) not in ALLOWED:
            raise _fail(file, number, "unexpected text")
        key, value = found.group(1), found.group(2)
        if key in props:
            raise _fail(file, number, f"{key} appears twice")
        if ALLOWED[key] and value not in ALLOWED[key]:
            raise _fail(file, number, f"bad value for {key}")
        if not ALLOWED[key]:
            try:
                split_end(value)
            except ValueError as e:
                raise _fail(file, number, str(e)) from None
        props[key] = value
    if props is not None:
        result.append(_close(props, file, len(lines)))
    return tuple(result)


def parse_role(text: str, file: str) -> Role:
    lines = text.split("\n")
    found = ROLE_RE.fullmatch(lines[0])
    if found is None:
        raise _fail(file, 1, "expected a role line")
    if len(found.group(1)) > MAX_NAME:
        raise _fail(file, 1, f"name is longer than {MAX_NAME} characters")
    if lines[1:2] != [READ_LINE]:
        raise _fail(file, 2, "expected modelPermission: read")
    permissions: list[Permission] = []
    for number, line in enumerate(lines[2:], start=3):
        item = PERMISSION_RE.fullmatch(line)
        if line == "":
            continue
        if item is None:
            raise _fail(file, number, "unexpected text")
        try:
            parse_filter(item.group(2))
            table = unquote(item.group(1))
        except ValueError as e:
            raise _fail(file, number, str(e)) from None
        permissions.append(Permission(table, item.group(2)))
    return Role(found.group(1), tuple(permissions))


def parse_head(
    text: str, file: str, word: str
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    settings: list[str] = []
    refs: dict[str, list[str]] = {"table": [], "role": []}
    keys: set[str] = set()
    lines = text.split("\n")
    found = HEAD_RE.fullmatch(lines[0])
    if found is None or found.group(1) != word:
        raise _fail(file, 1, f"expected a {word} line")
    for number, line in enumerate(lines[1:], start=2):
        prop = PROP_RE.fullmatch(line)
        ref = REF_RE.fullmatch(line)
        if line == "":
            continue
        flag = line == f"\t{DISCOURAGE}" and word == "model"
        if flag or prop is not None:
            key = DISCOURAGE if prop is None else prop.group(1)
            if fold(key) in keys:
                raise _fail(file, number, f"{_shown(key)} appears twice")
            keys.add(fold(key))
            try:
                check_value("key", key, MAX_NAME)
                if prop is not None:
                    check_value(key, prop.group(2))
            except ValueError as e:
                raise _fail(file, number, str(e)) from None
        if flag:
            settings.append(f"{word} {DISCOURAGE}")
        elif prop is not None:
            settings.append(f"{word} {prop.group(1)}: {prop.group(2)}")
        elif ref is not None and word == "model":
            try:
                refs[ref.group(1)].append(unquote(ref.group(2)))
            except ValueError as e:
                raise _fail(file, number, str(e)) from None
        else:
            raise _fail(file, number, "unexpected text")
    return tuple(settings), tuple(refs["table"]), tuple(refs["role"])


def parse_expressions(
    text: str, file: str
) -> tuple[tuple[str, ...], tuple[Query, ...]]:
    parameters: list[str] = []
    queries: list[Query] = []
    open_query: tuple[str, list[str]] | None = None
    for number, line in enumerate(text.split("\n"), start=1):
        if open_query is not None and line.startswith(BODY_INDENT):
            open_query[1].append(line[len(BODY_INDENT) :])
            continue
        if open_query is not None:
            queries.append(Query(open_query[0], "\n".join(open_query[1])))
            open_query = None
        found = EXPRESSION_RE.fullmatch(line)
        if line == "":
            continue
        if found is None:
            raise _fail(file, number, "unexpected text")
        name, value = found.group(1), found.group(2)
        try:
            if name.startswith("'"):
                raise ValueError("a quoted expression name is not accepted")
            unquote(name)
        except ValueError as e:
            raise _fail(file, number, str(e)) from None
        if value is None:
            open_query = (found.group(1), [])
            continue
        if " meta [" not in value:
            raise _fail(file, number, "a parameter line needs a meta clause")
        meta = value.split(" meta ", 1)[1]
        try:
            check_value("meta", meta, MAX_META)
        except ValueError as e:
            raise _fail(file, number, str(e)) from None
        parameters.append(f"{found.group(1)} | {meta}")
    if open_query is not None:
        queries.append(Query(open_query[0], "\n".join(open_query[1])))
    return tuple(parameters), tuple(queries)


def _first_repeat(names: list[str]) -> str | None:
    seen: set[str] = set()
    for name in names:
        if fold(name) in seen:
            return name
        seen.add(fold(name))
    return None


def check_unique(model: Model) -> None:
    tables = [t.name for t in model.tables]
    measures = [m.name for t in model.tables for m in t.measures]
    relations = [f"{r.from_column} -> {r.to_column}" for r in model.relationships]
    for label, names in (
        ("table", tables),
        ("measure", measures),
        ("relationship", relations),
        ("role", [r.name for r in model.roles]),
        ("parameter", [p.split(" | ", 1)[0] for p in model.parameters]),
    ):
        again = _first_repeat(names)
        if again is not None:
            raise ValueError(f"model: {label} {ascii(cut(again))} appears twice")
    for table in model.tables:
        again = _first_repeat([c.name for c in table.columns])
        if again is not None:
            raise ValueError(
                f"model: column {ascii(cut(again))} appears twice in "
                f"{ascii(cut(table.name))}"
            )


def _shown(text: str) -> str:
    return ascii(cut(text))


def check_roles(model: Model) -> None:
    tables = {t.name for t in model.tables}
    groups = {t.name for t in model.tables if t.group is not None}
    fields = {t.name for t in model.tables if is_field(t)}
    types = {(t.name, c.name): c.data_type for t in model.tables for c in t.columns}
    for role in model.roles:
        start = f"role {_shown(role.name)}"
        again = _first_repeat([p.table for p in role.permissions])
        if again is not None:
            raise ValueError(f"{start}: table {_shown(again)} appears twice")
        for p in role.permissions:
            if p.table not in tables:
                raise ValueError(
                    f"{start}: table {_shown(p.table)} is not in the model"
                )
            if p.table in groups:
                raise ValueError(
                    f"{start}: table {_shown(p.table)} is a calculation group"
                )
            if p.table in fields:
                raise refuse(f"{start}: table {_shown(p.table)} is a field parameter")
            for column, _ in parse_filter(p.filter).terms:
                name = _shown(f"{p.table}.{column}")
                if (p.table, column) not in types:
                    raise ValueError(f"{start}: column {name} is not in the model")
                if types[(p.table, column)] != "string":
                    raise ValueError(f"{start}: column {name} is not a text column")


def _column_facts(c: Column) -> tuple[str, str, str, str, str, bool, bool, str]:
    return (
        c.name,
        c.data_type,
        c.format_string,
        c.summarize_by,
        c.source,
        c.hidden,
        c.key,
        c.sort_by,
    )


def _check_group(
    table: Table,
    group: CalcGroup,
    tables: set[str],
    types: dict[tuple[str, str], str],
) -> None:
    start = f"calculation group {_shown(table.name)}"
    if table.measures or table.partitions or table.properties:
        raise ValueError(f"{start}: only the Name and Ordinal columns are accepted")
    if tuple(_column_facts(c) for c in table.columns) != GROUP_COLUMNS:
        raise ValueError(f"{start}: only the Name and Ordinal columns are accepted")
    again = _first_repeat([x.name for x in group.items])
    if again is not None:
        raise ValueError(f"{start}: item {_shown(again)} appears twice")
    for item in group.items:
        _check_item_name(item.name)
        where = f"{start}: item {_shown(item.name)}"
        if item.format_string:
            check_format_string(item.format_string)
        for name, column in columns_of(parse_calculation(item.expression)):
            shown = _shown(f"{name}.{column}")
            if name not in tables:
                raise ValueError(f"{where}: table {_shown(name)} is not in the model")
            if (name, column) not in types:
                raise ValueError(f"{where}: column {shown} is not in the model")
            if types[(name, column)] != "dateTime":
                raise ValueError(f"{where}: column {shown} is not a date column")


def _linked(model: Model, tables: set[str]) -> str | None:
    for r in model.relationships:
        for end in (r.from_column, r.to_column):
            if fold(split_end(end)[0]) in tables:
                return _shown(f"{r.from_column} -> {r.to_column}")
    return None


def _check_group_links(model: Model, groups: set[str]) -> None:
    shown = _linked(model, groups)
    if shown is not None:
        raise ValueError(
            f"relationship {shown}: a calculation group table cannot "
            "have a relationship"
        )


def check_calc_groups(model: Model) -> None:
    for table in model.tables:
        names = {c.name for c in table.columns}
        for c in table.columns:
            if c.sort_by and c.sort_by not in names:
                raise ValueError(
                    f"table {_shown(table.name)}: sortByColumn "
                    f"{_shown(c.sort_by)} is not a column of the table"
                )
    groups = [(t, t.group) for t in model.tables if t.group is not None]
    if groups and f"model {DISCOURAGE}" not in model.settings:
        raise ValueError(f"model: a calculation group needs {DISCOURAGE}")
    if len(groups) > MAX_GROUPS:
        raise ValueError(f"model: more than {MAX_GROUPS} calculation groups")
    again = _first_repeat([str(g.precedence) for _, g in groups])
    if again is not None:
        raise ValueError(f"model: calculation group precedence {again} appears twice")
    _check_group_links(model, {fold(t.name) for t, _ in groups})
    tables = {t.name for t in model.tables}
    types = {(t.name, c.name): c.data_type for t in model.tables for c in t.columns}
    for table, group in groups:
        _check_group(table, group, tables, types)


def _field_column(c: Column) -> tuple[str, str, str, str, str]:
    return c.name, c.source, c.sort_by, c.group_by, c.metadata


def _check_field(table: Table, measures: dict[str, set[str]]) -> None:
    name = table.name
    start = f"field parameter {_shown(name)}"
    if table.group or table.measures or table.properties:
        raise refuse(
            f"{start}: only three columns and one calculated partition are accepted"
        )
    shape = [(p.name, p.kind, p.mode) for p in table.partitions]
    if shape != [(name, CALCULATED, "import")]:
        raise refuse(
            f"{start}: needs one calculated partition named like the table, "
            "in import mode"
        )
    fields, order = f"{name} Fields", f"{name} Order"
    wanted = [
        (name, "[Value1]", order, fields, ""),
        (fields, "[Value2]", order, "", METADATA_TEXT),
        (order, "[Value3]", "", "", ""),
    ]
    if [_field_column(c) for c in table.columns] != wanted:
        raise refuse(
            f"{start}: the three columns, their sources, sort by, group by and "
            "metadata differ from the field parameter form"
        )
    for row in parse_rows(table.partitions[0].source):
        if fold(row.measure) not in measures.get(fold(row.table), set()):
            shown = shown_target(row.table, row.measure)
            raise refuse(f"{start}: {shown} is not a measure of the model")


def check_field_parameters(model: Model) -> None:
    fields = [t for t in model.tables if is_field(t)]
    if len(fields) > MAX_FIELDS:
        raise refuse(f"model: more than {MAX_FIELDS} field parameter tables")
    shown = _linked(model, {fold(t.name) for t in fields})
    if shown is not None:
        raise refuse(
            f"relationship {shown}: a field parameter table cannot have a relationship"
        )
    measures = {fold(t.name): {fold(m.name) for m in t.measures} for t in model.tables}
    for table in fields:
        _check_field(table, measures)


def check_expressions(model: Model) -> None:
    names = tuple(p.split(" | ", 1)[0] for p in model.parameters)
    check_queries(model.queries, names)
    shared = frozenset(names) | frozenset(q.name for q in model.queries)
    for table in model.tables:
        for part in table.partitions:
            if part.kind == "m":
                label = f"{table.name}.{part.name}"
                check_query(Query(label, part.source), shared)


def _read_text(path: Path, name: str) -> tuple[str, int]:
    try:
        raw = read_limited(find_file(path, True, name) or path, MAX_BYTES)
        return raw.decode("utf-8").replace("\r\n", "\n"), len(raw)
    except FileTooLarge:
        raise ValueError(f"{name}: file is larger than {MAX_BYTES} bytes") from None
    except UnicodeDecodeError:
        raise ValueError(f"{name}: not valid UTF-8") from None
    except OSError as e:
        raise ValueError(f"{name}: could not read the file ({e.strerror})") from None


def _listing(folder: Path, limit: int | None = None) -> list[str]:
    try:
        with os.scandir(folder) as entries:
            return sorted(e.name for e in islice(entries, limit))
    except OSError as e:
        raise ValueError(
            f"{plain(cut(folder.name))}: could not list the folder ({e.strerror})"
        ) from None


def _unexpected(path: str) -> ValueError:
    return ValueError(
        f"{plain(path)}: not an expected file or folder of the model definition"
    )


class _Reading:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.total = 0

    def where(self, path: Path) -> str:
        return plain(cut(path.relative_to(self.root).as_posix(), 200))

    def text(self, path: Path) -> str:
        text, size = _read_text(path, self.where(path))
        self.total += size
        if self.total > MAX_TOTAL:
            raise ValueError(f"definition: more than {MAX_TOTAL} bytes in total")
        return text


def _check_top(definition: Path) -> None:
    for name in _listing(definition, len(TOP_FILES) + len(TOP_FOLDERS) + 1):
        if name not in TOP_FILES and name not in TOP_FOLDERS:
            raise _unexpected(cut(name))
        if name in TOP_FOLDERS:
            refuse_link(definition / name)


def _names(folder: Path) -> list[str]:
    names = _listing(folder, MAX_FILES + 1)
    if len(names) > MAX_FILES:
        raise ValueError(f"{folder.name}: more than {MAX_FILES} files")
    for name in names:
        if not name.endswith(".tmdl"):
            raise _unexpected(f"{folder.name}/{cut(name)}")
    return names


def _read_roles(folder: Path, reading: _Reading) -> list[Role]:
    if kind_of(folder) == "missing":
        return []
    roles = []
    for name in _names(folder):
        path = folder / name
        where = reading.where(path)
        role = parse_role(reading.text(path), where)
        if role.name + ".tmdl" != name:
            raise ValueError(f"{where}: role name {_shown(role.name)} differs")
        roles.append(role)
    return roles


def read_model(definition: Path) -> Model:
    refuse_link(definition)
    _check_top(definition)
    reading = _Reading(definition)
    folder = definition / "tables"
    tables = []
    for name in _names(folder):
        path = folder / name
        where = reading.where(path)
        table = parse_table(reading.text(path), where)
        if table.name + ".tmdl" != name:
            raise ValueError(f"{where}: table name {ascii(cut(table.name))} differs")
        tables.append(table)
    relations = parse_relationships(
        reading.text(definition / "relationships.tmdl"), "relationships.tmdl"
    )
    roles = _read_roles(definition / "roles", reading)
    settings, refs, role_refs = parse_head(
        reading.text(definition / "model.tmdl"), "model.tmdl", "model"
    )
    more, _, _ = parse_head(
        reading.text(definition / "database.tmdl"), "database.tmdl", "database"
    )
    parameters, queries = parse_expressions(
        reading.text(definition / "expressions.tmdl"), "expressions.tmdl"
    )
    if sorted(refs) != sorted(t.name for t in tables):
        raise ValueError("model.tmdl: the ref table lines differ from the table files")
    if sorted(role_refs) != sorted(r.name for r in roles):
        raise ValueError("model.tmdl: the ref role lines differ from the role files")
    model = Model(
        tuple(tables), relations, (*settings, *more), parameters, tuple(roles), queries
    )
    check_unique(model)
    check_roles(model)
    check_calc_groups(model)
    check_field_parameters(model)
    check_expressions(model)
    return model
