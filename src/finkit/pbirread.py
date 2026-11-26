"""PBIR reader."""

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from finkit.jsonread import parse_json
from finkit.readfile import FileTooLarge, find_file, kind_of, plain, read_limited
from finkit.tmdlread import Model, Table, fold, is_field

NOTE = "The report was not opened in Power BI Desktop or the service"
MAX_BYTES = 50_000
MAX_TOTAL = 500_000
MAX_PAGES = 10
MAX_VISUALS = 20
MAX_NAME = 100
MAX_TITLE = 80
MAX_ALT = 250
MAX_SIDE = 4000
MAX_MESSAGE = 1000

SCHEMAS = "https://developer.microsoft.com/json-schemas/fabric/item/report/"
PBIR_SCHEMA = SCHEMAS + "definitionProperties/2.0.0/schema.json"
VERSION_SCHEMA = SCHEMAS + "definition/versionMetadata/1.0.0/schema.json"
REPORT_SCHEMA = SCHEMAS + "definition/report/3.3.0/schema.json"
PAGES_SCHEMA = SCHEMAS + "definition/pagesMetadata/1.1.0/schema.json"
PAGE_SCHEMA = SCHEMAS + "definition/page/2.1.0/schema.json"
VISUAL_SCHEMA = SCHEMAS + "definition/visualContainer/2.13.0/schema.json"
PBISM_SCHEMA = (
    "https://developer.microsoft.com/json-schemas/fabric/item/semanticModel/"
    "definitionProperties/1.0.0/schema.json"
)
PBIR_VERSION = "4.0"
PBISM_VERSION = "4.0"
DEFINITION_VERSION = "2.0.0"

NAME_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,49}")
MODEL_PATH_RE = re.compile(r"\.\./[A-Za-z0-9][A-Za-z0-9_-]{0,80}\.SemanticModel")
KINDS = {"column": "Column", "measure": "Measure"}
ROLES: dict[str, tuple[tuple[str, tuple[str, ...], int], ...]] = {
    "tableEx": (("Values", ("column", "measure"), 20),),
    "clusteredColumnChart": (("Category", ("column",), 1), ("Y", ("measure",), 5)),
    "slicer": (("Values", ("column",), 1),),
}


@dataclass(frozen=True)
class Field:
    kind: str
    table: str
    name: str


@dataclass(frozen=True)
class Visual:
    name: str
    kind: str
    x: int
    y: int
    width: int
    height: int
    tab: int
    title: str
    alt: str
    roles: tuple[tuple[str, tuple[Field, ...]], ...]


@dataclass(frozen=True)
class Drill:
    field: Field
    filter_name: str
    binding: str
    parameter: str


@dataclass(frozen=True)
class Page:
    name: str
    title: str
    width: int
    height: int
    drill: Drill | None
    visuals: tuple[Visual, ...]


@dataclass(frozen=True)
class Report:
    model_path: str
    active: str
    pages: tuple[Page, ...]


def refuse(message: str) -> ValueError:
    return ValueError(f"{message[:MAX_MESSAGE]}. {NOTE}")


def _cut(value: object) -> str:
    return ascii(value[:80]) if isinstance(value, str) else type(value).__name__


def _object(value: object, where: str, keys: tuple[str, ...]) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise refuse(f"{where}: must be an object")
    for key in keys:
        if key not in value:
            raise refuse(f"{where}: missing key {ascii(key)}")
    for key in value:
        if key not in keys:
            raise refuse(f"{where}: unknown key {_cut(key)}")
    return value


def _list(value: object, where: str, least: int, most: int) -> list[object]:
    if not isinstance(value, list) or not least <= len(value) <= most:
        raise refuse(f"{where}: must be a list of {least} to {most} items")
    return value


def _same(value: object, wanted: str, where: str) -> None:
    if value != wanted:
        raise refuse(f"{where}: must be {ascii(wanted)}, found {_cut(value)}")


def _int(value: object, where: str, least: int, most: int) -> int:
    if type(value) is not int or not least <= value <= most:
        raise refuse(f"{where}: must be a whole number from {least} to {most}")
    return value


def _text(value: object, where: str, most: int) -> str:
    if (
        not isinstance(value, str)
        or not 1 <= len(value) <= most
        or value != value.strip()
        or not (value.isascii() and value.isprintable())
        or "'" in value
        or "|" in value
    ):
        raise refuse(
            f"{where}: must be 1 to {most} printable ASCII characters with no "
            "quote, no | and no space at either end"
        )
    return value


