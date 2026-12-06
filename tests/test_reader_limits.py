import ast
import importlib.util
import os
import re
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import replace
from pathlib import Path
from types import ModuleType

import pytest

from finkit import contract, tmdlread
from finkit.calcview import apply_item
from finkit.cli import main
from finkit.compare import load_expected
from finkit.contract import (
    MAX_TEXT,
    calc_snapshot_of,
    check_contract,
    contract_of,
    contract_texts,
    field_snapshot_of,
    filter_snapshot_of,
    parse_contract,
    snapshot_of,
)
from finkit.fieldparam import NOTE, parse_rows
from finkit.fieldview import choose
from finkit.roleview import reach, visible
from finkit.tmdlread import (
    MAX_META,
    MAX_NAME,
    MAX_TOTAL,
    MAX_VALUE,
    Column,
    Measure,
    Model,
    Partition,
    Relationship,
    Table,
    check_calc_groups,
    check_field_parameters,
    fold,
    parse_expressions,
    parse_head,
    parse_relationships,
    parse_role,
    parse_table,
    read_model,
    split_end,
)

ROOT = Path(__file__).resolve().parent.parent
DEFINITION = ROOT / "model" / "FinKit.SemanticModel" / "definition"
FOLDER = ROOT / "contract"
MODEL = read_model(DEFINITION)
SELECTOR = (DEFINITION / "tables" / "MetricSelector.tmdl").read_text("utf-8")
DESCRIBED = "a /// line is accepted only directly before a column, measure or partition"
M = "\tpartition T = m\n\t\tmode: import\n\t\tsource =\n"
CALC = "\tpartition T = calculated\n\t\tmode: import\n\t\tsource =\n"


def fails(message: str) -> pytest.RaisesExc:
    return pytest.raises(ValueError, match=f"^{re.escape(message)}$")


def work(tmp_path: Path) -> tuple[Path, Path]:
    model = tmp_path / "definition"
    folder = tmp_path / "contract"
    for source, target in ((DEFINITION, model), (FOLDER, folder)):
        for path in source.rglob("*"):
            if path.is_file():
                made = target / path.relative_to(source)
                made.parent.mkdir(parents=True, exist_ok=True)
                made.write_bytes(path.read_bytes())
    return model, folder


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, old
    path.write_text(text.replace(old, new), encoding="utf-8")


def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "make_contract", ROOT / "scripts" / "make_contract.py"
    )
    assert spec is not None and spec.loader is not None
    made = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(made)
    return made


@pytest.mark.parametrize(
    ("page", "start"),
    [
        ("docs/mapping.md", "Status:"),
        ("docs/design.md", "Status:"),
        ("docs/spec.md", "Status:"),
        ("README.md", "Version "),
    ],
)
def test_every_status_line_names_every_shipped_piece(page: str, start: str) -> None:
    lines = (ROOT / page).read_text("utf-8").splitlines()
    status = next(x for x in lines if x.startswith(start)).lower()
    for pattern in (
        r"five shared (power query m|m) queries",
        r"three (row level )?security roles",
        r"one calculation group",
        r"one field parameter table",
        r"one report in pbir text",
    ):
        assert re.search(pattern, status), pattern
    assert len(MODEL.queries) == 5 and len(MODEL.roles) == 3
    assert "not run on an engine" in status or "been run on an engine" in status


def test_every_comment_has_at_most_two_words() -> None:
    found = []
    seen = 0
    paths = [ROOT / "tools" / "tmdlcheck" / "Program.cs"]
    for folder in ("src", "scripts", "benchmarks", "tests"):
        paths += sorted((ROOT / folder).rglob("*.py"))
    for path in paths:
        mark = "//" if path.suffix == ".cs" else "#"
        for line in path.read_text("utf-8").splitlines():
            if line.lstrip().startswith(mark) and not line.startswith("#!"):
                seen += 1
                if len(line.lstrip().removeprefix(mark).split()) > 2:
                    found.append(f"{path.name}: {line}")
    assert seen > 0
    assert found == []


