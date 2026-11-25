"""TMDL reader."""

import os
import re
from dataclasses import dataclass
from pathlib import Path

from finkit.mquery import Query, check_queries, check_query
from finkit.readfile import FileTooLarge, find_file, kind_of, plain, read_limited
from finkit.rolefilter import parse_filter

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


def parse_role(text: str, file: str) -> Role:
    lines = text.split("\n")
    found = ROLE_RE.fullmatch(lines[0])
    if found is None:
        raise _fail(file, 1, "expected a role line")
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
        except ValueError as e:
            raise _fail(file, number, str(e)) from None
        permissions.append(Permission(unquote(item.group(1)), item.group(2)))
    return Role(found.group(1), tuple(permissions))


def parse_head(
    text: str, file: str, word: str
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    settings: list[str] = []
    refs: dict[str, list[str]] = {"table": [], "role": []}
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
            refs[ref.group(1)].append(unquote(ref.group(2)))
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
        value = found.group(2)
        if value is None:
            open_query = (found.group(1), [])
            continue
        if " meta [" not in value:
            raise _fail(file, number, "a parameter line needs a meta clause")
        meta = value.split(" meta ", 1)[1]
        parameters.append(f"{found.group(1)} | {meta}")
    if open_query is not None:
        queries.append(Query(open_query[0], "\n".join(open_query[1])))
    return tuple(parameters), tuple(queries)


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
        ("role", [r.name for r in model.roles]),
        ("parameter", [p.split(" | ", 1)[0] for p in model.parameters]),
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


def _shown(text: str) -> str:
    return ascii(text[:80])


def check_roles(model: Model) -> None:
    tables = {t.name for t in model.tables}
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
            for column, _ in parse_filter(p.filter).terms:
                name = _shown(f"{p.table}.{column}")
                if (p.table, column) not in types:
                    raise ValueError(f"{start}: column {name} is not in the model")
                if types[(p.table, column)] != "string":
                    raise ValueError(f"{start}: column {name} is not a text column")


def check_expressions(model: Model) -> None:
    names = tuple(p.split(" | ", 1)[0] for p in model.parameters)
    check_queries(model.queries, names)
    shared = frozenset(names) | frozenset(q.name for q in model.queries)
    for table in model.tables:
        for part in table.partitions:
            if part.kind == "m":
                label = f"{table.name}.{part.name}"
                check_query(Query(label, part.source), shared)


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


def _names(folder: Path) -> list[str]:
    try:
        with os.scandir(folder) as entries:
            return sorted(e.name for e in entries if e.name.endswith(".tmdl"))
    except OSError as e:
        raise ValueError(
            f"{folder.name}: could not list the folder ({e.strerror})"
        ) from None


def _read_roles(folder: Path) -> list[Role]:
    if kind_of(folder) == "missing":
        return []
    roles = []
    for name in _names(folder):
        role = parse_role(_read_text(folder / name), name)
        if role.name + ".tmdl" != name:
            raise ValueError(f"{plain(name)}: role name {_shown(role.name)} differs")
        roles.append(role)
    return roles


def read_model(definition: Path) -> Model:
    folder = definition / "tables"
    tables = []
    for name in _names(folder):
        table = parse_table(_read_text(folder / name), name)
        if table.name + ".tmdl" != name:
            raise ValueError(
                f"{plain(name)}: table name {ascii(table.name[:80])} differs"
            )
        tables.append(table)
    relations = parse_relationships(
        _read_text(definition / "relationships.tmdl"), "relationships.tmdl"
    )
    roles = _read_roles(definition / "roles")
    settings, refs, role_refs = parse_head(
        _read_text(definition / "model.tmdl"), "model.tmdl", "model"
    )
    more, _, _ = parse_head(
        _read_text(definition / "database.tmdl"), "database.tmdl", "database"
    )
    parameters, queries = parse_expressions(
        _read_text(definition / "expressions.tmdl"), "expressions.tmdl"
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
    check_expressions(model)
    return model
