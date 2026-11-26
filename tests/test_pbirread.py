import json
import os
import re
import shutil
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from hypothesis import event, given
from hypothesis import strategies as st

from finkit import pbirread
from finkit.pbirread import (
    MAX_ALT,
    MAX_BYTES,
    MAX_MESSAGE,
    MAX_PAGES,
    MAX_TITLE,
    MAX_VISUALS,
    NOTE,
    Field,
    Report,
    check_bindings,
    read_report,
)
from finkit.tmdlread import Column, Model, read_model

ROOT = Path(__file__).resolve().parent.parent
SHIPPED = ROOT / "model" / "FinKit.Report"
MODEL = read_model(ROOT / "model" / "FinKit.SemanticModel" / "definition")
PAGES = "definition/pages"
AMOUNTS = f"{PAGES}/statements/visuals/amounts/visual.json"
SLICER = f"{PAGES}/statements/visuals/periodSlicer/visual.json"
DETAIL = f"{PAGES}/lineDetail/page.json"
AT = "page 'statements': visual 'amounts'"
DRILL = "page 'lineDetail'"
TEXT_RULE = (
    "must be 1 to {} printable ASCII characters with no quote, no | and no space "
    "at either end"
)

Change = Callable[[Any], None]


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    copy = tmp_path / "FinKit.Report"
    shutil.copytree(SHIPPED, copy)
    return copy


def edit(folder: Path, file: str, change: Change) -> None:
    path = folder / file
    data = json.loads(path.read_text("utf-8"))
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")


def put(*path: str | int, value: object) -> Change:
    def change(data: Any) -> None:
        for key in path[:-1]:
            data = data[key]
        data[path[-1]] = value

    return change


def drop(*path: str | int) -> Change:
    def change(data: Any) -> None:
        for key in path[:-1]:
            data = data[key]
        del data[path[-1]]

    return change


def refused(folder: Path, message: str) -> None:
    with pytest.raises(ValueError, match=f"^{re.escape(message)}\\. {NOTE}$"):
        read_report(folder)


def test_the_shipped_report_reads_as_written() -> None:
    report = read_report(SHIPPED)
    assert report.model_path == "../FinKit.SemanticModel"
    assert report.active == "statements"
    assert [(p.name, p.title, len(p.visuals)) for p in report.pages] == [
        ("statements", "Statements", 3),
        ("aging", "Aging", 2),
        ("lineDetail", "Line detail", 2),
    ]
    drill = report.pages[2].drill
    assert drill is not None
    assert drill.field == Field("column", "DimStatementLine", "label")
    amounts = report.pages[0].visuals[1]
    assert amounts.roles == (
        (
            "Values",
            (
                Field("column", "DimStatementLine", "label"),
                Field("measure", "DimStatementLine", "Statement Amount"),
            ),
        ),
    )
    check_bindings(report, MODEL)


def test_every_visual_has_alt_text_a_title_and_its_tab_place() -> None:
    visuals = [v for p in read_report(SHIPPED).pages for v in p.visuals]
    assert len(visuals) == 7
    assert all(v.alt.endswith(".") and v.title for v in visuals)
    for page in read_report(SHIPPED).pages:
        assert [v.tab for v in page.visuals] == list(range(len(page.visuals)))


POSITION = ("position",)
SHOWN = ("visual", "visualContainerObjects")
ALT = (*SHOWN, "general", 0, "properties", "altText", "expr", "Literal", "Value")
TITLE = (*SHOWN, "title", 0, "properties", "text", "expr", "Literal", "Value")
VALUES = ("visual", "query", "queryState", "Values", "projections")