def test_a_long_partition_mode_is_refused() -> None:
    head = "table T\n\n\tpartition T = m\n\t\tmode: "
    parse_table(head + "m" * MAX_VALUE, "T.tmdl")
    with pytest.raises(
        ValueError,
        match="^"
        + re.escape("T.tmdl: line 4: 'mode' is longer than 100 characters")
        + "$",
    ):
        parse_table(head + "m" * (MAX_VALUE + 1), "T.tmdl")


def test_the_documented_limits_are_the_code_ones() -> None:
    mapping = (ROOT / "docs" / "mapping.md").read_text("utf-8")
    log = (ROOT / "CHANGELOG.md").read_text("utf-8")
    for text in (
        f"longer than {MAX_NAME} characters",
        f"database key over {MAX_VALUE} characters",
        f"a parameter meta text over {MAX_META} characters",
        f"More than {MAX_TOTAL} bytes over all files",
        f"cut after {contract.MAX_PROBLEM} characters",
        f"a contract line over {contract.MAX_TEXT} characters",
        f"more than {contract.MAX_ITEMS} lines in a section",
        f"a file over {contract.MAX_BYTES} bytes",
    ):
        assert text in mapping, text
    for text in (
        f"over {MAX_NAME} characters",
        f"more than {MAX_TOTAL} bytes",
        f"up to {contract.MAX_TEXT} characters",
        f"problem lines up to {contract.MAX_PROBLEM}",
    ):
        assert text in log, text
    design = (ROOT / "docs" / "design.md").read_text("utf-8")
    assert f"together at {MAX_TOTAL} bytes" in design


@pytest.mark.parametrize(
    "number", ["0013-role-filters", "0015-calculation", "0016-field-parameters"]
)
def test_no_decision_record_claims_that_any_other_line_is_refused(
    number: str,
) -> None:
    (path,) = (ROOT / "docs" / "adr").glob(f"{number}*.md")
    text = path.read_text("utf-8")
    assert "refuses any other line" not in text
    assert "with any other line" not in text
    assert "blank lines" in text


def test_the_lines_the_field_record_calls_accepted_are_accepted() -> None:
    text = SELECTOR.replace("\n\tcolumn ", "\n\t/// x\n\tcolumn ")
    text = text.replace("\n\tpartition ", "\n\n\t/// x\n\tpartition ")
    text = text.replace("\t\tisHidden\n", "\t\tdescription: x\n\t\tdisplayFolder: y\n")
    table = parse_table(text.replace("[Actual]", "[ACTUAL]"), "t.tmdl")
    tables = tuple(table if t.name == table.name else t for t in MODEL.tables)
    check_field_parameters(replace(MODEL, tables=tables))


def test_every_docstring_has_at_most_two_words() -> None:
    found = []
    seen = 0
    for folder in ("src", "scripts", "benchmarks", "tests"):
        for path in sorted((ROOT / folder).rglob("*.py")):
            for node in ast.walk(ast.parse(path.read_text("utf-8"))):
                if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef):
                    text = ast.get_docstring(node)
                    if text:
                        seen += 1
                        if len(text.split()) > 2:
                            found.append(f"{path.name}: {text}")
    assert seen > 20
    assert found == []


@pytest.mark.parametrize("head", [M, CALC])
def test_a_source_needs_the_mode_first(head: str) -> None:
    late = head.replace("\t\tmode: import\n", "")
    text = "table T\n\n" + late + "\t\t\t\t{\n\t\tmode: import\n"
    with fails("T.tmdl: line 4: mode must come before source"):
        parse_table(text, "T.tmdl")


def test_a_mode_inside_the_rows_is_refused(tmp_path: Path) -> None:
    model, folder = work(tmp_path)
    path = model / "tables" / "MetricSelector.tmdl"
    edit(path, "\t\tmode: import\n", "")
    edit(path, "\t\t\t\t{\n\t\t\t\t    (", "\t\t\t\t{\n\t\tmode: import\n\t\t\t\t    (")
    with pytest.raises(
        ValueError,
        match="^"
        + re.escape("tables/MetricSelector.tmdl: line 30: mode must come before source")
        + "$",
    ):
        check_contract(model, folder)