def _name(value: object, where: str) -> str:
    if not isinstance(value, str) or NAME_RE.fullmatch(value) is None:
        raise refuse(
            f"{where}: a name is an ASCII letter and then at most 49 letters, "
            f"digits or underscores, found {_cut(value)}"
        )
    return value


def _unique(names: list[str], what: str) -> None:
    seen: set[str] = set()
    for name in names:
        if name.lower() in seen:
            raise refuse(f"report: {what} {ascii(name)} appears twice")
        seen.add(name.lower())


def parse_field(value: object, where: str) -> Field:
    if not isinstance(value, dict) or len(value) != 1:
        raise refuse(f"{where}: a field is one Column or one Measure")
    for kind, key in KINDS.items():
        if key in value:
            body = _object(value[key], where, ("Expression", "Property"))
            source = _object(body["Expression"], where, ("SourceRef",))
            entity = _object(source["SourceRef"], where, ("Entity",))
            return Field(
                kind,
                _text(entity["Entity"], f"{where}: table", MAX_NAME),
                _text(body["Property"], f"{where}: property", MAX_NAME),
            )
    raise refuse(f"{where}: a field is one Column or one Measure")


def _projection(value: object, where: str) -> Field:
    data = _object(value, where, ("field", "queryRef", "nativeQueryRef"))
    field = parse_field(data["field"], where)
    _same(data["queryRef"], f"{field.table}.{field.name}", f"{where}: queryRef")
    _same(data["nativeQueryRef"], field.name, f"{where}: nativeQueryRef")
    return field


def _roles(
    value: object, kind: str, where: str
) -> tuple[tuple[str, tuple[Field, ...]], ...]:
    query = _object(value, f"{where}: query", ("queryState",))
    rules = ROLES[kind]
    state = _object(
        query["queryState"], f"{where}: queryState", tuple(r for r, _, _ in rules)
    )
    found = []
    refs: set[tuple[str, str]] = set()
    used: dict[str, set[str]] = {"queryRef": set(), "nativeQueryRef": set()}
    for role, kinds, most in rules:
        at = f"{where}: role {role}"
        items = _object(state[role], at, ("projections",))["projections"]
        fields = tuple(_projection(x, at) for x in _list(items, at, 1, most))
        for field in fields:
            if field.kind not in kinds:
                raise refuse(f"{at}: a {field.kind} is not accepted here")
            ref = (field.table.lower(), field.name.lower())
            if ref in refs:
                shown = ascii(f"{field.table}[{field.name}]"[:80])
                raise refuse(f"{at}: field {shown} appears twice")
            refs.add(ref)
            for key, value in (
                ("queryRef", f"{field.table}.{field.name}"),
                ("nativeQueryRef", field.name),
            ):
                if value.lower() in used[key]:
                    raise refuse(f"{at}: {key} {_cut(value)} appears twice")
                used[key].add(value.lower())
        found.append((role, fields))
    return tuple(found)


def _literal(value: object, where: str) -> object:
    expr = _object(value, where, ("expr",))["expr"]
    literal = _object(expr, where, ("Literal",))["Literal"]
    return _object(literal, where, ("Value",))["Value"]


def _quoted(value: object, where: str, most: int) -> str:
    text = _literal(value, where)
    if not isinstance(text, str) or len(text) < 2 or text[0] + text[-1] != "''":
        raise refuse(f"{where}: must be a text literal in single quotes")
    return _text(text[1:-1], where, most)


def _properties(value: object, where: str, keys: tuple[str, ...]) -> dict[str, Any]:
    first = _list(value, where, 1, 1)[0]
    return _object(_object(first, where, ("properties",))["properties"], where, keys)