VISUAL_CASES: list[tuple[Change, str]] = [
    (drop(*SHOWN, "general"), f"{AT}: the visual has no alt text"),
    (drop(*SHOWN, "title"), f"{AT}: the visual has no title"),
    (
        drop(*SHOWN),
        "page 'statements': visual 'amounts': visual: missing key "
        "'visualContainerObjects'",
    ),
    (put(*ALT, value="''"), f"{AT}: alt text: " + TEXT_RULE.format(MAX_ALT)),
    (put(*ALT, value="' x'"), f"{AT}: alt text: " + TEXT_RULE.format(MAX_ALT)),
    (put(*ALT, value="'a'b'"), f"{AT}: alt text: " + TEXT_RULE.format(MAX_ALT)),
    (put(*ALT, value="'a\u202eb'"), f"{AT}: alt text: " + TEXT_RULE.format(MAX_ALT)),
    (put(*ALT, value="'a|b'"), f"{AT}: alt text: " + TEXT_RULE.format(MAX_ALT)),
    (
        put(*ALT, value="'" + "a" * (MAX_ALT + 1) + "'"),
        f"{AT}: alt text: " + TEXT_RULE.format(MAX_ALT),
    ),
    (
        put(*ALT, value="plain"),
        f"{AT}: alt text: must be a text literal in single quotes",
    ),
    (put(*ALT, value=3), f"{AT}: alt text: must be a text literal in single quotes"),
    (
        put(*TITLE, value="'" + "a" * (MAX_TITLE + 1) + "'"),
        f"{AT}: title: " + TEXT_RULE.format(MAX_TITLE),
    ),
    (
        put(
            *SHOWN,
            "title",
            0,
            "properties",
            "show",
            "expr",
            "Literal",
            "Value",
            value="false",
        ),
        f"{AT}: the title must be shown",
    ),
    (put(*SHOWN, "title", value=[]), f"{AT}: title: must be a list of 1 to 1 items"),
    (
        put(*SHOWN, "border", value=[]),
        f"{AT}: visualContainerObjects: unknown key 'border'",
    ),
    (put("isHidden", value=True), f"{AT}: unknown key 'isHidden'"),
    (drop("position"), f"{AT}: missing key 'position'"),
    (
        put("$schema", value="x"),
        f"{AT}: $schema: must be '{pbirread.VISUAL_SCHEMA}', found 'x'",
    ),
    (put("name", value="other"), f"{AT}: name: must be 'amounts', found 'other'"),
    (
        put("name", value="a b"),
        f"{AT}: name: a name is an ASCII letter and then at most 49 letters, digits "
        "or underscores, found 'a b'",
    ),
    (put(*POSITION, "x", value=-1), f"{AT}: x: must be a whole number from 0 to 1279"),
    (
        put(*POSITION, "x", value=260.0),
        f"{AT}: x: must be a whole number from 0 to 1279",
    ),
    (put(*POSITION, "y", value=True), f"{AT}: y: must be a whole number from 0 to 719"),
    (
        put(*POSITION, "width", value=1021),
        f"{AT}: width: must be a whole number from 1 to 1020",
    ),
    (
        put(*POSITION, "height", value=701),
        f"{AT}: height: must be a whole number from 1 to 700",
    ),
    (
        put(*POSITION, "tabOrder", value=MAX_VISUALS),
        f"{AT}: tabOrder: must be a whole number from 0 to 19",
    ),
    (put(*POSITION, "z", value=2), f"{AT}: z: must be a whole number from 1 to 1"),
    (
        put("visual", "visualType", value="card"),
        f"{AT}: visual type 'card' is not accepted",
    ),
    (put("visual", "visualType", value=[]), f"{AT}: visual type list is not accepted"),
    (
        put("visual", "query", "sortDefinition", value={}),
        f"{AT}: query: unknown key 'sortDefinition'",
    ),
    (put(*VALUES, value=[]), f"{AT}: role Values: must be a list of 1 to 20 items"),
    (
        put(*VALUES, 0, "queryRef", value="x"),
        f"{AT}: role Values: queryRef: must be 'DimStatementLine.label', found 'x'",
    ),
    (
        put(*VALUES, 0, "nativeQueryRef", value="x"),
        f"{AT}: role Values: nativeQueryRef: must be 'label', found 'x'",
    ),
    (
        put(*VALUES, 0, "field", value={}),
        f"{AT}: role Values: a field is one Column or one Measure",
    ),
    (
        put(*VALUES, 0, "field", value={"Aggregation": {}}),
        f"{AT}: role Values: a field is one Column or one Measure",
    ),
    (put(*VALUES, 0, "active", value=True), f"{AT}: role Values: unknown key 'active'"),
]


@pytest.mark.parametrize(("change", "message"), VISUAL_CASES)
def test_a_visual_outside_the_form_is_refused(
    folder: Path, change: Change, message: str
) -> None:
    edit(folder, AMOUNTS, change)
    refused(folder, message)


def test_a_measure_in_a_slicer_and_two_slicer_fields_are_refused(folder: Path) -> None:
    at = "page 'statements': visual 'periodSlicer': role Values"
    column = json.loads((folder / SLICER).read_text("utf-8"))
    one = column["visual"]["query"]["queryState"]["Values"]["projections"][0]
    edit(folder, SLICER, put(*VALUES, value=[one, one]))
    refused(folder, f"{at}: must be a list of 1 to 1 items")
    measure = {
        "field": {"Measure": one["field"]["Column"]},
        "queryRef": one["queryRef"],
        "nativeQueryRef": one["nativeQueryRef"],
    }
    edit(folder, SLICER, put(*VALUES, value=[measure]))
    refused(folder, f"{at}: a measure is not accepted here")


def test_a_repeated_field_in_a_visual_is_refused(folder: Path) -> None:
    data = json.loads((folder / AMOUNTS).read_text("utf-8"))
    one = data["visual"]["query"]["queryState"]["Values"]["projections"][0]
    edit(folder, AMOUNTS, put(*VALUES, value=[one, one]))
    refused(folder, f"{AT}: role Values: field 'DimStatementLine[label]' appears twice")


