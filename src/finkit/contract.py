"""Model contract."""

import hashlib
import json
import re
from pathlib import Path

from finkit.fieldparam import parse_rows, row_text
from finkit.jsonread import parse_json
from finkit.readfile import (
    FileTooLarge,
    find_file,
    plain,
    read_limited,
    refuse_link,
)
from finkit.tmdlread import (
    Column,
    Model,
    Relationship,
    check_calc_groups,
    check_expressions,
    check_field_parameters,
    check_roles,
    check_unique,
    is_field,
    read_model,
)

MODEL_FILE = "model.json"
SNAPSHOT_FILE = "dax_snapshot.json"
SECTIONS = (
    "tables",
    "columns",
    "relationships",
    "measures",
    "partitions",
    "settings",
    "parameters",
    "roles",
    "queries",
    "calcGroups",
    "fieldParameters",
)
SNAPSHOT_PARTS = (
    ("measures", "measure"),
    ("role_filters", "role filter"),
    ("calc_items", "calculation item"),
    ("calc_formats", "calculation format string"),
    ("field_rows", "field parameter row"),
)
ENGINE_PARTS = ("calc_items", "calc_formats", "field_rows")
ENGINE_SECTION = "fieldParameters"
NOT_RUN = "It was not run on an engine. "
NOT_RUN_SHORT = "it was not run on an engine"
MAX_BYTES = 1_000_000
MAX_ITEMS = 10_000
MAX_TEXT = 2000
MAX_PROBLEM = 4000
MAX_SHOWN = 100
HASH_RE = re.compile(r"[0-9a-f]{64}")

Contract = dict[str, list[str]]


def expression_hash(expression: str) -> str:
    text = " ".join(expression.split())
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _relationship(r: Relationship) -> str:
    state = "active" if r.active else "inactive"
    ends = f"{r.from_cardinality} to {r.to_cardinality}"
    return f"{r.from_column} -> {r.to_column} | {ends} | {r.direction} | {state}"


def _ref(table: str, name: str) -> str:
    shown = f"'{table}'" if "." in table else table
    return f"{shown}.{name}"


def _field(key: str, value: str) -> str:
    return f"{key} {value}" if value else f"no {key}"


def _column(table: str, c: Column) -> str:
    shown = [
        _field("type", c.data_type),
        _field("format", c.format_string),
        _field("summarize", c.summarize_by),
        _field("source", c.source),
        "hidden" if c.hidden else "visible",
        "key" if c.key else "not key",
    ]
    if c.sort_by:
        shown.append(f"sort by {c.sort_by}")
    return f"{_ref(table, c.name)} | " + " | ".join(shown)


def _roles(model: Model) -> list[str]:
    found: list[str] = []
    for role in model.roles:
        found.append(f"{role.name} | modelPermission read")
        found.extend(f"{role.name} | filter on {p.table}" for p in role.permissions)
    return found


def _queries(model: Model) -> list[str]:
    found = []
    for q in model.queries:
        kind = "function" if " ".join(q.text.split()).startswith("(") else "query"
        found.append(f"{q.name} | {kind} | {expression_hash(q.text)}")
    return found


def _calc_groups(model: Model) -> list[str]:
    found: list[str] = []
    for table in model.tables:
        if table.group is None:
            continue
        found.append(f"{table.name} | precedence {table.group.precedence}")
        for position, item in enumerate(table.group.items):
            shown = "own format" if item.format_string else "measure format"
            name = _ref(table.name, item.name)
            found.append(f"{name} | position {position} | {shown}")
    return found


def _field_parameters(model: Model) -> list[str]:
    found: list[str] = []
    for table in model.tables:
        if not is_field(table):
            continue
        found.append(f"{table.name} | field parameter")
        for c in table.columns:
            found.append(
                f"column {_column(table.name, c)} | "
                f"{_field('group by', c.group_by)} | {_field('metadata', c.metadata)}"
            )
        rows = parse_rows(table.partitions[0].source)
        for position, row in enumerate(rows):
            found.append(
                f"{table.name} row {row.label} | position {position} | "
                f"measure {_ref(row.table, row.measure)} | order {row.order}"
            )
    return found