def parse_visual(data: object, where: str, width: int, height: int) -> Visual:
    top = _object(data, where, ("$schema", "name", "position", "visual"))
    _same(top["$schema"], VISUAL_SCHEMA, f"{where}: $schema")
    name = _name(top["name"], f"{where}: name")
    keys = ("x", "y", "z", "width", "height", "tabOrder")
    at = _object(top["position"], f"{where}: position", keys)
    x = _int(at["x"], f"{where}: x", 0, width - 1)
    y = _int(at["y"], f"{where}: y", 0, height - 1)
    wide = _int(at["width"], f"{where}: width", 1, width - x)
    high = _int(at["height"], f"{where}: height", 1, height - y)
    tab = _int(at["tabOrder"], f"{where}: tabOrder", 0, MAX_VISUALS - 1)
    _int(at["z"], f"{where}: z", tab, tab)
    body = _object(
        top["visual"],
        f"{where}: visual",
        ("visualType", "query", "visualContainerObjects"),
    )
    kind = body["visualType"]
    if not isinstance(kind, str) or kind not in ROLES:
        raise refuse(f"{where}: visual type {_cut(kind)} is not accepted")
    roles = _roles(body["query"], kind, where)
    shown = body["visualContainerObjects"]
    if not isinstance(shown, dict) or "title" not in shown:
        raise refuse(f"{where}: the visual has no title")
    if "general" not in shown:
        raise refuse(f"{where}: the visual has no alt text")
    _object(shown, f"{where}: visualContainerObjects", ("title", "general"))
    title = _properties(shown["title"], f"{where}: title", ("show", "text"))
    if _literal(title["show"], f"{where}: title show") != "true":
        raise refuse(f"{where}: the title must be shown")
    general = _properties(shown["general"], f"{where}: alt text", ("altText",))
    return Visual(
        name,
        kind,
        x,
        y,
        wide,
        high,
        tab,
        _quoted(title["text"], f"{where}: title", MAX_TITLE),
        _quoted(general["altText"], f"{where}: alt text", MAX_ALT),
        roles,
    )


def _drill(data: dict[str, Any], where: str) -> Drill:
    _same(data["type"], "Drillthrough", f"{where}: type")
    _same(data["visibility"], "HiddenInViewMode", f"{where}: visibility")
    at = f"{where}: filterConfig"
    filters = _object(data["filterConfig"], at, ("filters",))["filters"]
    one = _object(
        _list(filters, at, 1, 1)[0], at, ("name", "field", "type", "howCreated")
    )
    _same(one["type"], "Categorical", f"{at}: type")
    _same(one["howCreated"], "Drillthrough", f"{at}: howCreated")
    filter_name = _name(one["name"], f"{at}: name")
    field = parse_field(one["field"], at)
    if field.kind != "column":
        raise refuse(f"{at}: the drillthrough field must be a column")
    at = f"{where}: pageBinding"
    binding = _object(data["pageBinding"], at, ("name", "type", "parameters"))
    _same(binding["type"], "Drillthrough", f"{at}: type")
    parameter = _object(
        _list(binding["parameters"], at, 1, 1)[0],
        at,
        ("name", "boundFilter", "fieldExpr"),
    )
    _same(parameter["boundFilter"], filter_name, f"{at}: boundFilter")
    if parse_field(parameter["fieldExpr"], at) != field:
        raise refuse(f"{at}: fieldExpr differs from the filter field")
    return Drill(
        field,
        filter_name,
        _name(binding["name"], f"{at}: name"),
        _name(parameter["name"], f"{at}: parameter name"),
    )


def parse_page(data: object, where: str, visuals: dict[str, object]) -> Page:
    keys: tuple[str, ...] = (
        "$schema",
        "name",
        "displayName",
        "displayOption",
        "height",
        "width",
    )
    extra = ("type", "visibility", "filterConfig", "pageBinding")
    drills = isinstance(data, dict) and any(k in data for k in extra)
    top = _object(data, where, keys + extra if drills else keys)
    _same(top["$schema"], PAGE_SCHEMA, f"{where}: $schema")
    _same(top["displayOption"], "FitToPage", f"{where}: displayOption")
    name = _name(top["name"], f"{where}: name")
    title = _text(top["displayName"], f"{where}: page title", MAX_TITLE)
    width = _int(top["width"], f"{where}: width", 1, MAX_SIDE)
    height = _int(top["height"], f"{where}: height", 1, MAX_SIDE)
    found = []
    for folder, raw in visuals.items():
        at = f"{where}: visual {ascii(folder)}"
        visual = parse_visual(raw, at, width, height)
        _same(visual.name, folder, f"{at}: name")
        found.append(visual)
    ordered = sorted(found, key=lambda v: (v.y, v.x))
    for place, visual in enumerate(ordered):
        if visual.tab != place:
            raise refuse(
                f"{where}: tab order must count from 0, top to bottom and then "
                f"left to right, visual {ascii(visual.name)} needs {place}"
            )
        for other in ordered[:place]:
            if (
                visual.x < other.x + other.width
                and other.x < visual.x + visual.width
                and visual.y < other.y + other.height
                and other.y < visual.y + visual.height
            ):
                raise refuse(
                    f"{where}: visuals {ascii(other.name)} and "
                    f"{ascii(visual.name)} overlap"
                )
    return Page(
        name,
        title,
        width,
        height,
        _drill(top, where) if drills else None,
        tuple(ordered),
    )