def test_tab_order_follows_the_reading_order(folder: Path) -> None:
    for key in ("tabOrder", "z"):
        edit(folder, AMOUNTS, put(*POSITION, key, value=2))
        edit(
            folder,
            f"{PAGES}/statements/visuals/budget/visual.json",
            put(*POSITION, key, value=1),
        )
    refused(
        folder,
        "page 'statements': tab order must count from 0, top to bottom and then "
        "left to right, visual 'amounts' needs 1",
    )


def test_overlapping_visuals_are_refused(folder: Path) -> None:
    edit(folder, AMOUNTS, put(*POSITION, "height", value=351))
    refused(folder, "page 'statements': visuals 'amounts' and 'budget' overlap")


PAGE_CASES: list[tuple[str, Change, str]] = [
    (DETAIL, drop("pageBinding"), f"{DRILL}: missing key 'pageBinding'"),
    (
        DETAIL,
        put("type", value="Tooltip"),
        f"{DRILL}: type: must be 'Drillthrough', found 'Tooltip'",
    ),
    (
        DETAIL,
        put("visibility", value="AlwaysVisible"),
        f"{DRILL}: visibility: must be 'HiddenInViewMode', found 'AlwaysVisible'",
    ),
    (
        DETAIL,
        put("displayName", value=" "),
        f"{DRILL}: page title: " + TEXT_RULE.format(MAX_TITLE),
    ),
    (
        DETAIL,
        put("displayName", value="aging"),
        "report: page title 'aging' appears twice",
    ),
    (
        DETAIL,
        put("width", value=0),
        f"{DRILL}: width: must be a whole number from 1 to 4000",
    ),
    (
        DETAIL,
        put("displayOption", value="ActualSize"),
        f"{DRILL}: displayOption: must be 'FitToPage', found 'ActualSize'",
    ),
    (
        DETAIL,
        put("name", value="aging"),
        f"{DRILL}: name: must be 'lineDetail', found 'aging'",
    ),
    (
        DETAIL,
        put("filterConfig", "filters", value=[]),
        f"{DRILL}: filterConfig: must be a list of 1 to 1 items",
    ),
    (
        DETAIL,
        put("filterConfig", "filters", 0, "type", value="TopN"),
        f"{DRILL}: filterConfig: type: must be 'Categorical', found 'TopN'",
    ),
    (
        DETAIL,
        put("filterConfig", "filters", 0, "howCreated", value="User"),
        f"{DRILL}: filterConfig: howCreated: must be 'Drillthrough', found 'User'",
    ),
    (
        DETAIL,
        put("pageBinding", "type", value="Default"),
        f"{DRILL}: pageBinding: type: must be 'Drillthrough', found 'Default'",
    ),
    (
        DETAIL,
        put("pageBinding", "parameters", 0, "boundFilter", value="x"),
        f"{DRILL}: pageBinding: boundFilter: must be 'lineFilter', found 'x'",
    ),
    (
        DETAIL,
        put(
            "pageBinding",
            "parameters",
            0,
            "fieldExpr",
            "Column",
            "Property",
            value="line_id",
        ),
        f"{DRILL}: pageBinding: fieldExpr differs from the filter field",
    ),
    (
        f"{PAGES}/pages.json",
        put("activePageName", value="lineDetail"),
        "definition/pages/pages.json: activePageName must name a page that is not a drillthrough",
    ),
    (
        f"{PAGES}/pages.json",
        put("pageOrder", value=["statements", "aging"]),
        "definition/pages/pages.json: pageOrder differs from the page folders at 'lineDetail'",
    ),
    (
        f"{PAGES}/pages.json",
        put("pageOrder", value=["aging", "Aging"]),
        "report: page 'Aging' appears twice",
    ),
    (
        f"{PAGES}/pages.json",
        put("pageOrder", value=[]),
        f"definition/pages/pages.json: pageOrder: must be a list of 1 to {MAX_PAGES} items",
    ),
    (
        "definition.pbir",
        put("version", value="1.0"),
        "definition.pbir: version: must be '4.0', found '1.0'",
    ),
    (
        "definition.pbir",
        put("datasetReference", value={"byConnection": {}}),
        "definition.pbir: datasetReference: missing key 'byPath'",
    ),
    (
        "definition.pbir",
        put("datasetReference", "byPath", "path", value="/abs/X.SemanticModel"),
        "definition.pbir: datasetReference: path must be ../ and the name of a .SemanticModel folder, found '/abs/X.SemanticModel'",
    ),
    (
        "definition.pbir",
        put("datasetReference", "byPath", "path", value="../../X.SemanticModel"),
        "definition.pbir: datasetReference: path must be ../ and the name of a .SemanticModel folder, found '../../X.SemanticModel'",
    ),
    (
        "definition/version.json",
        put("version", value="1.0.0"),
        "definition/version.json: version: must be '2.0.0', found '1.0.0'",
    ),
    (
        "definition/report.json",
        put("themeCollection", value={"baseTheme": {}}),
        "definition/report.json: themeCollection: unknown key 'baseTheme'",
    ),
    (
        "definition/report.json",
        put("settings", value={}),
        "definition/report.json: unknown key 'settings'",
    ),
]


