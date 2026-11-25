import hashlib
import json
import re
import shutil
from pathlib import Path

import pytest

from finkit import contract
from finkit.contract import check_contract, contract_of, parse_contract
from finkit.mquery import Query
from finkit.tmdlread import Model, read_model

ROOT = Path(__file__).resolve().parent.parent
DEFINITION = ROOT / "model" / "FinKit.SemanticModel" / "definition"
FOLDER = ROOT / "contract"
NAMES = [
    "BudgetLong",
    "BudgetWide",
    "LoadCsv",
    "OpenItemsAppended",
    "ReceivablesWithCustomer",
]


def fails(message: str) -> pytest.RaisesExc:
    return pytest.raises(ValueError, match=f"\\A{re.escape(message)}\\Z")


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@pytest.fixture
def work(tmp_path: Path) -> tuple[Path, Path]:
    model = tmp_path / "definition"
    shutil.copytree(DEFINITION, model)
    shutil.copytree(FOLDER, tmp_path / "contract")
    return model, tmp_path / "contract"


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1
    path.write_text(text.replace(old, new), encoding="utf-8")


def test_queries_in_the_contract_by_hand() -> None:
    model = Model(
        (),
        (),
        queries=(
            Query("B", "let X = 1 in X"),
            Query("A", "(p as text) => let\n    X = p\nin X"),
        ),
    )
    assert contract_of(model)["queries"] == [
        "A | function | " + sha("(p as text) => let X = p in X"),
        "B | query | " + sha("let X = 1 in X"),
    ]


def test_the_committed_contract_lists_the_five_queries_and_the_date_parameter() -> None:
    found = parse_contract((FOLDER / "model.json").read_text(encoding="utf-8"), "m")
    assert [x.split(" | ")[0] for x in found["queries"]] == NAMES
    assert [x.split(" | ")[1] for x in found["queries"]] == [
        "query",
        "query",
        "function",
        "query",
        "query",
    ]
    assert [x.split(" | ")[0] for x in found["parameters"]] == [
        "DataFolder",
        "FiscalStartMonth",
        "ReportDate",
    ]
    for item in found["queries"]:
        assert re.fullmatch(r"\w+ \| (query|function) \| [0-9a-f]{64}", item)


def test_the_committed_contract_matches_the_model() -> None:
    assert check_contract(DEFINITION, FOLDER) == []


def test_a_contract_without_the_queries_section_is_refused() -> None:
    data = json.loads((FOLDER / "model.json").read_text(encoding="utf-8"))
    del data["queries"]
    with fails("model.json: missing key 'queries'"):
        parse_contract(json.dumps(data), "model.json")


@pytest.mark.parametrize("name", NAMES)
def test_a_changed_word_in_each_query_fails_the_gate(
    work: tuple[Path, Path], name: str
) -> None:
    model, folder = work
    path = model / "expressions.tmdl"
    text = path.read_text(encoding="utf-8")
    start = text.index(f"expression {name} =")
    spot = text.index('"', start)
    path.write_text(text[:spot] + '"x' + text[spot + 1 :], encoding="utf-8")
    problems = check_contract(model, folder)
    assert len(problems) == 2
    assert all(p.startswith("queries: ") for p in problems)
    assert any(f"in the contract, not in the model: {name} | " in p for p in problems)
    assert any(f"in the model, not in the contract: {name} | " in p for p in problems)


def test_a_new_query_fails_the_gate_until_the_contract_lists_it(
    work: tuple[Path, Path],
) -> None:
    model, folder = work
    path = model / "expressions.tmdl"
    text = path.read_text(encoding="utf-8").rstrip("\n")
    path.write_text(
        text + "\n\nexpression Extra =\n\t\tlet\n\t\t    A = 1\n\t\tin\n\t\t    A\n\n"
    )
    problems = check_contract(model, folder)
    assert problems == [
        "queries: in the model, not in the contract: Extra | query | "
        + sha("let A = 1 in A")
    ]


def test_a_removed_query_fails_the_gate(work: tuple[Path, Path]) -> None:
    model, folder = work
    path = model / "expressions.tmdl"
    text = path.read_text(encoding="utf-8")
    cut = text.index("expression BudgetLong =")
    path.write_text(text[:cut].rstrip("\n") + "\n\n", encoding="utf-8")
    problems = check_contract(model, folder)
    assert len(problems) == 1
    assert problems[0].startswith(
        "queries: in the contract, not in the model: BudgetLong | query | "
    )


def test_a_new_parameter_fails_the_gate(work: tuple[Path, Path]) -> None:
    model, folder = work
    path = model / "expressions.tmdl"
    meta = '#date(2025, 12, 31) meta [IsParameterQuery = true, Type = "Date"]'
    path.write_text(
        f"expression Other = {meta}\n\n" + path.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    problems = check_contract(model, folder)
    assert len(problems) == 1
    assert problems[0].startswith("parameters: in the model, not in the contract: ")


def test_spacing_inside_a_query_is_outside_the_contract(
    work: tuple[Path, Path],
) -> None:
    model, folder = work
    edit(model / "expressions.tmdl", "Pivot(Slim, Periods,", "Pivot(Slim,   Periods,")
    assert check_contract(model, folder) == []


def test_a_query_that_the_checker_refuses_cannot_pass_the_gate(
    work: tuple[Path, Path],
) -> None:
    model, folder = work
    edit(model / "expressions.tmdl", "Table.Pivot(", "Table.Pivots(")
    with fails(
        "query 'BudgetWide': step 'Wide': 'Table.Pivots' is not an accepted function"
    ):
        check_contract(model, folder)


def test_contract_text_is_written_the_same_way_as_the_file() -> None:
    text = contract.to_text(contract_of(read_model(DEFINITION)))
    assert text == (FOLDER / "model.json").read_text(encoding="utf-8")


def test_a_function_head_after_extra_indent_is_still_a_function() -> None:
    model = Model((), (), queries=(Query("A", "  (p as text) => let X = p in X"),))
    assert contract_of(model)["queries"] == [
        "A | function | " + sha("(p as text) => let X = p in X")
    ]
