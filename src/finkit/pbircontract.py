"""PBIR contract."""

import os
from pathlib import Path

from finkit.contract import (
    MAX_BYTES,
    MAX_ITEMS,
    MAX_TEXT,
    first_lines,
    read_contract_file,
    to_text,
)
from finkit.jsonread import parse_json
from finkit.pbirread import (
    DEFINITION_VERSION,
    NOTE,
    PBIR_VERSION,
    PBISM_VERSION,
    Field,
    Report,
    check_bindings,
    read_pbism,
    read_report,
    refuse,
)
from finkit.readfile import cut, kind_of, plain, refuse_link
from finkit.tmdlread import read_model

REPORT_FILE = "report.json"
LABEL = f"contract/{REPORT_FILE}"
SECTION = "report"


def _field(field: Field) -> str:
    return f"{field.kind} {field.table!a}[{field.name!a}]"


def report_lines(report: Report) -> list[str]:
    found = [
        f"definition | pbir {PBIR_VERSION} | version {DEFINITION_VERSION} | "
        f"model {report.model_path}",
        f"active page {report.active}",
        f"semantic model | pbism {PBISM_VERSION}",
    ]
    for position, page in enumerate(report.pages):
        drill = page.drill
        shown = "no drillthrough"
        if drill is not None:
            shown = (
                f"drillthrough on {_field(drill.field)} | filter "
                f"{drill.filter_name} | binding {drill.binding} | parameter "
                f"{drill.parameter}"
            )
        found.append(
            f"page {page.name} | position {position} | title {page.title} | "
            f"size {page.width}x{page.height} | {shown}"
        )
        for v in page.visuals:
            name = f"{page.name}.{v.name}"
            found.append(
                f"visual {name} | {v.kind} | tab {v.tab} | at {v.x},{v.y} | "
                f"size {v.width}x{v.height} | title {v.title}"
            )
            found.append(f"alt {name} | {v.alt}")
            found.extend(
                f"field {name} | {role} {place} | {_field(field)}"
                for role, fields in v.roles
                for place, field in enumerate(fields)
            )
    return sorted(found)


def parse_report_contract(text: str) -> list[str]:
    data = parse_json(text, LABEL)
    if not isinstance(data, dict) or list(data) != [SECTION]:
        raise ValueError(f"{LABEL}: needs one key, {SECTION}")
    items = data[SECTION]
    if not isinstance(items, list) or len(items) > MAX_ITEMS:
        raise ValueError(
            f"{LABEL}: {SECTION} must be a list of at most {MAX_ITEMS} items"
        )
    for item in items:
        if not isinstance(item, str) or not item.strip() or len(item) > MAX_TEXT:
            raise ValueError(
                f"{LABEL}: {SECTION} must hold non-empty text of at most "
                f"{MAX_TEXT} characters"
            )
    if len(set(items)) != len(items):
        raise ValueError(f"{LABEL}: {SECTION} has a repeated item")
    return [str(x) for x in items]


def report_text(report: Report) -> str:
    text = to_text({SECTION: report_lines(report)})
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise ValueError(f"{LABEL}: file is larger than {MAX_BYTES} bytes")
    parse_report_contract(text)
    return text


def report_folder(model: Path) -> Path | None:
    full = Path(os.path.realpath(model))
    stem = full.name.removesuffix(".SemanticModel")
    if stem == full.name or not stem:
        return None
    return full.parent / f"{stem}.Report"


def check_target(report: Report, folder: Path, model: Path) -> None:
    full = Path(os.path.realpath(model))
    parent = Path(os.path.realpath(folder)).parent
    try:
        beside = os.path.samefile(parent, full.parent)
    except OSError:
        beside = False
    if report.model_path != f"../{full.name}" or not beside:
        raise refuse(
            f"definition.pbir: path {ascii(report.model_path)} does not point to "
            "the checked model folder"
        )


def check_report(
    model: Path, folder: Path | None = None, contract: Path | None = None
) -> list[str] | None:
    if folder is None and contract is None:
        return None
    try:
        wanted = False
        if contract is not None:
            refuse_link(contract)
            wanted = kind_of(contract / REPORT_FILE) != "missing"
        found = folder or report_folder(model)
        present = found is not None and kind_of(found) != "missing"
        if folder is None and not present and not wanted:
            return None
        if found is None or not present:
            shown = (
                "a .Report folder next to the model" if found is None else found.name
            )
            raise refuse(f"{plain(cut(shown))}: report folder not found")
        report = read_report(found)
        check_target(report, found, model)
        read_pbism(model)
        check_bindings(report, read_model(model / "definition"))
        if contract is None:
            return []
        try:
            text = read_contract_file(contract / REPORT_FILE)
        except ValueError as e:
            raise refuse(f"contract/{e}") from None
        pinned = parse_report_contract(text)
    except ValueError as e:
        if str(e).endswith(NOTE):
            raise
        raise refuse(str(e)) from None
    now = report_lines(report)
    problems = [
        f"report: in the contract, not in the report: {x}"
        for x in sorted(set(pinned) - set(now))
    ]
    problems += [
        f"report: in the report, not in the contract: {x}"
        for x in sorted(set(now) - set(pinned))
    ]
    return first_lines(problems, "report", f". {NOTE}")