@pytest.mark.parametrize("place", ["inside", "after"])
def test_a_second_mode_in_or_after_the_source_is_refused(place: str) -> None:
    body = "\t\t\t\tlet\n" if place == "inside" else "\t\t\t\tlet\n\n"
    text = "table T\n\n" + M + body + "\t\tmode: import\n"
    with pytest.raises(
        ValueError,
        match="^"
        + re.escape(
            "T.tmdl: line 7: unexpected text"
            if place == "inside"
            else "T.tmdl: line 8: unexpected text"
        )
        + "$",
    ):
        parse_table(text, "T.tmdl")


@pytest.mark.parametrize(
    "text",
    [
        "\t/// a\n\tcolumn a\n",
        "\t/// a\n\t/// b\n\tmeasure M = 1\n",
        "\t/// a\n" + M + "\t\t\t\tlet\n",
        M + "\t\t\t\tlet\n\n\t/// a\n\tcolumn a\n",
    ],
)
def test_a_description_before_an_object_is_read(text: str) -> None:
    parse_table("table T\n\n" + text, "T.tmdl")


def selector_with(after: str) -> str:
    assert SELECTOR.count(after) == 1, after
    return SELECTOR.replace(after, after + "\t/// x\n")


@pytest.mark.parametrize(
    "text",
    [
        "table T\n\n" + M + "\t\t\t\tlet\n\t/// x\n\t\t\t\tin\n",
        "table T\n\n\tmeasure M =\n\t\t\t1 +\n\t/// x\n\t\t\t2\n",
        "table T\n\n\tcolumn a\n\t/// x\n\t\tisHidden\n",
        "table T\n\n\t/// x\n\n\tcolumn a\n",
        "table T\n\n\t/// x\n\tdataCategory: Time\n",
        "table T\n\n\t/// x\n\tcalculationGroup\n",
        "table T\n\n\tcolumn a\n\t/// x\n",
        "table T\n\n\tcolumn a\n\t/// x",
        selector_with('\t\t\t\t{\n\t\t\t\t  "version": 3,\n'),
        selector_with("\t\trelatedColumnDetails\n"),
        selector_with("[Actual]), 0),\n"),
        selector_with("[Prior Year]), 3)\n\t\t\t\t}\n"),
    ],
)
def test_a_description_anywhere_else_is_refused(text: str) -> None:
    rows = text.split("\n")
    last = next(n for n, x in enumerate(rows, 1) if x.startswith("\t///"))
    with fails(f"T.tmdl: line {last}: {DESCRIBED}"):
        parse_table(text, "T.tmdl")


def test_a_description_in_the_other_files_is_refused() -> None:
    with pytest.raises(
        ValueError, match="^" + re.escape("r.tmdl: line 1: unexpected text") + "$"
    ):
        parse_relationships("\t/// x\n", "r.tmdl")
    with pytest.raises(
        ValueError, match="^" + re.escape("model.tmdl: line 2: unexpected text") + "$"
    ):
        parse_head("model Model\n\t/// x\n", "model.tmdl", "model")
    with pytest.raises(
        ValueError,
        match="^" + re.escape("database.tmdl: line 2: unexpected text") + "$",
    ):
        parse_head("database D\n\t/// x\n", "database.tmdl", "database")
    with pytest.raises(
        ValueError, match="^" + re.escape("e.tmdl: line 1: unexpected text") + "$"
    ):
        parse_expressions("/// x\n", "e.tmdl")
    with pytest.raises(
        ValueError, match="^" + re.escape("R.tmdl: line 3: unexpected text") + "$"
    ):
        parse_role("role R\n\tmodelPermission: read\n\t/// x\n", "R.tmdl")


@pytest.mark.parametrize("kind", ["M", "Calculated", "CALCULATED", "entity", "query"])
def test_another_partition_kind_is_refused(kind: str) -> None:
    text = f"table T\n\n\tpartition T = {kind}\n"
    with fails(f"T.tmdl: line 3: partition kind must be m or calculated: '{kind}'"):
        parse_table(text, "T.tmdl")