@pytest.mark.parametrize(("file", "change", "message"), PAGE_CASES)
def test_a_report_file_outside_the_form_is_refused(
    folder: Path, file: str, change: Change, message: str
) -> None:
    edit(folder, file, change)
    refused(folder, message)


def test_a_drillthrough_on_a_measure_is_refused(folder: Path) -> None:
    def change(data: Any) -> None:
        field = data["filterConfig"]["filters"][0]["field"]
        field["Measure"] = field.pop("Column")

    edit(folder, DETAIL, change)
    refused(folder, f"{DRILL}: filterConfig: the drillthrough field must be a column")


def test_visual_names_are_unique_across_pages_without_case(folder: Path) -> None:
    visuals = folder / PAGES / "aging" / "visuals"
    (visuals / "payables").rename(visuals / "Amounts")
    edit(
        folder,
        f"{PAGES}/aging/visuals/Amounts/visual.json",
        put("name", value="Amounts"),
    )
    refused(folder, "report: visual name 'Amounts' appears twice")


@pytest.mark.parametrize(
    "extra",
    [
        ".DS_Store",
        "definition/bookmarks",
        "definition/pages/aging/page.json.bak",
        "definition/pages/aging/visuals/payables/mobile.json",
        "StaticResources",
        "definition-live.pbir",
    ],
)
def test_an_unexpected_file_or_folder_is_named(folder: Path, extra: str) -> None:
    (folder / extra).write_text("{}", encoding="utf-8")
    refused(folder, f"{extra}: not an expected file or folder of the report")


def test_two_unexpected_entries_still_name_one(folder: Path) -> None:
    for name in ("x1", "x2", "x3"):
        (folder / name).write_text("", encoding="utf-8")
    with pytest.raises(ValueError) as error:
        read_report(folder)
    assert str(error.value) in {
        f"{name}: not an expected file or folder of the report. {NOTE}"
        for name in ("x1", "x2", "x3")
    }


def test_a_stray_file_among_the_pages_is_named(folder: Path) -> None:
    (folder / PAGES / ".DS_Store").write_text("", encoding="utf-8")
    refused(
        folder,
        "definition/pages/pages.json: pageOrder differs from the page folders at "
        "'.DS_Store'",
    )


def test_an_unexpected_name_is_named_in_the_error(folder: Path) -> None:
    (folder / "definition" / "pages" / "aging" / "x").write_text("", "utf-8")
    refused(
        folder,
        "definition/pages/aging/x: not an expected file or folder of the report",
    )


def test_another_letter_case_of_a_file_name_is_refused(folder: Path) -> None:
    definition = folder / "definition"
    (definition / "report.json").rename(definition / "report.JSON")
    refused(
        folder, "definition/report.JSON: not an expected file or folder of the report"
    )


def test_a_missing_file_and_a_missing_folder_are_refused(
    folder: Path, tmp_path: Path
) -> None:
    (folder / "definition" / "version.json").unlink()
    refused(folder, "definition/version.json: is missing")
    refused(tmp_path / "none", "none: report folder not found")


def test_a_page_without_visuals_is_refused(folder: Path) -> None:
    visuals = folder / PAGES / "aging" / "visuals"
    shutil.rmtree(visuals)
    visuals.mkdir()
    refused(folder, "definition/pages/aging: the page has no visuals")


def test_too_many_visuals_are_refused(folder: Path) -> None:
    for number in range(MAX_VISUALS):
        (folder / PAGES / "aging" / "visuals" / f"v{number}").mkdir()
    refused(
        folder,
        f"definition/pages/aging/visuals: more than {MAX_VISUALS} entries",
    )


LINKED = "is a symbolic link, not read"