class _Reading:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.total = 0

    def where(self, path: Path) -> str:
        return plain(path.relative_to(self.root).as_posix()[:200])

    def label(self, path: Path) -> str:
        if path == self.root:
            return plain(path.name[:80])
        return self.where(path)

    def folder(self, path: Path) -> None:
        kind = kind_of(path)
        if kind == "link":
            raise refuse(f"{self.label(path)}: is a symbolic link, not read")
        if kind != "folder":
            raise refuse(f"{self.label(path)}: report folder not found")

    def names(
        self, path: Path, limit: int, allowed: tuple[str, ...] | None = None
    ) -> list[str]:
        self.folder(path)
        try:
            with os.scandir(path) as entries:
                names = []
                for entry in entries:
                    if allowed is not None and entry.name not in allowed:
                        raise refuse(
                            f"{self.where(path / entry.name[:80])}: not an expected "
                            "file or folder of the report"
                        )
                    names.append(entry.name)
                    if len(names) > limit:
                        raise refuse(f"{self.label(path)}: more than {limit} entries")
        except OSError as e:
            raise refuse(
                f"{self.label(path)}: could not list the folder ({e.strerror})"
            ) from None
        return sorted(names)

    def exact(self, path: Path, wanted: tuple[str, ...], optional: str = "") -> None:
        allowed = (*wanted, optional) if optional else wanted
        names = self.names(path, len(allowed), allowed)
        for name in wanted:
            if name not in names:
                raise refuse(f"{self.where(path / name)}: is missing")

    def data(self, path: Path) -> object:
        where = self.where(path)
        try:
            try:
                find_file(path, True)
            except ValueError as e:
                raise refuse(f"{where}: {str(e).split(': ', 1)[1]}") from None
            raw = read_limited(path, MAX_BYTES)
            self.total += len(raw)
            if self.total > MAX_TOTAL:
                raise refuse(f"report: more than {MAX_TOTAL} bytes in total")
            return parse_json(raw.decode("utf-8"), where)
        except FileTooLarge:
            raise refuse(f"{where}: file is larger than {MAX_BYTES} bytes") from None
        except UnicodeDecodeError:
            raise refuse(f"{where}: not valid UTF-8") from None
        except OSError as e:
            raise refuse(f"{where}: could not read the file ({e.strerror})") from None
        except ValueError as e:
            if str(e).endswith(NOTE):
                raise
            raise refuse(str(e)) from None


def read_pbism(model: Path) -> None:
    where = "definition.pbism"
    top = _object(_Reading(model).data(model / where), where, ("$schema", "version"))
    _same(top["$schema"], PBISM_SCHEMA, f"{where}: $schema")
    _same(top["version"], PBISM_VERSION, f"{where}: version")


def _page_folder(reading: _Reading, folder: Path) -> Page:
    reading.exact(folder, ("page.json", "visuals"))
    visuals: dict[str, object] = {}
    for name in reading.names(folder / "visuals", MAX_VISUALS):
        _name(name, f"{reading.where(folder)}: visual folder")
        reading.exact(folder / "visuals" / name, ("visual.json",))
        visuals[name] = reading.data(folder / "visuals" / name / "visual.json")
    if not visuals:
        raise refuse(f"{reading.where(folder)}: the page has no visuals")
    where = f"page {ascii(folder.name)}"
    page = parse_page(reading.data(folder / "page.json"), where, visuals)
    _same(page.name, folder.name, f"{where}: name")
    return page