def contract_of(model: Model) -> Contract:
    check_unique(model)
    check_roles(model)
    check_calc_groups(model)
    check_field_parameters(model)
    check_expressions(model)
    columns = [_column(t.name, c) for t in model.tables for c in t.columns]
    measures: list[str] = []
    partitions: list[str] = []
    settings = list(model.settings)
    for table in model.tables:
        settings.extend(f"table {table.name} {x}" for x in table.properties)
        partitions.extend(
            f"{_ref(table.name, p.name)} | {p.kind} | {p.mode} | "
            f"{expression_hash(p.source)}"
            for p in table.partitions
        )
        for m in table.measures:
            shown = "hidden" if m.hidden else "visible"
            name = _ref(table.name, m.name)
            measures.append(f"{name} | {m.format_string} | {shown}")
    return {
        "tables": sorted(t.name for t in model.tables),
        "columns": sorted(columns),
        "relationships": sorted(_relationship(r) for r in model.relationships),
        "measures": sorted(measures),
        "partitions": sorted(partitions),
        "settings": sorted(settings),
        "parameters": sorted(model.parameters),
        "roles": sorted(_roles(model)),
        "queries": sorted(_queries(model)),
        "calcGroups": sorted(_calc_groups(model)),
        "fieldParameters": sorted(_field_parameters(model)),
    }


def snapshot_of(model: Model) -> dict[str, str]:
    check_unique(model)
    found = {
        m.name: expression_hash(m.expression) for t in model.tables for m in t.measures
    }
    return dict(sorted(found.items()))


def filter_snapshot_of(model: Model) -> dict[str, str]:
    check_unique(model)
    check_roles(model)
    found = {
        f"{role.name} on {p.table}": expression_hash(p.filter)
        for role in model.roles
        for p in role.permissions
    }
    return dict(sorted(found.items()))


def calc_snapshot_of(model: Model) -> dict[str, dict[str, str]]:
    check_unique(model)
    check_calc_groups(model)
    items: dict[str, str] = {}
    formats: dict[str, str] = {}
    for table in model.tables:
        if table.group is None:
            continue
        for item in table.group.items:
            name = _ref(table.name, item.name)
            items[name] = expression_hash(item.expression)
            if item.format_string:
                formats[name] = expression_hash(item.format_string)
    return {
        "calc_items": dict(sorted(items.items())),
        "calc_formats": dict(sorted(formats.items())),
    }


def field_snapshot_of(model: Model) -> dict[str, str]:
    check_unique(model)
    check_field_parameters(model)
    found = {
        _ref(table.name, row.label): expression_hash(row_text(row))
        for table in model.tables
        if is_field(table)
        for row in parse_rows(table.partitions[0].source)
    }
    return dict(sorted(found.items()))


def snapshots_of(model: Model) -> dict[str, dict[str, str]]:
    return {
        "measures": snapshot_of(model),
        "role_filters": filter_snapshot_of(model),
        **calc_snapshot_of(model),
        "field_rows": field_snapshot_of(model),
    }


def to_text(data: object) -> str:
    return json.dumps(data, indent=1) + "\n"


def contract_texts(model: Model) -> dict[str, str]:
    texts = {
        MODEL_FILE: to_text(contract_of(model)),
        SNAPSHOT_FILE: to_text(snapshots_of(model)),
    }
    for name, text in texts.items():
        if len(text.encode("utf-8")) > MAX_BYTES:
            raise ValueError(f"{name}: file is larger than {MAX_BYTES} bytes")
    parse_contract(texts[MODEL_FILE], MODEL_FILE)
    parse_snapshot(texts[SNAPSHOT_FILE], SNAPSHOT_FILE)
    return texts


def cut_line(text: str) -> str:
    if len(text) <= MAX_PROBLEM:
        return text
    return text[: MAX_PROBLEM - 4] + " ..."


