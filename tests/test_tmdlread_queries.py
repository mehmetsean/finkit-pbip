import re
import shutil
from pathlib import Path

import pytest

from finkit.mquery import Query
from finkit.tmdlread import (
    Model,
    Partition,
    Table,
    check_expressions,
    parse_expressions,
    read_model,
)

ROOT = Path(__file__).resolve().parent.parent
DEFINITION = ROOT / "model" / "FinKit.SemanticModel" / "definition"
NAMES = [
    "LoadCsv",
    "OpenItemsAppended",
    "ReceivablesWithCustomer",
    "BudgetWide",
    "BudgetLong",
]
META = "[IsParameterQuery = true, IsParameterQueryRequired = true"


def fails(message: str) -> pytest.RaisesExc:
    return pytest.raises(ValueError, match=f"\\A{re.escape(message)}\\Z")


def copy_model(target: Path) -> Path:
    shutil.copytree(DEFINITION, target)
    return target


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1
    path.write_text(text.replace(old, new), encoding="utf-8")


def test_the_model_has_three_parameters_and_five_queries() -> None:
    model = read_model(DEFINITION)
    assert [p.split(" | ")[0] for p in model.parameters] == [
        "DataFolder",
        "FiscalStartMonth",
        "ReportDate",
    ]
    assert [q.name for q in model.queries] == NAMES
    assert model.parameters[2].endswith('Type = "Date"]')
    assert model.queries[0].text.startswith("(fileName as text, columnTypes as list)")


def test_parse_expressions_by_hand() -> None:
    text = (
        'expression P = 1 meta [IsParameterQuery = true, Type = "Number"]\n'
        "\n"
        "expression F =\n"
        "\t\t(x as text) =>\n"
        "\t\tlet\n"
        "\t\t    A = x\n"
        "\t\tin\n"
        "\t\t    A\n"
        "\n"
        "expression Q =\n"
        "\t\tlet B = F(P) in B\n"
        "\n"
    )
    parameters, queries = parse_expressions(text, "e.tmdl")
    assert parameters == ('P | [IsParameterQuery = true, Type = "Number"]',)
    assert queries == (
        Query("F", "(x as text) =>\nlet\n    A = x\nin\n    A"),
        Query("Q", "let B = F(P) in B"),
    )


def test_a_query_at_the_end_of_the_file_without_a_blank_line_is_read() -> None:
    _, queries = parse_expressions("expression Q =\n\t\tlet B = 1 in B", "e.tmdl")
    assert queries == (Query("Q", "let B = 1 in B"),)


def test_a_parameter_after_a_query_is_read() -> None:
    text = "expression Q =\n\t\tlet B = 1 in B\nexpression P = 1 meta [x]\n"
    parameters, queries = parse_expressions(text, "e.tmdl")
    assert parameters == ("P | [x]",)
    assert [q.name for q in queries] == ["Q"]


@pytest.mark.parametrize(
    ("text", "line"),
    [
        ("expression Q =\n\tlet B = 1 in B\n", 2),
        ("expression Q =\n\t\tlet B = 1 in B\n\n\t\tmore\n", 4),
        ("expression Q =\n\t\tlet B = 1 in B\nlet\n", 3),
        ("expression Q = \n\t\tlet B = 1 in B\n", 1),
        ("expression Q=\n\t\tlet B = 1 in B\n", 1),
        ("\tlet B = 1 in B\n", 1),
    ],
)
def test_other_shapes_are_refused(text: str, line: int) -> None:
    with fails(f"e.tmdl: line {line}: unexpected text"):
        parse_expressions(text, "e.tmdl")


def test_a_one_line_expression_without_meta_is_refused() -> None:
    with fails("e.tmdl: line 2: a parameter line needs a meta clause"):
        parse_expressions("expression P = 1 meta [x]\nexpression Q = 2\n", "e.tmdl")
    with fails("e.tmdl: line 1: a parameter line needs a meta clause"):
        parse_expressions("expression Q = let a = 1 in a\n", "e.tmdl")
    with fails("e.tmdl: line 1: a parameter line needs a meta clause"):
        parse_expressions("expression Q = 1 meta\n", "e.tmdl")
    with fails("e.tmdl: line 1: a parameter line needs a meta clause"):
        parse_expressions("expression Q = 1 meta x\n", "e.tmdl")