BAD_ENDS = [
    "TimeCalc.a.b",
    "TimeCalc.Name'",
    "'TimeCalc.Name'",
    "'TimeCalc'.a.b",
    "TimeCalc",
    ".a",
    "a.",
    "a..b",
    "''.a",
    "a:b.c",
]


@pytest.mark.parametrize("end", BAD_ENDS)
def test_a_relationship_end_must_be_table_dot_column(end: str) -> None:
    message = f"relationship end {ascii(end)} is not table.column"
    with fails(message):
        split_end(end)
    text = f"relationship r\n\tfromColumn: {end}\n\ttoColumn: B.k\n"
    with fails(f"r.tmdl: line 2: {message}"):
        parse_relationships(text, "r.tmdl")
    link = Relationship("B.k", end, "many", "one", "oneDirection", True)
    with fails(message):
        check_calc_groups(replace(MODEL, relationships=(link,)))
    with fails(message):
        check_field_parameters(replace(MODEL, relationships=(link,)))


def test_the_total_byte_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    total = sum(p.stat().st_size for p in DEFINITION.rglob("*.tmdl"))
    assert MAX_TOTAL == 20_000_000
    monkeypatch.setattr(tmdlread, "MAX_TOTAL", total)
    read_model(DEFINITION)
    monkeypatch.setattr(tmdlread, "MAX_TOTAL", total - 1)
    with fails(f"definition: more than {total - 1} bytes in total"):
        read_model(DEFINITION)