def first_lines(lines: list[str], label: str, end: str = "") -> list[str]:
    found = [cut_line(plain(x)) + end for x in lines[:MAX_SHOWN]]
    if len(lines) > MAX_SHOWN:
        more = len(lines) - MAX_SHOWN
        found.append(f"{label}: {more} more differences not shown{end}")
    return found


def _object(data: object, name: str, keys: tuple[str, ...]) -> dict[str, object]:
    if not isinstance(data, dict):
        raise ValueError(f"{name}: top level must be an object")
    for key in keys:
        if key not in data:
            raise ValueError(f"{name}: missing key {ascii(key)}")
    for key in data:
        if key not in keys:
            raise ValueError(f"{name}: unknown key {ascii(key[:80])}")
    return data


def parse_contract(text: str, name: str) -> Contract:
    data = _object(parse_json(text, name), name, SECTIONS)
    result: Contract = {}
    for section in SECTIONS:
        items = data[section]
        if not isinstance(items, list):
            raise ValueError(f"{name}: {section} must be a list")
        if len(items) > MAX_ITEMS:
            raise ValueError(f"{name}: {section} has more than {MAX_ITEMS} items")
        for item in items:
            if not isinstance(item, str) or item.strip() == "" or len(item) > MAX_TEXT:
                raise ValueError(
                    f"{name}: {section} must hold non-empty text of "
                    f"at most {MAX_TEXT} characters"
                )
        if len(set(items)) != len(items):
            raise ValueError(f"{name}: {section} has a repeated item")
        result[section] = [str(x) for x in items]
    return result


def parse_snapshot(text: str, name: str) -> dict[str, dict[str, str]]:
    data = _object(parse_json(text, name), name, tuple(p for p, _ in SNAPSHOT_PARTS))
    result: dict[str, dict[str, str]] = {}
    for part, label in SNAPSHOT_PARTS:
        items = data[part]
        if not isinstance(items, dict):
            raise ValueError(f"{name}: {part} must be an object")
        if len(items) > MAX_ITEMS:
            raise ValueError(f"{name}: {part} has more than {MAX_ITEMS} items")
        result[part] = {}
        for key, value in items.items():
            if not isinstance(value, str) or HASH_RE.fullmatch(value) is None:
                raise ValueError(
                    f"{name}: {label} {ascii(key[:80])} needs a 64 digit "
                    "lowercase hex hash"
                )
            result[part][key] = value
    return result


def read_contract_file(path: Path) -> str:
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


def check_contract(definition: Path, folder: Path) -> list[str]:
    model = read_model(definition)
    refuse_link(folder)
    contract = parse_contract(read_contract_file(folder / MODEL_FILE), MODEL_FILE)
    snapshot = parse_snapshot(read_contract_file(folder / SNAPSHOT_FILE), SNAPSHOT_FILE)
    problems = []
    found = contract_of(model)
    for section in SECTIONS:
        note = f" ({NOT_RUN_SHORT})" if section == ENGINE_SECTION else ""
        for item in sorted(set(contract[section]) - set(found[section])):
            problems.append(
                f"{section}: in the contract, not in the model{note}: {item}"
            )
        for item in sorted(set(found[section]) - set(contract[section])):
            problems.append(
                f"{section}: in the model, not in the contract{note}: {item}"
            )
    now = snapshots_of(model)
    for part, label in SNAPSHOT_PARTS:
        for name in sorted(set(snapshot[part]) | set(now[part])):
            shown = plain(name)[:MAX_TEXT]
            if name not in now[part]:
                problems.append(f"snapshot: {label} {shown} is not in the model")
            elif name not in snapshot[part]:
                problems.append(f"snapshot: {label} {shown} has no hash")
            elif snapshot[part][name] != now[part][name]:
                engine = NOT_RUN if part in ENGINE_PARTS else ""
                problems.append(
                    f"snapshot: {label} {shown} expression changed. {engine}"
                    f"It is not verified on an engine until {SNAPSHOT_FILE} "
                    "changes in the same change"
                )
    return first_lines(problems, "contract")
