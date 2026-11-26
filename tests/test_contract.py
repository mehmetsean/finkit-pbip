import importlib.util
import json
import re
import shutil
from pathlib import Path
from types import ModuleType

import pytest
from hypothesis import given
from hypothesis import strategies as st

from finkit import contract
from finkit.cli import main
from finkit.contract import (
    MAX_PROBLEM,
    MAX_SHOWN,
    MAX_TEXT,
    check_contract,
    contract_of,
    expression_hash,
    parse_contract,
    parse_snapshot,
    snapshot_of,
)
from finkit.tmdlread import Column, Measure, Model, Table, read_model

ROOT = Path(__file__).resolve().parent.parent
DEFINITION = ROOT / "model" / "FinKit.SemanticModel" / "definition"
FOLDER = ROOT / "contract"
HASH = "a" * 64


def fails(message: str) -> pytest.RaisesExc:
    return pytest.raises(ValueError, match="^" + re.escape(message) + "$")


def script() -> ModuleType:
    path = ROOT / "scripts" / "make_contract.py"
    spec = importlib.util.spec_from_file_location("make_contract", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def work(tmp_path: Path) -> tuple[Path, Path]:
    model = tmp_path / "definition"
    shutil.copytree(DEFINITION, model)
    shutil.copytree(FOLDER, tmp_path / "contract")
    return model, tmp_path / "contract"


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def test_the_shipped_model_matches_the_shipped_contract() -> None:
    assert check_contract(DEFINITION, FOLDER) == []


def test_the_files_are_what_the_script_writes() -> None:
    made = script()
    assert made.FOLDER == FOLDER
    for name, text in made.texts().items():
        assert (FOLDER / name).read_text(encoding="utf-8") == text
    assert sorted(p.name for p in FOLDER.iterdir()) == sorted(
        [*made.texts(), "NOTICE.txt"]
    )


def test_contract_facts_by_hand() -> None:
    data = json.loads((FOLDER / "model.json").read_text(encoding="utf-8"))
    assert len(data["tables"]) == 13
    assert "model discourageImplicitMeasures" in data["settings"]
    assert data["calcGroups"] == [
        "TimeCalc | precedence 10",
        "TimeCalc.Current | position 0 | measure format",
        "TimeCalc.PriorYear | position 2 | measure format",
        "TimeCalc.YTD | position 1 | measure format",
        "TimeCalc.YoYPercent | position 3 | own format",
    ]
    gl = "FactGL.amount_cents | type int64 | format 0 | summarize none"
    assert f"{gl} | source amount_cents | visible | not key" in data["columns"]
    date_key = "DimDate.date | type dateTime | format yyyy-mm-dd | summarize none"
    assert f"{date_key} | source date | visible | key" in data["columns"]
    assert "table DimDate dataCategory: Time" in data["settings"]
    assert "model culture: en-US" in data["settings"]
    assert "database compatibilityLevel: 1600" in data["settings"]
    assert len(data["partitions"]) == 12
    assert any(
        x.startswith("FactGL.FactGL | m | import | ") for x in data["partitions"]
    )
    assert len(data["parameters"]) == 3
    assert len(data["queries"]) == 5
    assert data["parameters"][0].startswith("DataFolder | [IsParameterQuery = true")
    one = "BridgeLeaf.line_id -> DimStatementLine.line_id"
    assert f"{one} | many to one | oneDirection | active" in data["relationships"]
    assert len(data["relationships"]) == 11
    assert "DimStatementLine.Variance Percent | 0 | visible" in data["measures"]
    assert "FactGL.Leaf Activity | #,0 | hidden" in data["measures"]
    assert len(data["measures"]) == 24
    snap = json.loads((FOLDER / "dax_snapshot.json").read_text(encoding="utf-8"))
    assert len(snap["measures"]) == 24
    assert len(snap["calc_items"]) == 4
    assert list(snap["calc_formats"]) == ["TimeCalc.YoYPercent"]
    rows = ["Actual", "Budget", "Prior year", "Variance percent"]
    assert list(snap["field_rows"]) == [f"MetricSelector.{x}" for x in rows]


def test_hash_by_hand() -> None:
    abc = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert expression_hash("abc") == abc
    assert expression_hash("  abc \n") == abc
    assert expression_hash("a\n    b") == expression_hash("a b")
    assert expression_hash("a b") != expression_hash("ab")
    assert expression_hash("a + b") != expression_hash("a - b")


def test_a_changed_expression_fails_until_the_snapshot_changes(
    work: tuple[Path, Path],
) -> None:
    model, folder = work
    edit(
        model / "tables" / "DimStatementLine.tmdl",
        "SIGN(V) * QUOTIENT",
        "SIGN(V) * 2 * QUOTIENT",
    )
    problems = check_contract(model, folder)
    assert len(problems) == 1
    assert problems[0].startswith(
        "snapshot: measure Variance Percent expression changed"
    )
    assert "not verified on an engine" in problems[0]
    snapshot = parse_snapshot(
        (folder / "dax_snapshot.json").read_text(encoding="utf-8"), "s"
    )
    new = snapshot_of(read_model(model))["Variance Percent"]
    assert snapshot["measures"]["Variance Percent"] != new
    snapshot["measures"]["Variance Percent"] = new
    (folder / "dax_snapshot.json").write_text(
        contract.to_text(snapshot), encoding="utf-8"
    )
    assert check_contract(model, folder) == []


def test_a_change_in_white_space_is_not_a_change(work: tuple[Path, Path]) -> None:
    model, folder = work
    edit(
        model / "tables" / "DimStatementLine.tmdl",
        "VAR V = [Variance]",
        "VAR   V   =   [Variance]",
    )
    assert check_contract(model, folder) == []


def test_a_changed_format_string_fails(work: tuple[Path, Path]) -> None:
    model, folder = work
    edit(
        model / "tables" / "DimStatementLine.tmdl",
        "\t\tformatString: 0\n",
        "\t\tformatString: 0.0\n",
    )
    problems = check_contract(model, folder)
    assert problems == [
        "measures: in the contract, not in the model: "
        "DimStatementLine.Variance Percent | 0 | visible",
        "measures: in the model, not in the contract: "
        "DimStatementLine.Variance Percent | 0.0 | visible",
    ]


def test_a_renamed_measure_fails_twice(work: tuple[Path, Path]) -> None:
    model, folder = work
    edit(
        model / "tables" / "FactAROpen.tmdl", "measure 'AR Current'", "measure 'AR Now'"
    )
    problems = check_contract(model, folder)
    assert "snapshot: measure AR Current is not in the model" in problems
    assert "snapshot: measure AR Now has no hash" in problems
    assert len(problems) == 4


def test_a_changed_column_and_relationship_fail(work: tuple[Path, Path]) -> None:
    model, folder = work
    edit(model / "tables" / "FactGL.tmdl", "dataType: int64", "dataType: double")
    edit(
        model / "relationships.tmdl",
        "toColumn: DimAccount.account_id",
        "toColumn: DimAccount.line_id",
    )
    problems = check_contract(model, folder)
    sections = sorted(p.split(":")[0] for p in problems)
    assert sections == ["columns"] * 2 + ["relationships"] * 2


def test_a_changed_relationship_property_fails(work: tuple[Path, Path]) -> None:
    model, folder = work
    path = model / "relationships.tmdl"
    changes = {
        "crossFilteringBehavior: bothDirections": "bothDirections",
        "isActive: false": "inactive",
        "fromCardinality: one\n\ttoCardinality: one": "one to one",
    }
    for line, shown in changes.items():
        text = path.read_text(encoding="utf-8")
        first = "\tfromColumn: FactGL.account_id\n"
        extra = "\t" + line + "\n"
        path.write_text(text.replace(first, first + extra, 1), encoding="utf-8")
        problems = check_contract(model, folder)
        assert len(problems) == 2, line
        assert shown in problems[1], line
        assert problems[0].startswith(
            "relationships: in the contract, not in the model: FactGL.account_id -> DimAccount.account_id | many to one | oneDirection | active"
        )
        path.write_text(text, encoding="utf-8")
    assert check_contract(model, folder) == []


@pytest.mark.parametrize(
    ("file", "old", "new", "section"),
    [
        ("tables/FactGL.tmdl", "summarizeBy: none", "summarizeBy: sum", "columns"),
        (
            "tables/FactGL.tmdl",
            "\t\tsourceColumn: je_id",
            "\t\tsourceColumn: je_id\n\t\tisHidden",
            "columns",
        ),
        ("tables/DimDate.tmdl", "\t\tisKey\n", "", "columns"),
        ("tables/FactGL.tmdl", "sourceColumn: je_id", "sourceColumn: other", "columns"),
        ("tables/FactGL.tmdl", 'Delimiter = ","', 'Delimiter = ";"', "partitions"),
        ("tables/FactGL.tmdl", "mode: import", "mode: directQuery", "partitions"),
        ("expressions.tmdl", 'Type = "Number"', 'Type = "Text"', "parameters"),
        ("model.tmdl", "culture: en-US", "culture: de-DE", "settings"),
        (
            "database.tmdl",
            "compatibilityLevel: 1600",
            "compatibilityLevel: 1500",
            "settings",
        ),
        ("tables/DimDate.tmdl", "\tdataCategory: Time\n", "", "settings"),
    ],
)
def test_every_pinned_property_fails_the_gate_when_it_changes(
    work: tuple[Path, Path], file: str, old: str, new: str, section: str
) -> None:
    model, folder = work
    edit(model / file, old, new)
    problems = check_contract(model, folder)
    assert len(problems) >= 1
    assert all(p.startswith(f"{section}: ") for p in problems), problems


def test_extra_text_after_a_measure_header_cannot_pass_the_gate(
    work: tuple[Path, Path],
) -> None:
    model, folder = work
    path = model / "tables" / "DimStatementLine.tmdl"
    edit(
        path,
        "measure Variance = [Actual] - [Budget]\n",
        "measure Variance = [Actual] - [Budget]\n\t\t\t+ 1\n",
    )
    with fails("tables/DimStatementLine.tmdl: line 22: unexpected text"):
        check_contract(model, folder)


def test_descriptions_and_display_folders_are_outside_the_contract(
    work: tuple[Path, Path],
) -> None:
    model, folder = work
    path = model / "tables" / "DimStatementLine.tmdl"
    edit(
        path,
        "measure Variance = [Actual] - [Budget]\n",
        "measure Variance = [Actual] - [Budget]\n\t\tdescription: a note\n\t\tdisplayFolder: Checks\n",
    )
    assert check_contract(model, folder) == []


def test_repeated_names_are_refused_not_hidden(work: tuple[Path, Path]) -> None:
    model, folder = work
    path = model / "tables" / "DimStatementLine.tmdl"
    edit(path, "\tmeasure Variance =", "\tmeasure Actual = 1\n\n\tmeasure Variance =")
    with fails("tables/DimStatementLine.tmdl: measure 'Actual' appears twice"):
        check_contract(model, folder)
    with pytest.raises(
        ValueError, match="^" + re.escape("model: measure 'Actual' appears twice") + "$"
    ):
        snapshot_of(
            Model(
                (
                    Table("A", (), (Measure("Actual", "1", "0", False),)),
                    Table("B", (), (Measure("Actual", "2", "0", False),)),
                ),
                (),
            )
        )
    with pytest.raises(
        ValueError, match="^" + re.escape("model: measure 'Actual' appears twice") + "$"
    ):
        contract_of(
            Model(
                (
                    Table(
                        "A",
                        (),
                        (
                            Measure("Actual", "1", "0", False),
                            Measure("Actual", "2", "0", False),
                        ),
                    ),
                ),
                (),
            )
        )
    with fails("model: table 'A' appears twice"):
        contract_of(Model((Table("A", (), ()), Table("A", (), ())), ()))
    with fails("model: column 'c' appears twice in 'A'"):
        contract_of(
            Model((Table("A", (Column("c", "s", ""), Column("c", "s", "")), ()),), ())
        )


def test_a_missing_table_fails(work: tuple[Path, Path]) -> None:
    model, folder = work
    (model / "tables" / "BridgeLeaf.tmdl").unlink()
    edit(model / "model.tmdl", "ref table BridgeLeaf\n", "")
    problems = check_contract(model, folder)
    assert "tables: in the contract, not in the model: BridgeLeaf" in problems
    assert any(
        p.startswith("columns: in the contract, not in the model: BridgeLeaf.factor")
        for p in problems
    )


def test_an_extra_table_fails(work: tuple[Path, Path]) -> None:
    model, folder = work
    shutil.copy(model / "tables" / "DimVendor.tmdl", model / "tables" / "DimExtra.tmdl")
    edit(model / "tables" / "DimExtra.tmdl", "table DimVendor", "table DimExtra")
    edit(
        model / "model.tmdl",
        "ref table DimVendor\n",
        "ref table DimVendor\nref table DimExtra\n",
    )
    assert "tables: in the model, not in the contract: DimExtra" in check_contract(
        model, folder
    )


def test_contract_text_with_a_control_character_is_escaped(
    work: tuple[Path, Path],
) -> None:
    model, folder = work
    edit(
        model / "tables" / "DimStatementLine.tmdl",
        "\t\tformatString: 0\n",
        "\t\tformatString: a\x1bb\n",
    )
    problems = check_contract(model, folder)
    assert any("a\\x1bb" in p for p in problems)
    assert all(p.isascii() and p.isprintable() for p in problems)


def good_contract() -> dict[str, list[str]]:
    return {
        "tables": ["A"],
        "columns": ["A.x string"],
        "relationships": [],
        "measures": [],
        "partitions": [],
        "settings": [],
        "parameters": [],
        "roles": [],
        "queries": [],
        "calcGroups": [],
        "fieldParameters": [],
    }


def test_parse_contract_accepts_the_good_shape() -> None:
    assert parse_contract(json.dumps(good_contract()), "c.json") == good_contract()


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("[]", "c.json: top level must be an object"),
        (
            "{",
            "c.json: not valid JSON, Expecting property name enclosed in double quotes",
        ),
        (
            '{"tables": [], "tables": []}',
            "c.json: not valid JSON, duplicate key 'tables'",
        ),
        ("{}", "c.json: missing key 'tables'"),
        (json.dumps({**good_contract(), "more": []}), "c.json: unknown key 'more'"),
        (
            json.dumps({**good_contract(), "tables": {}}),
            "c.json: tables must be a list",
        ),
        (
            json.dumps({**good_contract(), "tables": [1]}),
            "c.json: tables must hold non-empty text of at most 2000 characters",
        ),
        (
            json.dumps({**good_contract(), "tables": [" "]}),
            "c.json: tables must hold non-empty text of at most 2000 characters",
        ),
        (
            json.dumps({**good_contract(), "tables": ["x" * 2001]}),
            "c.json: tables must hold non-empty text of at most 2000 characters",
        ),
        (
            json.dumps({**good_contract(), "tables": ["A", "A"]}),
            "c.json: tables has a repeated item",
        ),
    ],
)
def test_parse_contract_errors(text: str, message: str) -> None:
    with fails(message):
        parse_contract(text, "c.json")