def test_the_top_listing_stops_early(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    model, _ = work(tmp_path)
    for number in range(50):
        (model / f"x{number}").write_text("x", encoding="utf-8")
    real = os.scandir
    taken: list[str] = []

    def counted(entries: Iterator["os.DirEntry[str]"]) -> Iterator["os.DirEntry[str]"]:
        for entry in entries:
            taken.append(entry.name)
            yield entry

    @contextmanager
    def scan(path: Path) -> Iterator[Iterator["os.DirEntry[str]"]]:
        with real(path) as entries:
            yield counted(entries)

    wrapped: object = scan
    assert isinstance(scan(model), AbstractContextManager)
    total = len(list(model.iterdir()))
    monkeypatch.setattr(os, "scandir", wrapped)
    with pytest.raises(ValueError) as caught:
        read_model(model)
    first = sorted(name for name in taken if name.startswith("x"))[0]
    expected = f"{first}: not an expected file or folder of the model definition"
    assert str(caught.value) == expected
    assert len(taken) == 7 < total


def test_a_linked_contract_folder_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    model, folder = work(tmp_path)
    link = tmp_path / "linked"
    link.symlink_to(folder)
    message = "linked: is a symbolic link, not read"
    with fails(message):
        check_contract(model, link)
    shipped = str(DEFINITION.parent)
    assert main(["check", shipped, "--contract", str(link)]) == 1
    assert message in "".join(capsys.readouterr())


def test_the_script_does_not_write_into_a_linked_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = script()
    target = tmp_path / "target"
    target.mkdir()
    (tmp_path / "linked").symlink_to(target)
    monkeypatch.setattr(made, "FOLDER", tmp_path / "linked")
    with fails("linked: is a symbolic link, not read"):
        made.write_all()
    assert list(target.iterdir()) == []


@pytest.mark.parametrize(
    ("name", "limit", "message"),
    [
        ("MAX_ITEMS", 3, "model.json: tables has more than 3 items"),
        ("MAX_BYTES", 100, "model.json: file is larger than 100 bytes"),
        (
            "MAX_TEXT",
            5,
            "model.json: tables must hold non-empty text of at most 5 characters",
        ),
    ],
)
def test_the_script_writes_nothing_the_check_refuses(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    limit: int,
    message: str,
) -> None:
    made = script()
    monkeypatch.setattr(made, "FOLDER", tmp_path / "out")
    monkeypatch.setattr(contract, name, limit)
    with fails(message):
        made.write_all()
    assert not (tmp_path / "out").exists()


def long(letter: str, size: int = MAX_NAME) -> str:
    return letter * size


VALUES = ["dataType", "formatString", "summarizeBy", "sourceColumn"]


@pytest.mark.parametrize("key", VALUES)
def test_a_column_value_cap_and_bar(key: str) -> None:
    head = f"table T\n\n\tcolumn a\n\t\t{key}: "
    parse_table(head + "v" * MAX_VALUE + "\n", "T.tmdl")
    with fails(f"T.tmdl: line 4: '{key}' is longer than {MAX_VALUE} characters"):
        parse_table(head + "v" * (MAX_VALUE + 1) + "\n", "T.tmdl")
    with fails(f"T.tmdl: line 4: '{key}' cannot hold the character |"):
        parse_table(head + "a | hidden\n", "T.tmdl")


def test_the_other_value_caps() -> None:
    category = "table T\n\tdataCategory: "
    parse_table(category + "v" * MAX_VALUE, "T.tmdl")
    with pytest.raises(
        ValueError,
        match="^"
        + re.escape("T.tmdl: line 2: 'dataCategory' is longer than 100 characters")
        + "$",
    ):
        parse_table(category + "v" * (MAX_VALUE + 1), "T.tmdl")
    head = "model Model\n\tculture: "
    parse_head(head + "v" * MAX_VALUE, "model.tmdl", "model")
    with pytest.raises(
        ValueError,
        match="^"
        + re.escape("model.tmdl: line 2: 'culture' is longer than 100 characters")
        + "$",
    ):
        parse_head(head + "v" * (MAX_VALUE + 1), "model.tmdl", "model")
    key = "model Model\n\t" + "k" * (MAX_NAME + 1) + ": a\n"
    with pytest.raises(
        ValueError,
        match="^"
        + re.escape("model.tmdl: line 2: 'key' is longer than 100 characters")
        + "$",
    ):
        parse_head(key, "model.tmdl", "model")
    meta = "[" + "m" * (MAX_META - 2) + "]"
    parse_expressions(f"expression P = 1 meta {meta}\n", "e.tmdl")
    with pytest.raises(
        ValueError,
        match="^"
        + re.escape("e.tmdl: line 1: 'meta' is longer than 300 characters")
        + "$",
    ):
        parse_expressions(f"expression P = 1 meta {meta}x\n", "e.tmdl")


def named(name: str) -> dict[str, str]:
    read = "\tmodelPermission: read\n"
    return {
        "table": f"table {name}\n",
        "column": f"table T\n\n\tcolumn {name}\n",
        "measure": f"table T\n\n\tmeasure {name} = 1\n",
        "partition": f"table T\n\n\tpartition {name} = m\n",
        "sort": f"table T\n\n\tcolumn a\n\t\tsortByColumn: {name}\n",
        "group": f"table T\n\n\tcolumn a\n\n\t\trelatedColumnDetails\n\t\t\tgroupByColumn: {name}\n",
        "relationship": f"relationship {name}\n\tfromColumn: A.a\n\ttoColumn: B.b\n",
        "end": f"relationship r\n\tfromColumn: {name}.a\n\ttoColumn: B.b\n",
        "ref": f"model Model\n\nref table {name}\n",
        "permission": f"role R\n{read}\ttablePermission {name} = FALSE()\n",
        "expression": f"expression {name} =\n\t\tlet\n",
        "role": f"role {name}\n{read}",
    }


def parse(where: str, name: str) -> None:
    text = named(name)[where]
    if where in ("relationship", "end"):
        parse_relationships(text, "r.tmdl")
    elif where == "ref":
        parse_head(text, "model.tmdl", "model")
    elif where in ("permission", "role"):
        parse_role(text, "R.tmdl")
    elif where == "expression":
        parse_expressions(text, "e.tmdl")
    else:
        parse_table(text, "T.tmdl")


PLACES = sorted(named("x"))
CAP_LINES = {
    "table": 1,
    "column": 3,
    "measure": 3,
    "partition": 3,
    "sort": 4,
    "relationship": 1,
    "end": 2,
    "ref": 3,
    "permission": 3,
    "expression": 1,
    "role": 1,
    "group": 0,
}


@pytest.mark.parametrize("where", PLACES)
def test_a_name_cap_on_both_sides(where: str) -> None:
    parse(where, long("n"))
    rule = "name is longer than 100 characters"
    file = {**NAME_FILES, "role": "R"}.get(where, "T") + ".tmdl"
    message = f"{file}: line {CAP_LINES[where]}: {rule}"
    if where == "group":
        message = f"{file}: {rule}. {NOTE}"
    with fails(message):
        parse(where, long("n", MAX_NAME + 1))


NAME_LINES = {
    "table": 1,
    "column": 3,
    "measure": 3,
    "partition": 3,
    "sort": 4,
    "relationship": 1,
    "end": 2,
    "ref": 3,
    "permission": 3,
    "expression": 1,
}
NAME_FILES = {
    "relationship": "r",
    "end": "r",
    "ref": "model",
    "permission": "R",
    "expression": "e",
}
PRINTABLE = "must be printable ASCII with no | and no space at either end"
QUOTES = "must be in single quotes"


def refusal(where: str, name: str, rule: str) -> str:
    file = NAME_FILES.get(where, "T") + ".tmdl"
    if where == "group":
        return f"{file}: name {ascii(name)} {rule}. {NOTE}"
    return f"{file}: line {NAME_LINES[where]}: name {ascii(name)} {rule}"


@pytest.mark.parametrize("where", [x for x in PLACES if x != "role"])
@pytest.mark.parametrize(
    "name", ["a|b", "stra\u00dfe", "\u017fum", "\ufb01n", "\u212a", "a\x1bb"]
)
def test_a_name_outside_printable_ascii_is_refused(where: str, name: str) -> None:
    with fails(refusal(where, name, PRINTABLE)):
        parse(where, name)


@pytest.mark.parametrize(
    "where",
    [
        "table",
        "column",
        "partition",
        "sort",
        "group",
        "relationship",
        "end",
        "ref",
        "permission",
        "expression",
    ],
)
@pytest.mark.parametrize("name", ["a.b", "a:b", "a=b", "a'b", "'ab", "ab'"])
def test_a_name_that_needs_quotes_is_refused(where: str, name: str) -> None:
    if where == "expression" and name == "a=b":
        name = "a:=b"
    message = refusal(where, name, QUOTES)
    if where == "end":
        shown = ascii(f"{name}.a")
        message = f"r.tmdl: line 2: relationship end {shown} is not table.column"
    if where == "permission" and ("=" in name or "'" in name):
        message = "R.tmdl: line 3: unexpected text"
    if where == "expression" and name.startswith("'"):
        message = "e.tmdl: line 1: a quoted expression name is not accepted"
    with fails(message):
        parse(where, name)


@pytest.mark.parametrize(
    ("value", "name", "rule"),
    [
        ("MetricSelector Order", "MetricSelector Order", QUOTES),
        ("a\tb", "a\tb", QUOTES),
        ("' a'", " a", PRINTABLE),
        ("'a '", "a ", PRINTABLE),
        ("'   '", "   ", PRINTABLE),
    ],
)
def test_an_unquoted_or_padded_sort_column_is_refused(
    value: str, name: str, rule: str
) -> None:
    text = f"table T\n\n\tcolumn a\n\t\tsortByColumn: {value}\n"
    with fails(refusal("sort", name, rule)):
        parse_table(text, "T.tmdl")


def test_the_shipped_selector_with_an_unquoted_sort_column(tmp_path: Path) -> None:
    model, folder = work(tmp_path)
    path = model / "tables" / "MetricSelector.tmdl"
    old = "sourceColumn: [Value1]\n\t\tsortByColumn: 'MetricSelector Order'"
    edit(path, old, old.replace("'", ""))
    with pytest.raises(
        ValueError,
        match="^"
        + re.escape(
            "tables/MetricSelector.tmdl: line 6: name 'MetricSelector Order' must be in single quotes"
        )
        + "$",
    ):
        check_contract(model, folder)


def largest() -> Model:
    table = "'" + long("t") + "'"
    value = "v" * MAX_VALUE
    lines = [f"table {table}", "", f"\tcolumn {long('c')}"]
    lines += [f"\t\t{key}: {value}" for key in VALUES]
    lines += ["\t\tisHidden", "\t\tisKey", f"\t\tsortByColumn: {long('c')}"]
    lines += ["", f"\tmeasure {long('m')} = 1", f"\t\tformatString: {value}", ""]
    parsed = parse_table("\n".join(lines), "t.tmdl")
    end = f"{table}.{long('c')}"
    links = parse_relationships(
        f"relationship r\n\tfromColumn: {end}\n\ttoColumn: {end}\n", "r.tmdl"
    )
    meta = "[" + "m" * (MAX_META - 2) + "]"
    parameters, _ = parse_expressions(
        f"expression {long('p')} = 1 meta {meta}\n", "e.tmdl"
    )
    return Model((parsed,), links, parameters=parameters)


def test_the_largest_names_and_values_fit_the_contract() -> None:
    texts = contract_texts(largest())
    found = parse_contract(texts["model.json"], "model.json")
    longest = max(len(x) for items in found.values() for x in items)
    assert 400 < longest <= MAX_TEXT == 2000


def test_the_largest_field_column_line_fits() -> None:
    value = "x" * MAX_VALUE
    column = Column(
        name=value,
        data_type=value,
        format_string=value,
        summarize_by=value,
        source=value,
        hidden=True,
        key=True,
        sort_by=value,
        group_by=value,
        metadata="x" * 40,
    )
    assert len("column " + contract._column("t" * 102, column)) + 300 < MAX_TEXT


CHANGES: list[Callable[[Column, str], Column]] = [
    lambda c, word: replace(c, data_type=word),
    lambda c, word: replace(c, format_string=word),
    lambda c, word: replace(c, summarize_by=word),
    lambda c, word: replace(c, source=word),
    lambda c, word: replace(c, sort_by=word),
]


@pytest.mark.parametrize("change", CHANGES)
@pytest.mark.parametrize("word", ["none", "default", "no type", "no format"])
def test_a_missing_property_never_reads_like_a_value(
    change: Callable[[Column, str], Column], word: str
) -> None:
    columns = [(t.name, c) for t in MODEL.tables for c in t.columns]
    assert len(columns) > 60
    for table, column in columns:
        empty = contract._column(table, change(column, ""))
        assert empty != contract._column(table, change(column, word))


@pytest.mark.parametrize(
    ("key", "word"),
    [
        ("formatString", "none"),
        ("dataType", "no type"),
        ("summarizeBy", "default"),
        ("sourceColumn", "none"),
    ],
)
def test_a_placeholder_word_in_a_file_fails_the_check(
    tmp_path: Path, key: str, word: str
) -> None:
    bare = parse_table("table T\n\n\tcolumn a\n", "T.tmdl")
    given = parse_table(f"table T\n\n\tcolumn a\n\t\t{key}: {word}\n", "T.tmdl")
    one = contract_of(Model((bare,), ()))["columns"]
    assert one != contract_of(Model((given,), ()))["columns"]


def test_field_group_and_metadata_words_differ_from_missing_ones() -> None:
    lines = contract_of(MODEL)["fieldParameters"]
    assert any(x.endswith("| no group by | no metadata") for x in lines)
    assert not any("by none" in x or "metadata none" in x for x in lines)


def test_dotted_table_names_give_distinct_contract_lines() -> None:
    def table(name: str, column: str) -> Table:
        part = Partition(column, "m", "import", "let a = 1 in a")
        return Table(name, (Column(column, "string", ""),), (), (part,))

    model = Model((table("a.b", "c"), table("a", "b.c")), ())
    found = contract_of(model)
    for section in ("columns", "partitions"):
        assert len(set(found[section])) == 2, section
    assert found["columns"][0].startswith("'a.b'.c | ")


@pytest.mark.parametrize(
    ("name", "target"),
    [
        ("\u017fum", "sum"),
        ("\u212a", "k"),
        ("stra\u00dfe", "strasse"),
        ("\ufb01n", "fin"),
    ],
)
def test_a_lookalike_measure_name_is_not_a_target(name: str, target: str) -> None:
    selector = next(t for t in MODEL.tables if t.name == "MetricSelector")
    source = f"{{\n    (\"A\", NAMEOF('H'[{target}]), 0)\n}}"
    part = replace(selector.partitions[0], source=source)
    holder = Table("H", (), (Measure(name, "1", "0", False),))
    model = Model((holder, replace(selector, partitions=(part,))), ())
    with pytest.raises(
        ValueError,
        match="^"
        + re.escape(
            "field parameter 'MetricSelector': "
            + ascii(f"'H'[{target}]")
            + " is not a measure of the model. The field parameter was not run on an engine"
        )
        + "$",
    ):
        check_field_parameters(model)
    assert fold(name) == name and fold("ABc") == "abc"


@pytest.mark.parametrize("name", ["\u017fum", "\u212a", "\u00e9", "a|b", "a\x7f"])
@pytest.mark.parametrize("row", ["NAMEOF('{}'[m])", "NAMEOF('T'[{}])"])
def test_a_row_target_must_be_printable_ascii(name: str, row: str) -> None:
    text = '{\n    ("A", ' + row.format(name) + ", 0)\n}"
    line = text.split("\n")[1]
    shown = f"field parameter row 1 is outside the grammar: {ascii(line if len(line) <= 80 else line[:76] + ' ...')}"
    with fails(f"{shown}. {NOTE}"):
        parse_rows(text)


def twice() -> Model:
    extra = Table("Other", (), (Measure("ACTUAL", "1", "0", False),))
    return replace(MODEL, tables=(*MODEL.tables, extra))


@pytest.mark.parametrize(
    "call",
    [
        lambda m: choose(
            m,
            "MetricSelector",
            "Actual",
            load_expected(ROOT / "tests" / "golden" / "seed-42.json"),
        ),
        lambda m: apply_item(m, "TimeCalc", "Current", {}, ()),
        lambda m: visible(m, {}, ("Payables",)),
        lambda m: reach(m, "Payables"),
        contract_of,
        snapshot_of,
        filter_snapshot_of,
        calc_snapshot_of,
        field_snapshot_of,
    ],
)
def test_a_measure_name_in_another_case_stops_every_entry_point(
    call: Callable[[Model], object],
) -> None:
    with fails("model: measure 'ACTUAL' appears twice"):
        call(twice())


def test_a_field_column_difference_is_shown_to_its_end(tmp_path: Path) -> None:
    model, folder = work(tmp_path)
    path = model / "tables" / "MetricSelector.tmdl"
    old = "\t\tisHidden\n\t\tsummarizeBy: none"
    edit(path, old, "\t\tformatString: " + "0" * 100 + "\n\t\tsummarizeBy: none")
    problems = check_contract(model, folder)
    shown = [x for x in problems if x.startswith("fieldParameters: in the model")]
    assert len(shown) == 1
    assert len(shown[0]) > 300
    assert shown[0].endswith("| metadata ParameterMetadata version 3 kind 2")


def test_a_quoted_expression_name_is_refused() -> None:
    line = "expression 'P' = 1 meta [IsParameterQuery=true]\n"
    with pytest.raises(
        ValueError,
        match="^"
        + re.escape("e.tmdl: line 1: a quoted expression name is not accepted")
        + "$",
    ):
        parse_expressions(line, "e.tmdl")


@pytest.mark.parametrize("name", ["model.json", "dax_snapshot.json"])
def test_the_script_does_not_write_through_a_linked_file(
    tmp_path: Path, name: str
) -> None:
    made = script()
    folder = tmp_path / "contract"
    folder.mkdir()
    target = tmp_path / "target.txt"
    target.write_text("keep", encoding="utf-8")
    (folder / name).symlink_to(target)
    made.FOLDER = folder
    with pytest.raises(
        ValueError, match="^" + re.escape(f"{name}: is a symbolic link, not read") + "$"
    ):
        made.write_all()
    assert target.read_text(encoding="utf-8") == "keep"
    assert [x.name for x in folder.iterdir()] == [name]
