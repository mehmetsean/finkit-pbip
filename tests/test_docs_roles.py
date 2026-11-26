import ast
import re
from pathlib import Path

import pytest

from finkit.rolefilter import JOINERS, NO_ROWS
from finkit.roleview import FILTER, OPEN, RELATIONSHIP, reach
from finkit.tmdlread import read_model

ROOT = Path(__file__).resolve().parent.parent
MODEL = read_model(ROOT / "model" / "FinKit.SemanticModel" / "definition")
README = (ROOT / "README.md").read_text("utf-8")
MAPPING = (ROOT / "docs" / "mapping.md").read_text("utf-8")
LIMITS = (ROOT / "docs" / "limits.md").read_text("utf-8")
DESIGN = (ROOT / "docs" / "design.md").read_text("utf-8")
SPEC = (ROOT / "docs" / "spec.md").read_text("utf-8")
ADR = (ROOT / "docs" / "adr" / "0013-role-filters-as-checked-text.md").read_text(
    "utf-8"
)
NAMES = "Payables, Receivables and ProfitAndLoss"
WORDS = {3: "three"}


def table_after(text: str, header: str) -> list[list[str]]:
    lines = text.split(header + "\n", 1)[1].split("\n\n", 1)[0].splitlines()
    rows = []
    if not re.fullmatch(r"\|( --- \|)+", lines[0]):
        raise ValueError("bad table rule line")
    for line in lines[1:]:
        if not (line.startswith("| ") and line.endswith(" |")):
            raise ValueError(f"bad table row: {line}")
        rows.append(line[2:-2].split(" | "))
    width = len(header[2:-2].split(" | "))
    if any(len(row) != width for row in rows):
        raise ValueError("a table row has the wrong number of cells")
    return rows


def test_table_after_refuses_malformed_rows() -> None:
    good = "| A | B |\n| --- | --- |\n| 1 | 2 |\n\n"
    assert table_after(good, "| A | B |") == [["1", "2"]]
    with pytest.raises(
        ValueError, match="^" + re.escape("bad table row: | 1 | 2") + "$"
    ):
        table_after(good.replace("| 2 |", "| 2"), "| A | B |")
    with pytest.raises(ValueError, match="^" + re.escape("bad table rule line") + "$"):
        table_after(good.replace("| --- | --- |", "| 0 | 0 |"), "| A | B |")
    with pytest.raises(
        ValueError,
        match="^" + re.escape("a table row has the wrong number of cells") + "$",
    ):
        table_after(good.replace("| 1 | 2 |", "| 1 |"), "| A | B |")


def test_the_role_names_and_count_in_the_docs_are_the_model_ones() -> None:
    assert sorted(r.name for r in MODEL.roles) == sorted(
        NAMES.replace(" and ", ", ").split(", ")
    )
    word = WORDS[len(MODEL.roles)]
    assert f"{word.capitalize()} row level security roles" in README
    assert f"{word} row level security roles" in README.split("## What is built")[0]
    assert "Payables, Receivables and ProfitAndLoss, each with read" in README
    assert f"{word} row level security roles" in MAPPING
    assert f"{word} security roles ({NAMES})" in LIMITS
    assert f"{word.capitalize()} row level security roles, {NAMES}" in SPEC
    assert f"{word} security roles" in DESIGN.split("\n## ", 1)[0]
    assert f"the {word} role files" in ADR
    log = (ROOT / "CHANGELOG.md").read_text("utf-8")
    unreleased = log.split("## Unreleased", 1)[1].split("\n## ", 1)[0]
    assert (
        f"{word.capitalize()} row level security roles in the model ({NAMES})"
        in unreleased
    )


def test_the_filter_table_in_the_guide_is_the_model() -> None:
    rows = table_after(MAPPING, "| Role | Table | Filter |")
    found = [
        [role.name, p.table, f"`{p.filter}`"]
        for role in MODEL.roles
        for p in role.permissions
    ]
    assert rows == sorted(found)
    assert len(found) == 11


def test_the_reach_table_in_the_guide_is_the_model() -> None:
    rows = table_after(MAPPING, "| Role | Filtered | Through a relationship | Open |")
    assert [row[0] for row in rows] == [r.name for r in MODEL.roles]
    for name, *cells in rows:
        state = reach(MODEL, name)
        for cell, kind in zip(cells, (FILTER, RELATIONSHIP, OPEN), strict=True):
            expected = sorted(t for t, k in state.items() if k == kind)
            assert cell.split(", ") == expected, (name, kind)
            assert len(expected) > 0


def test_the_open_tables_named_in_the_docs_are_open_in_every_role() -> None:
    sentence = "DimDate, DimStatementLine, BridgeStatementLine and BridgeLeaf"
    assert sentence in MAPPING and sentence in LIMITS
    names = sentence.replace(" and ", ", ").split(", ")
    for role in MODEL.roles:
        state = reach(MODEL, role.name)
        always = [t for t in state if state[t] == OPEN]
        assert set(names) <= set(always)
    shared = set.intersection(
        *(
            {t for t, k in reach(MODEL, r.name).items() if k == OPEN}
            for r in MODEL.roles
        )
    )
    assert shared == set(names)


def test_the_grammar_words_in_the_docs_are_the_code_ones() -> None:
    assert NO_ROWS == "FALSE()" and JOINERS == ("&&", "||")
    line = (
        'is `FALSE()` (no rows), or one or more terms of the form `[column] = "text"`'
    )
    assert line in MAPPING
    for text in (MAPPING, ADR, README):
        assert "only by `&&` or only by `||`" in text


def test_the_docs_say_the_filters_were_not_run_on_an_engine() -> None:
    title = "Role filters were not run on an engine"
    assert f"\n## {title}\n" in LIMITS
    for text in (README, MAPPING, DESIGN, ADR):
        assert f'docs/limits.md, "{title}"' in text
    assert (
        "The DAX, the M queries and the role filters have not been run on an engine."
        in README
    )
    assert "they have not been run on an engine" in SPEC.split("\n", 3)[2]
    assert "not run on an engine" in DESIGN.split("\n## ", 1)[0]
    section = LIMITS.split(f"## {title}\n", 1)[1].split("\n## ", 1)[0]
    assert "printed `tmdl: PASS` with the three role files present" in section
    assert "printed the same result with the three role files present" in README


def test_the_grammar_module_imports_nothing_from_the_package() -> None:
    source = (ROOT / "src" / "finkit" / "rolefilter.py").read_text("utf-8")
    found: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found.update(a.name for a in node.names)
        if isinstance(node, ast.ImportFrom):
            assert node.level == 0
            found.add(node.module or "")
    assert found == {"re", "collections.abc", "dataclasses"}


def test_one_file_test_commands_in_the_docs_switch_the_coverage_gate_off() -> None:
    texts = [ROOT / "README.md", *ROOT.glob("docs/**/*.md")]
    commands: list[str] = []
    for path in texts:
        commands += re.findall(r"`(pytest [^`]*tests/[^`]*)`", path.read_text("utf-8"))
    assert len(commands) >= 5
    for command in commands:
        assert command.startswith("pytest --no-cov tests/"), command
        for name in command.split()[2:]:
            assert (ROOT / name).is_file(), name
