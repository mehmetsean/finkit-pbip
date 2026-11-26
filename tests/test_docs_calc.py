import ast
import re
from pathlib import Path

import pytest

from finkit.calcgroup import (
    FORMAT_STRINGS,
    MAX_EXPRESSION,
    MAX_FORMAT,
    UNIT_MONTHS,
    parse_calculation,
)
from finkit.tmdlread import MAX_GROUPS, MAX_ITEM_NAME, MAX_ITEMS, read_model

ROOT = Path(__file__).resolve().parent.parent
MODEL = read_model(ROOT / "model" / "FinKit.SemanticModel" / "definition")
TITLE = "Calculation groups were not run on an engine"
GROUPS = [t for t in MODEL.tables if t.group is not None]


def text(*parts: str) -> str:
    return ROOT.joinpath(*parts).read_text(encoding="utf-8")


def section(page: str, title: str) -> str:
    return page.split(f"\n## {title}\n", 1)[1].split("\n## ", 1)[0]


def test_the_item_table_in_the_guide_is_the_model() -> None:
    assert [t.name for t in GROUPS] == ["TimeCalc"]
    group = GROUPS[0].group
    assert group is not None
    page = section(text("docs", "mapping.md"), "Calculation groups")
    lines = page.split("| Item | Expression | Format string |\n", 1)[1]
    rows = lines.split("\n\n", 1)[0].splitlines()
    assert rows[0] == "| --- | --- | --- |"
    shown = []
    for row in rows[1:]:
        assert row.startswith("| ") and row.endswith(" |"), row
        cells = row[2:-2].split(" | ")
        assert len(cells) == 3, row
        shown.append(cells)
    wanted = [
        [
            item.name,
            f"`{item.expression}`",
            f"`{item.format_string}`" if item.format_string else "none",
        ]
        for item in group.items
    ]
    assert shown == wanted
    assert len(shown) == 4
    assert f"precedence {group.precedence}" in page


def test_the_item_names_in_the_docs_are_the_model_ones() -> None:
    group = GROUPS[0].group
    assert group is not None
    names = [x.name for x in group.items]
    listed = f"{', '.join(names[:-1])} and {names[-1]}"
    for page in (
        text("README.md"),
        text("docs", "limits.md"),
        text("docs", "spec.md"),
        text("CHANGELOG.md"),
        text("docs", "adr", "0015-calculation-groups-as-checked-text.md"),
    ):
        assert listed in page
    assert "four items" in text("docs", "spec.md")
    assert len(names) == 4


def test_the_limits_in_the_docs_are_the_code_ones() -> None:
    page = section(text("docs", "mapping.md"), "Calculation groups")
    assert (
        f"at most {MAX_EXPRESSION} characters, a format string at most "
        f"{MAX_FORMAT}, and a group at most {MAX_ITEMS} items" in page
    )
    for shown in FORMAT_STRINGS:
        assert f"`{shown}`" in page
    assert "N a whole number from -999 to 999 except zero" in page
    call = "CALCULATE(SELECTEDMEASURE(), DATEADD(DimDate[date], {}, MONTH))"
    for good in (-999, 999):
        parse_calculation(call.format(good))
    for bad in (-1000, 0, 1000):
        made = call.format(bad)
        at = len("CALCULATE(SELECTEDMEASURE(), ") + 1
        message = (
            "calculation expression is outside the grammar at position "
            f"{at}: {ascii(made[at - 1 : at + 39])}"
        )
        with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
            parse_calculation(made)
    assert list(UNIT_MONTHS) == ["MONTH", "QUARTER", "YEAR"]
    assert "UNIT one of MONTH, QUARTER and YEAR" in page
    design = section(text("docs", "design.md"), "Calculation groups")
    assert f"capped at {MAX_EXPRESSION}" in design
    assert f"at most {MAX_ITEMS} in a file" in design
    assert f"at most {MAX_GROUPS} groups, so at most {MAX_GROUPS * MAX_ITEMS}" in design
    assert (
        f"An item name has at most {MAX_ITEM_NAME} characters, and a model at "
        f"most {MAX_GROUPS} calculation groups." in page
    )
    adr = text("docs", "adr", "0015-calculation-groups-as-checked-text.md")
    assert f"an item name over {MAX_ITEM_NAME} characters" in adr
    assert f"more than {MAX_GROUPS} groups" in adr


def test_the_docs_point_to_the_limits_section_and_the_adr() -> None:
    assert f"\n## {TITLE}\n" in text("docs", "limits.md")
    adr = text("docs", "adr", "0015-calculation-groups-as-checked-text.md")
    for page in (
        text("README.md"),
        text("docs", "mapping.md"),
        text("docs", "design.md"),
        adr,
    ):
        assert f'docs/limits.md, "{TITLE}"' in page
    for page in (text("README.md"), text("docs", "spec.md")):
        assert "docs/adr/0015-calculation-groups-as-checked-text.md" in page
    for head in (
        "Options:",
        "Decision:",
        "Consequences:",
        "Context:",
        "Status: accepted",
    ):
        assert head in adr


def test_the_docs_say_that_no_engine_ran_the_group() -> None:
    assert "The calculation group has not been run on an engine" in text("README.md")
    assert "not been run on an engine" in text(
        "docs", "adr", "0015-calculation-groups-as-checked-text.md"
    )
    limits = section(text("docs", "limits.md"), TITLE)
    assert "No engine has loaded it" in limits
    assert "printed `tmdl: PASS` with the TimeCalc table present" in limits


def test_the_grammar_module_imports_nothing_from_the_package() -> None:
    source = text("src", "finkit", "calcgroup.py")
    found: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found.update(a.name for a in node.names)
        if isinstance(node, ast.ImportFrom):
            assert node.level == 0
            found.add(node.module or "")
    assert found == {"re", "dataclasses"}


def measure(name: str) -> str:
    found = [m for t in MODEL.tables for m in t.measures if m.name == name]
    assert len(found) == 1
    return " ".join(found[0].expression.split())


def test_the_measure_text_behind_the_expected_engine_behavior() -> None:
    aging = [
        m.name
        for t in MODEL.tables
        if t.name in ("FactAROpen", "FactAPOpen")
        for m in t.measures
    ]
    assert len(aging) == 10
    for name in aging:
        assert "REMOVEFILTERS(DimDate)" in measure(name), name
        assert "[As Of Date]" in measure(name), name
    assert "REMOVEFILTERS()" in measure("As Of Date")
    amount = measure("Statement Amount")
    assert '= "BS", [Leaf Balance], [Leaf Activity]' in amount
    assert amount.endswith(") + 0")
    balance = measure("Leaf Balance")
    assert "VAR LastDate = MAX(DimDate[date])" in balance
    assert "FactGL[posting_date] <= LastDate" in balance
    limits = section(text("docs", "limits.md"), TITLE)
    assert "Expected from the DAX text, not checked on an engine:" in limits
    adr = text("docs", "adr", "0015-calculation-groups-as-checked-text.md")
    assert "Expected from the DAX text and not checked on an engine" in adr
    for page in (limits, adr):
        assert "likely return the current value" in page
        assert "`+ 0`" in page


def test_the_limits_section_names_its_tests() -> None:
    limits = section(text("docs", "limits.md"), TITLE)
    names = re.findall(r"`(test_[a-z0-9_]+)`", limits)
    assert len(names) == 5
    sources = text("tests", "test_calcview.py") + text("tests", "test_contract_calc.py")
    for name in names:
        assert f"def {name}(" in sources