@pytest.mark.parametrize(
    ("target", "message"),
    [
        ("", f"FinKit.Report: {LINKED}"),
        ("definition", f"definition: {LINKED}"),
        ("definition.pbir", f"definition.pbir: {LINKED}"),
        ("NOTICE.txt", "NOTICE.txt: not a regular file"),
        ("definition/pages", f"definition/pages: {LINKED}"),
        ("definition/pages/aging", f"definition/pages/aging: {LINKED}"),
        (
            "definition/pages/aging/visuals",
            f"definition/pages/aging/visuals: {LINKED}",
        ),
        (
            "definition/pages/aging/visuals/payables",
            f"definition/pages/aging/visuals/payables: {LINKED}",
        ),
        (
            "definition/pages/aging/visuals/payables/visual.json",
            f"definition/pages/aging/visuals/payables/visual.json: {LINKED}",
        ),
    ],
)
def test_a_symbolic_link_is_refused_at_every_level(
    folder: Path, tmp_path: Path, target: str, message: str
) -> None:
    path = folder / target
    moved = tmp_path / "moved"
    path.rename(moved)
    path.symlink_to(moved)
    refused(folder, message)


def test_a_pipe_in_place_of_a_file_is_refused(folder: Path) -> None:
    path = folder / "definition" / "version.json"
    path.unlink()
    os.mkfifo(path)
    refused(folder, "definition/version.json: not a regular file")


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"\xff", "definition/version.json: not valid UTF-8"),
        (
            b"{",
            "definition/version.json: not valid JSON, Expecting property name "
            "enclosed in double quotes",
        ),
        (
            b'{"a": 1, "a": 2}',
            "definition/version.json: not valid JSON, duplicate key 'a'",
        ),
        (b"[]", "definition/version.json: must be an object"),
        (b"[" * 40_000, "definition/version.json: not valid JSON, nested too deep"),
    ],
)
def test_bad_file_content_is_one_clean_line(
    folder: Path, content: bytes, message: str
) -> None:
    (folder / "definition" / "version.json").write_bytes(content)
    refused(folder, message)


def test_the_file_size_limit_holds_at_the_edge(folder: Path) -> None:
    path = folder / "definition" / "version.json"
    text = path.read_bytes()
    path.write_bytes(text + b" " * (MAX_BYTES - len(text)))
    read_report(folder)
    path.write_bytes(text + b" " * (MAX_BYTES - len(text) + 1))
    refused(folder, f"definition/version.json: file is larger than {MAX_BYTES} bytes")