def test_parse_contract_item_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(contract, "MAX_ITEMS", 1)
    data = {**good_contract(), "tables": ["A", "B"]}
    with fails("c.json: tables has more than 1 items"):
        parse_contract(json.dumps(data), "c.json")


def snap(
    measures: str = "{}",
    filters: str = "{}",
    items: str = "{}",
    formats: str = "{}",
    rows: str = "{}",
) -> str:
    return (
        f'{{"measures": {measures}, "role_filters": {filters}, '
        f'"calc_items": {items}, "calc_formats": {formats}, '
        f'"field_rows": {rows}}}'
    )


NEEDS = "needs a 64 digit lowercase hex hash"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("[]", "s.json: top level must be an object"),
        ("{}", "s.json: missing key 'measures'"),
        ('{"measures": {}}', "s.json: missing key 'role_filters'"),
        ('{"role_filters": {}}', "s.json: missing key 'measures'"),
        (snap("[]"), "s.json: measures must be an object"),
        (snap(filters="[]"), "s.json: role_filters must be an object"),
        (snap(items="[]"), "s.json: calc_items must be an object"),
        (snap(formats="[]"), "s.json: calc_formats must be an object"),
        (
            '{"measures": {}, "role_filters": {}}',
            "s.json: missing key 'calc_items'",
        ),
        (
            '{"measures": {}, "role_filters": {}, "calc_items": {}}',
            "s.json: missing key 'calc_formats'",
        ),
        (
            '{"measures": {}, "role_filters": {}, "calc_items": {}, '
            '"calc_formats": {}}',
            "s.json: missing key 'field_rows'",
        ),
        (snap(rows="[]"), "s.json: field_rows must be an object"),
        (snap(rows='{"T.A": 1}'), f"s.json: field parameter row 'T.A' {NEEDS}"),
        (snap(items='{"T.A": 1}'), f"s.json: calculation item 'T.A' {NEEDS}"),
        (
            snap(formats='{"T.A": 1}'),
            f"s.json: calculation format string 'T.A' {NEEDS}",
        ),
        (snap('{"A": 1}'), f"s.json: measure 'A' {NEEDS}"),
        (snap('{"A": "' + "A" * 64 + '"}'), f"s.json: measure 'A' {NEEDS}"),
        (snap('{"A": "' + "a" * 63 + '"}'), f"s.json: measure 'A' {NEEDS}"),
        (snap('{"A": "' + "a" * 65 + '"}'), f"s.json: measure 'A' {NEEDS}"),
        (snap('{"A": "' + HASH + '\\n"}'), f"s.json: measure 'A' {NEEDS}"),
        (snap(filters='{"R on T": null}'), f"s.json: role filter 'R on T' {NEEDS}"),
        (
            snap(filters='{"R on T": "' + "g" * 64 + '"}'),
            f"s.json: role filter 'R on T' {NEEDS}",
        ),
        (
            snap(filters='{"' + "k" * 90 + '": 1}'),
            f"s.json: role filter '{'k' * 76} ...' {NEEDS}",
        ),
        (snap()[:-1] + ', "x": 1}', "s.json: unknown key 'x'"),
        (
            snap('{"A": "' + HASH + '", "A": "' + HASH + '"}'),
            "s.json: not valid JSON, duplicate key 'A'",
        ),
        (
            snap(filters='{"A": "' + HASH + '", "A": "' + HASH + '"}'),
            "s.json: not valid JSON, duplicate key 'A'",
        ),
    ],
)
def test_parse_snapshot_errors(text: str, message: str) -> None:
    with fails(message):
        parse_snapshot(text, "s.json")