def read_report(root: Path) -> Report:
    reading = _Reading(root)
    reading.exact(root, ("definition", "definition.pbir"), "NOTICE.txt")
    if kind_of(root / "NOTICE.txt") not in ("missing", "file"):
        raise refuse("NOTICE.txt: not a regular file")
    top = _object(
        reading.data(root / "definition.pbir"),
        "definition.pbir",
        ("$schema", "version", "datasetReference"),
    )
    _same(top["$schema"], PBIR_SCHEMA, "definition.pbir: $schema")
    _same(top["version"], PBIR_VERSION, "definition.pbir: version")
    at = "definition.pbir: datasetReference"
    by = _object(top["datasetReference"], at, ("byPath",))["byPath"]
    model_path = _object(by, at, ("path",))["path"]
    if not isinstance(model_path, str) or not MODEL_PATH_RE.fullmatch(model_path):
        raise refuse(
            f"{at}: path must be ../ and the name of a .SemanticModel folder, "
            f"found {_cut(model_path)}"
        )
    definition = root / "definition"
    reading.exact(definition, ("pages", "report.json", "version.json"))
    version = _object(
        reading.data(definition / "version.json"),
        "definition/version.json",
        ("$schema", "version"),
    )
    _same(version["$schema"], VERSION_SCHEMA, "definition/version.json: $schema")
    _same(version["version"], DEFINITION_VERSION, "definition/version.json: version")
    body = _object(
        reading.data(definition / "report.json"),
        "definition/report.json",
        ("$schema", "themeCollection"),
    )
    _same(body["$schema"], REPORT_SCHEMA, "definition/report.json: $schema")
    _object(body["themeCollection"], "definition/report.json: themeCollection", ())
    pages = definition / "pages"
    names = reading.names(pages, MAX_PAGES + 1)
    meta = _object(
        reading.data(pages / "pages.json"),
        "definition/pages/pages.json",
        ("$schema", "pageOrder", "activePageName"),
    )
    _same(meta["$schema"], PAGES_SCHEMA, "definition/pages/pages.json: $schema")
    order = [
        _name(x, "definition/pages/pages.json: pageOrder")
        for x in _list(
            meta["pageOrder"], "definition/pages/pages.json: pageOrder", 1, MAX_PAGES
        )
    ]
    _unique(order, "page")
    differ = sorted({*order, "pages.json"} ^ set(names))
    if differ:
        raise refuse(
            "definition/pages/pages.json: pageOrder differs from the page folders "
            f"at {ascii(differ[0][:80])}"
        )
    found = tuple(_page_folder(reading, pages / name) for name in order)
    _unique([v.name for p in found for v in p.visuals], "visual name")
    _unique([p.title for p in found], "page title")
    drills = [p.drill for p in found if p.drill is not None]
    _unique([d.filter_name for d in drills], "filter name")
    _unique([d.binding for d in drills], "binding name")
    _unique([d.parameter for d in drills], "parameter name")
    active = meta["activePageName"]
    if not any(p.name == active and p.drill is None for p in found):
        raise refuse(
            "definition/pages/pages.json: activePageName must name a page that "
            "is not a drillthrough"
        )
    return Report(model_path, str(active), found)


def _check_field(field: Field, tables: dict[str, Table], where: str) -> None:
    table = tables.get(fold(field.table))
    shown = ascii(f"{field.table}[{field.name}]"[:80])
    if table is None:
        raise refuse(f"{where}: table of {shown} is not in the model")
    if table.group is not None or is_field(table):
        raise refuse(
            f"{where}: {shown} is in a calculation group or field parameter table, "
            "which this report form leaves out"
        )
    items = table.columns if field.kind == "column" else table.measures
    for item in items:
        if fold(item.name) == fold(field.name):
            if item.hidden:
                raise refuse(f"{where}: {field.kind} {shown} is hidden")
            return
    raise refuse(f"{where}: {field.kind} {shown} is not in the model")


def check_bindings(report: Report, model: Model) -> None:
    tables = {fold(t.name): t for t in model.tables}
    used: set[tuple[str, str]] = set()
    for page in report.pages:
        for visual in page.visuals:
            where = f"visual {ascii(page.name)}.{ascii(visual.name)}"
            for _, fields in visual.roles:
                for field in fields:
                    _check_field(field, tables, where)
                    if page.drill is None:
                        used.add((fold(field.table), fold(field.name)))
    for page in report.pages:
        if page.drill is None:
            continue
        where = f"page {ascii(page.name)}: drillthrough"
        field = page.drill.field
        _check_field(field, tables, where)
        if (fold(field.table), fold(field.name)) not in used:
            raise refuse(
                f"{where}: no visual on a page that is not a drillthrough page "
                "uses its column"
            )