def test_the_total_size_limit_holds_at_the_edge(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = [p for p in folder.rglob("*") if p.is_file() and p.name != "NOTICE.txt"]
    total = sum(p.stat().st_size for p in files)
    monkeypatch.setattr(pbirread, "MAX_TOTAL", total)
    read_report(folder)
    monkeypatch.setattr(pbirread, "MAX_TOTAL", total - 1)
    refused(folder, f"report: more than {total - 1} bytes in total")


def test_an_unreadable_file_and_folder_are_clean_errors(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*args: object) -> bytes:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(pbirread, "read_limited", broken)
    refused(folder, "definition.pbir: could not read the file (Permission denied)")
    monkeypatch.setattr(os, "scandir", broken)
    refused(folder, "FinKit.Report: could not list the folder (Permission denied)")


def test_a_long_hostile_value_is_cut_and_escaped(folder: Path) -> None:
    value = "\u202e\n" * 5000
    edit(folder, AMOUNTS, put("visual", "visualType", value=value))
    refused(folder, f"{AT}: visual type {ascii(value[:76] + ' ...')} is not accepted")


def test_a_long_message_is_cut_before_the_note() -> None:
    made = str(pbirread.refuse("x" * 5000))
    assert made == "x" * (MAX_MESSAGE - 4) + f" ... {NOTE}"


def test_a_message_at_the_limit_keeps_its_full_stop() -> None:
    made = str(pbirread.refuse("x" * MAX_MESSAGE))
    assert made == "x" * MAX_MESSAGE + f". {NOTE}"


JSON = st.recursive(
    st.none() | st.booleans() | st.integers() | st.floats() | st.text(max_size=20),
    lambda inner: (
        st.lists(inner, max_size=3)
        | st.dictionaries(st.text(max_size=10), inner, max_size=3)
    ),
    max_leaves=8,
)


def paths(
    data: object, start: tuple[str | int, ...] = ()
) -> list[tuple[str | int, ...]]:
    found = [start] if start else []
    if isinstance(data, dict):
        for key, value in data.items():
            found += paths(value, (*start, key))
    if isinstance(data, list):
        for place, value in enumerate(data):
            found += paths(value, (*start, place))
    return found


FILES = sorted(
    p.relative_to(SHIPPED).as_posix()
    for p in SHIPPED.rglob("*")
    if p.suffix in (".json", ".pbir")
)


@given(data=st.data())
def test_any_changed_value_is_read_or_refused_cleanly(
    tmp_path_factory: pytest.TempPathFactory, data: st.DataObject
) -> None:
    copy = tmp_path_factory.mktemp("r") / "FinKit.Report"
    shutil.copytree(SHIPPED, copy)
    file = data.draw(st.sampled_from(FILES))
    spots = paths(json.loads((copy / file).read_text("utf-8")))
    spot = data.draw(st.sampled_from(spots))
    value = data.draw(JSON)
    edit(copy, file, put(*spot, value=value))
    try:
        check_bindings(read_report(copy), MODEL)
        event("read")
    except ValueError as e:
        event("refused")
        assert str(e).endswith(NOTE)
        assert str(e).isprintable() and len(str(e)) < 1000


def bind(report: Report, field: Field) -> Report:
    page = report.pages[0]
    visual = replace(page.visuals[1], roles=(("Values", (field,)),))
    made = replace(page, visuals=(page.visuals[0], visual, page.visuals[2]))
    return replace(report, pages=(made, *report.pages[1:]))


WHERE = "visual 'statements'.'amounts'"


@pytest.mark.parametrize(
    ("field", "message"),
    [
        (Field("column", "Nope", "label"), "table of 'Nope[label]' is not in the model"),
        (Field("column", "DimStatementLine", "nope"), "column 'DimStatementLine[nope]' is not in the model"),
        (Field("measure", "DimStatementLine", "label"), "measure 'DimStatementLine[label]' is not in the model"),
        (Field("column", "DimStatementLine", "Actual"), "column 'DimStatementLine[Actual]' is not in the model"),
        (Field("measure", "FactGL", "Actual"), "measure 'FactGL[Actual]' is not in the model"),
        (Field("measure", "FactGL", "As Of Date"), "measure 'FactGL[As Of Date]' is hidden"),
        (Field("column", "TimeCalc", "Ordinal"), "'TimeCalc[Ordinal]' is in a calculation group or field parameter table, which this report form leaves out"),
        (Field("column", "MetricSelector", "MetricSelector"), "'MetricSelector[MetricSelector]' is in a calculation group or field parameter table, which this report form leaves out"),
    ],
)  # fmt: skip
def test_a_broken_reference_is_refused(field: Field, message: str) -> None:
    report = bind(read_report(SHIPPED), field)
    full = f"{WHERE}: {message}. {NOTE}"
    with pytest.raises(ValueError, match=f"^{re.escape(full)}$"):
        check_bindings(report, MODEL)


@given(
    st.sampled_from(["DimStatementLine", "dimstatementline", "DIMSTATEMENTLINE"]),
    st.sampled_from(["label", "LABEL", "Label"]),
)
def test_references_ignore_ascii_letter_case(table: str, name: str) -> None:
    check_bindings(bind(read_report(SHIPPED), Field("column", table, name)), MODEL)


NAMES = [
    (t.name, c.name, c.hidden, "column")
    for t in MODEL.tables
    if t.name not in ("TimeCalc", "MetricSelector")
    for c in t.columns
] + [(t.name, m.name, m.hidden, "measure") for t in MODEL.tables for m in t.measures]


@given(
    st.sampled_from(NAMES),
    st.sampled_from(["", "x", " "]),
    st.sampled_from(["column", "measure"]),
)
def test_references_agree_with_a_naive_lookup(
    entry: tuple[str, str, bool, str], suffix: str, kind: str
) -> None:
    table, name, _, _ = entry
    wanted = (table.lower(), (name + suffix).lower(), False, kind)
    known = {(t.lower(), n.lower(), h, k) for t, n, h, k in NAMES}
    report = bind(read_report(SHIPPED), Field(kind, table, name + suffix))
    try:
        check_bindings(report, MODEL)
        assert wanted in known
    except ValueError:
        assert wanted not in known


def test_a_hidden_column_is_refused() -> None:
    table = next(t for t in MODEL.tables if t.name == "DimStatementLine")
    columns = tuple(
        replace(c, hidden=True) if c.name == "label" else c for c in table.columns
    )
    made = replace(table, columns=columns)
    model: Model = replace(
        MODEL, tables=tuple(made if t is table else t for t in MODEL.tables)
    )
    assert any(isinstance(c, Column) and c.hidden for c in made.columns)
    message = f"{WHERE}: column 'DimStatementLine[label]' is hidden. {NOTE}"
    report = bind(read_report(SHIPPED), Field("column", "DimStatementLine", "label"))
    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        check_bindings(report, model)


def test_a_drillthrough_nobody_can_reach_is_refused() -> None:
    report = read_report(SHIPPED)
    drill = report.pages[2].drill
    assert drill is not None
    other = replace(drill, field=Field("column", "DimAccount", "account_name"))
    made = replace(
        report, pages=(*report.pages[:2], replace(report.pages[2], drill=other))
    )
    message = (
        "page 'lineDetail': drillthrough: no visual on a page that is not a "
        f"drillthrough page uses its column. {NOTE}"
    )
    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        check_bindings(made, MODEL)


def test_the_page_and_visual_limits_are_reached_exactly(folder: Path) -> None:
    pages = folder / PAGES
    base = json.loads((folder / SLICER).read_text("utf-8"))
    names = [f"p{n}" for n in range(MAX_PAGES)]
    shutil.rmtree(pages)
    for name in names:
        for number in range(MAX_VISUALS):
            made = pages / name / "visuals" / f"{name}v{number}"
            made.mkdir(parents=True)
            base["name"] = made.name
            base["position"] = {
                "x": number * 50,
                "y": 0,
                "z": number,
                "width": 50,
                "height": 50,
                "tabOrder": number,
            }
            (made / "visual.json").write_text(json.dumps(base), encoding="utf-8")
        page = {
            "$schema": pbirread.PAGE_SCHEMA,
            "name": name,
            "displayName": name.ljust(MAX_TITLE, "x"),
            "displayOption": "FitToPage",
            "height": 720,
            "width": 1280,
        }
        (pages / name / "page.json").write_text(json.dumps(page), encoding="utf-8")
    meta = {
        "$schema": pbirread.PAGES_SCHEMA,
        "pageOrder": names,
        "activePageName": names[0],
    }
    (pages / "pages.json").write_text(json.dumps(meta), encoding="utf-8")
    report = read_report(folder)
    assert sum(len(p.visuals) for p in report.pages) == MAX_PAGES * MAX_VISUALS
    (pages / "p99").mkdir()
    refused(folder, f"definition/pages: more than {MAX_PAGES + 1} entries")


def test_the_longest_alt_text_and_title_are_read(folder: Path) -> None:
    edit(folder, AMOUNTS, put(*ALT, value="'" + "a" * MAX_ALT + "'"))
    edit(folder, AMOUNTS, put(*TITLE, value="'" + "t" * MAX_TITLE + "'"))
    visual = read_report(folder).pages[0].visuals[1]
    assert (len(visual.alt), len(visual.title)) == (MAX_ALT, MAX_TITLE)


@pytest.mark.parametrize(
    ("file", "role", "most"),
    [
        (AMOUNTS, "Values", 20),
        (f"{PAGES}/lineDetail/visuals/trend/visual.json", "Y", 5),
    ],
)
def test_the_field_limit_of_a_role(
    folder: Path, file: str, role: str, most: int
) -> None:
    def many(count: int) -> Change:
        made = [
            {
                "field": {
                    "Measure": {
                        "Expression": {"SourceRef": {"Entity": "T"}},
                        "Property": f"m{n}",
                    }
                },
                "queryRef": f"T.m{n}",
                "nativeQueryRef": f"m{n}",
            }
            for n in range(count)
        ]
        return put("visual", "query", "queryState", role, "projections", value=made)

    edit(folder, file, many(most))
    read_report(folder)
    edit(folder, file, many(most + 1))
    with pytest.raises(
        ValueError,
        match="^"
        + re.escape(
            f"page '{file.split('/')[2]}': visual '{file.split('/')[4]}': role "
            f"{role}: must be a list of 1 to {most} items. {NOTE}"
        )
        + "$",
    ):
        read_report(folder)


def two_drills() -> Report:
    report = read_report(SHIPPED)
    page = report.pages[2]
    assert page.drill is not None
    drill = replace(page.drill, filter_name="f2", binding="b2", parameter="p2")
    visuals = tuple(replace(v, name=f"{v.name}2") for v in page.visuals)
    more = replace(page, name="more", title="More", drill=drill, visuals=visuals)
    return replace(report, pages=(*report.pages, more))


def second_drill_page(folder: Path, **names: str) -> None:
    pages = folder / PAGES
    shutil.copytree(pages / "lineDetail", pages / "more")
    for old in ("trend", "history"):
        visual = pages / "more" / "visuals" / old
        made = visual.rename(visual.with_name(f"{old}2"))
        edit(made, "visual.json", put("name", value=made.name))

    def change(data: Any) -> None:
        data["name"], data["displayName"] = "more", "More"
        one = data["filterConfig"]["filters"][0]
        binding = data["pageBinding"]
        parameter = binding["parameters"][0]
        one["name"] = names.get("filter_name", "f2")
        parameter["boundFilter"] = one["name"]
        binding["name"] = names.get("binding", "b2")
        parameter["name"] = names.get("parameter", "p2")

    edit(folder, f"{PAGES}/more/page.json", change)
    order = ["statements", "aging", "lineDetail", "more"]
    edit(folder, f"{PAGES}/pages.json", put("pageOrder", value=order))


def test_two_drillthrough_pages_with_their_own_names_are_read(folder: Path) -> None:
    second_drill_page(folder)
    assert read_report(folder) == two_drills()


@pytest.mark.parametrize(
    ("key", "value", "what"),
    [
        ("filter_name", "LineFilter", "filter name 'LineFilter'"),
        ("binding", "lineBinding", "binding name 'lineBinding'"),
        ("parameter", "lineParameter", "parameter name 'lineParameter'"),
    ],
)
def test_a_repeated_drillthrough_name_is_refused(
    folder: Path, key: str, value: str, what: str
) -> None:
    second_drill_page(folder, **{key: value})
    refused(folder, f"report: {what} appears twice")


def test_a_column_used_only_by_drillthrough_pages_is_not_enough() -> None:
    report = two_drills()
    field = Field("column", "DimDate", "period")
    pages = []
    for page in report.pages:
        if page.drill is not None:
            page = replace(page, drill=replace(page.drill, field=field))
        else:
            visuals = tuple(
                v
                for v in page.visuals
                if all(field not in items for _, items in v.roles)
            )
            page = replace(page, visuals=visuals)
        pages.append(page)
    assert any(field in items for v in pages[2].visuals for _, items in v.roles)
    assert any(field in items for v in pages[3].visuals for _, items in v.roles)
    message = (
        "page 'lineDetail': drillthrough: no visual on a page that is not a "
        f"drillthrough page uses its column. {NOTE}"
    )
    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        check_bindings(replace(report, pages=tuple(pages)), MODEL)


NAME_RULE = (
    "a name is an ASCII letter and then at most 49 letters, digits or underscores"
)


@pytest.mark.parametrize("letter", ["\u00e9", "\u017f", "\uff41", "\u212a"])
@pytest.mark.parametrize(
    ("file", "path", "start", "rule"),
    [
        (AMOUNTS, TITLE, f"{AT}: title", TEXT_RULE.format(MAX_TITLE)),
        (AMOUNTS, ALT, f"{AT}: alt text", TEXT_RULE.format(MAX_ALT)),
        (DETAIL, ("displayName",), f"{DRILL}: page title", TEXT_RULE.format(MAX_TITLE)),
        (AMOUNTS, ("name",), f"{AT}: name", NAME_RULE),
        (DETAIL, ("name",), f"{DRILL}: name", NAME_RULE),
        (
            DETAIL,
            ("filterConfig", "filters", 0, "name"),
            f"{DRILL}: filterConfig: name",
            NAME_RULE,
        ),
    ],
)
def test_a_letter_outside_ascii_is_refused(
    folder: Path,
    letter: str,
    file: str,
    path: tuple[str | int, ...],
    start: str,
    rule: str,
) -> None:
    quoted = path[-1] == "Value"
    value = f"'a{letter}'" if quoted else f"a{letter}"
    edit(folder, file, put(*path, value=value))
    found = f", found {ascii(value)}" if rule == NAME_RULE else ""
    refused(folder, f"{start}: {rule}{found}")


@pytest.mark.parametrize(
    ("first", "second", "message"),
    [
        (("A.B", "c"), ("A", "B.c"), "queryRef 'A.B.c' appears twice"),
        (
            ("DimDate", "period"),
            ("FactBudget", "period"),
            "nativeQueryRef 'period' appears twice",
        ),
        (
            ("DimDate", "period"),
            ("FactBudget", "PERIOD"),
            "nativeQueryRef 'PERIOD' appears twice",
        ),
    ],
)
@pytest.mark.parametrize(
    ("file", "roles"),
    [
        (AMOUNTS, ("Values", "Values")),
        (f"{PAGES}/lineDetail/visuals/trend/visual.json", ("Category", "Y")),
    ],
)
def test_a_repeated_reference_name_in_one_visual_is_refused(
    folder: Path,
    file: str,
    roles: tuple[str, str],
    first: tuple[str, str],
    second: tuple[str, str],
    message: str,
) -> None:
    def projection(kind: str, table: str, name: str) -> dict[str, object]:
        body = {"Expression": {"SourceRef": {"Entity": table}}, "Property": name}
        return {
            "field": {kind: body},
            "queryRef": f"{table}.{name}",
            "nativeQueryRef": name,
        }

    chart = roles[0] != roles[1]
    one = projection("Column", *first)
    two = projection("Measure" if chart else "Column", *second)
    state = (
        {roles[0]: {"projections": [one]}, roles[1]: {"projections": [two]}}
        if chart
        else {roles[0]: {"projections": [one, two]}}
    )
    edit(folder, file, put("visual", "query", "queryState", value=state))
    where = AT if not chart else "page 'lineDetail': visual 'trend'"
    refused(folder, f"{where}: role {roles[1]}: {message}")


@pytest.mark.parametrize(("length", "accepted"), [(81, True), (82, False)])
def test_model_folder_name_length(length: int, accepted: bool) -> None:
    path = "../" + "A" * length + ".SemanticModel"
    assert (pbirread.MODEL_PATH_RE.fullmatch(path) is not None) is accepted