def test_parse_snapshot_accepts_the_good_shape() -> None:
    text = snap('{"A": "' + HASH + '"}', '{"R on T": "' + "b" * 64 + '"}')
    assert parse_snapshot(text, "s.json") == {
        "measures": {"A": HASH},
        "role_filters": {"R on T": "b" * 64},
        "calc_items": {},
        "calc_formats": {},
        "field_rows": {},
    }


@pytest.mark.parametrize(
    ("text", "part"),
    [
        (snap('{"A": "' + HASH + '"}'), "measures"),
        (snap(filters='{"A": "' + HASH + '"}'), "role_filters"),
        (snap(items='{"A": "' + HASH + '"}'), "calc_items"),
        (snap(formats='{"A": "' + HASH + '"}'), "calc_formats"),
        (snap(rows='{"A": "' + HASH + '"}'), "field_rows"),
    ],
)
def test_parse_snapshot_item_cap(
    monkeypatch: pytest.MonkeyPatch, text: str, part: str
) -> None:
    assert parse_snapshot(text, "s.json")[part] == {"A": HASH}
    monkeypatch.setattr(contract, "MAX_ITEMS", 0)
    with fails(f"s.json: {part} has more than 0 items"):
        parse_snapshot(text, "s.json")


@given(st.text(max_size=120))
def test_parsers_return_or_raise_value_error(text: str) -> None:
    for parse in (parse_contract, parse_snapshot):
        try:
            parse(text, "x.json")
        except ValueError:
            pass