def test_an_empty_query_is_refused_by_the_checker(tmp_path: Path) -> None:
    target = copy_model(tmp_path / "a")
    path = target / "expressions.tmdl"
    path.write_text(
        path.read_text(encoding="utf-8") + "\nexpression Empty =\n", encoding="utf-8"
    )
    with fails("query 'Empty': the text must have 1 to 20000 characters"):
        read_model(target)


@pytest.mark.parametrize(
    ("file", "old", "new", "message"),
    [
        (
            "expressions.tmdl",
            "Table.Combine(",
            "Table.Fake(",
            "query 'OpenItemsAppended': step 'Combined': 'Table.Fake' is not an "
            "accepted function",
        ),
        (
            "expressions.tmdl",
            "each Duration.Days(ReportDate",
            "each Duration.Days(Reportdate",
            "query 'OpenItemsAppended': step 'Aged': 'Reportdate' is not defined",
        ),
        (
            "expressions.tmdl",
            "    Expanded\n",
            "    Joined\n",
            "query 'ReceivablesWithCustomer': in names 'Joined', not the last step",
        ),
        (
            "expressions.tmdl",
            "Wide = BudgetWide,",
            "Wide = BudgetWid,",
            "query 'BudgetLong': step 'Wide': 'BudgetWid' is not defined",
        ),
        (
            "expressions.tmdl",
            "Budget = LoadCsv(",
            "Budget = BudgetLong, Unused = LoadCsv(",
            "query 'BudgetWide': queries refer to each other in a circle: "
            "'BudgetWide', 'BudgetLong', 'BudgetWide'",
        ),
        (
            "expressions.tmdl",
            "expression LoadCsv =",
            "expression DataFolder =",
            "query 'DataFolder': has the name of a parameter",
        ),
        (
            "expressions.tmdl",
            "expression LoadCsv =",
            "expression BudgetWide =",
            "query 'BudgetWide': appears twice",
        ),
        (
            "tables/DimCustomer.tmdl",
            "Csv.Document(",
            "Web.Page(",
            "query 'DimCustomer.DimCustomer': step 'Source': 'Web.Page' is not an "
            "accepted function",
        ),
        (
            "tables/DimDate.tmdl",
            "FiscalStartMonth = 1 then",
            "Fiscalstartmonth = 1 then",
            "query 'DimDate.DimDate': step 'Added1': 'Fiscalstartmonth' is not defined",
        ),
        (
            "tables/FactGL.tmdl",
            "File.Contents(DataFolder",
            "File.Contents(Datafolder",
            "query 'FactGL.FactGL': step 'Source': 'Datafolder' is not defined",
        ),
    ],
)
def test_a_bad_query_or_partition_stops_the_reader(
    tmp_path: Path, file: str, old: str, new: str, message: str
) -> None:
    target = copy_model(tmp_path / "m")
    edit(target / file, old, new)
    with fails(message):
        read_model(target)


def test_a_repeated_parameter_is_refused(tmp_path: Path) -> None:
    target = copy_model(tmp_path / "m")
    path = target / "expressions.tmdl"
    first = path.read_text(encoding="utf-8").split("\n")[0]
    path.write_text(first + "\n" + path.read_text(encoding="utf-8"), encoding="utf-8")
    with fails("model: parameter 'DataFolder' appears twice"):
        read_model(target)


def test_a_partition_that_is_not_m_is_not_checked() -> None:
    other = Partition("p", "calculated", "import", "not m at all")
    model = Model((Table("T", (), (), (other,)),), ())
    check_expressions(model)
    bad = Partition("p", "m", "import", "not m at all")
    with fails("query 'T.p': the text must start with let"):
        check_expressions(Model((Table("T", (), (), (bad,)),), ()))


def test_the_shipped_queries_use_a_known_parameter_and_other_queries() -> None:
    model = read_model(DEFINITION)
    text = {q.name: q.text for q in model.queries}
    assert "ReportDate" in text["OpenItemsAppended"]
    assert "BudgetWide" in text["BudgetLong"]
    for name in ("OpenItemsAppended", "ReceivablesWithCustomer", "BudgetWide"):
        assert "LoadCsv(" in text[name]