JSON_VALUES = st.recursive(
    st.none() | st.booleans() | st.integers() | st.text(max_size=5),
    lambda inner: (
        st.lists(inner, max_size=3)
        | st.dictionaries(
            st.sampled_from(
                [
                    "tables",
                    "columns",
                    "relationships",
                    "measures",
                    "partitions",
                    "settings",
                    "parameters",
                    "roles",
                    "queries",
                    "role_filters",
                    "calcGroups",
                    "calc_items",
                    "calc_formats",
                    "fieldParameters",
                    "field_rows",
                    "a",
                ]
            ),
            inner,
            max_size=5,
        )
    ),
    max_leaves=12,
)


@given(JSON_VALUES)
def test_parsers_on_random_json_values(value: object) -> None:
    for parse in (parse_contract, parse_snapshot):
        try:
            parse(json.dumps(value), "x.json")
        except ValueError:
            pass


def test_check_contract_file_errors(work: tuple[Path, Path]) -> None:
    model, folder = work
    (folder / "model.json").write_bytes(b"\xff")
    with fails("model.json: not valid UTF-8"):
        check_contract(model, folder)
    (folder / "model.json").unlink()
    with fails("model.json: required file not found"):
        check_contract(model, folder)


def test_check_contract_size_cap(
    work: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    model, folder = work
    monkeypatch.setattr(contract, "MAX_BYTES", 10)
    with fails("model.json: file is larger than 10 bytes"):
        check_contract(model, folder)


def test_check_contract_unreadable_file(
    work: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    model, folder = work

    def broken(path: Path, limit: int) -> bytes:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(contract, "read_limited", broken)
    with fails("model.json: could not read the file (Permission denied)"):
        check_contract(model, folder)


def test_cli_check_with_the_contract(capsys: pytest.CaptureFixture[str]) -> None:
    root = ROOT / "model" / "FinKit.SemanticModel"
    assert main(["check", str(root), "--contract", str(FOLDER)]) == 0
    passed = "report: PASS"
    closing = "The report was not opened in Power BI Desktop or the service"
    assert capsys.readouterr().out.splitlines() == [
        "files: PASS",
        "contract: PASS",
        f"{passed}. {closing}",
    ]
    assert main(["check", str(root)]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "files: PASS",
        "report: not checked (give --contract or --report)",
    ]
    report = str(root.parent / "FinKit.Report")
    assert main(["check", str(root), "--report", report]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "files: PASS",
        f"{passed} (no contract). {closing}",
    ]


def test_cli_check_prints_one_line_per_problem(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "FinKit.SemanticModel"
    shutil.copytree(ROOT / "model" / "FinKit.SemanticModel", root)
    edit(
        root / "definition" / "tables" / "DimStatementLine.tmdl",
        "SIGN(V) * QUOTIENT",
        "SIGN(V) * 2 * QUOTIENT",
    )
    assert main(["check", str(root), "--contract", str(FOLDER)]) == 1
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "files: PASS"
    assert len(lines) == 2
    assert lines[1].startswith("snapshot: measure Variance Percent expression changed")


def test_cli_check_bad_contract_folder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = ROOT / "model" / "FinKit.SemanticModel"
    assert main(["check", str(root), "--contract", str(tmp_path)]) == 1
    captured = capsys.readouterr()
    assert captured.out.splitlines() == ["files: PASS"]
    assert captured.err == "Error: model.json: required file not found\n"


def test_cli_check_does_not_read_the_contract_after_a_file_problem(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["check", str(tmp_path / "none"), "--contract", str(FOLDER)]) == 1
    assert "folder does not exist" in capsys.readouterr().out


def test_a_long_problem_line_is_cut(work: tuple[Path, Path]) -> None:
    model, folder = work
    path = folder / "model.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["settings"].append("\u00e9" * 1500)
    path.write_text(json.dumps(data), encoding="utf-8")
    (problem,) = check_contract(model, folder)
    assert len(problem) == 4000 and problem.endswith(" ...")


def test_contract_of_is_sorted_and_snapshot_is_sorted() -> None:
    model = read_model(DEFINITION)
    found = contract_of(model)
    assert all(v == sorted(v) for v in found.values())
    names = list(snapshot_of(model))
    assert names == sorted(names)


def test_the_model_differences_are_capped(work: tuple[Path, Path]) -> None:
    model, folder = work
    path = folder / "model.json"
    data = json.loads(path.read_text("utf-8"))
    data["tables"] += [f"x{n:04d}" for n in range(MAX_SHOWN + 2)]
    path.write_text(json.dumps(data), encoding="utf-8")
    found = check_contract(model, folder)
    assert len(found) == MAX_SHOWN + 1
    assert found[-1] == "contract: 2 more differences not shown"


@pytest.mark.parametrize(
    ("part", "end"),
    [
        ("measures", " is not in the model"),
        ("calc_items", " is not in the model"),
    ],
)
def test_a_long_snapshot_name_keeps_the_end_of_the_line(
    work: tuple[Path, Path], part: str, end: str
) -> None:
    model, folder = work
    path = folder / "dax_snapshot.json"
    data = json.loads(path.read_text("utf-8"))
    data[part]["\x01" * 3000] = "0" * 64
    path.write_text(json.dumps(data), encoding="utf-8")
    found = check_contract(model, folder)
    assert len(found) == 1
    assert found[0].endswith(end)
    assert len(found[0]) < MAX_PROBLEM


@pytest.mark.parametrize(
    ("extra", "end"),
    [(0, "n" * 4), (1, " ...")],
)
def test_a_cut_snapshot_name_is_marked(
    work: tuple[Path, Path], extra: int, end: str
) -> None:
    model, folder = work
    path = folder / "dax_snapshot.json"
    data = json.loads(path.read_text("utf-8"))
    name = "n" * (MAX_TEXT + extra)
    data["measures"][name] = "0" * 64
    path.write_text(json.dumps(data), encoding="utf-8")
    shown = "n" * (MAX_TEXT - 4) + end
    assert check_contract(model, folder) == [
        f"snapshot: measure {shown} is not in the model"
    ]
