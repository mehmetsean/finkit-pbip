import re
from pathlib import Path

from finkit.mquery import FUNCTIONS
from finkit.tmdlread import read_model

ROOT = Path(__file__).resolve().parent.parent
MODEL = read_model(ROOT / "model" / "FinKit.SemanticModel" / "definition")
TITLE = "M queries were not run on an engine"


def text(*parts: str) -> str:
    return (ROOT.joinpath(*parts)).read_text(encoding="utf-8")


def test_the_mapping_table_lists_the_queries_of_the_model_in_order() -> None:
    mapping = text("docs", "mapping.md")
    section = mapping.split("\n## Power Query queries\n", 1)[1].split("\n## ", 1)[0]
    rows = re.findall(r"^\| (\w+) \| (function|query) \|", section, re.MULTILINE)
    assert rows == [
        (q.name, "function" if q.text.startswith("(") else "query")
        for q in MODEL.queries
    ]
    assert len(rows) > 0


def test_the_docs_point_to_the_limits_section_and_the_adr() -> None:
    limits = text("docs", "limits.md")
    assert f"\n## {TITLE}\n" in limits
    for name in ("README.md",):
        assert f'docs/limits.md, "{TITLE}"' in text(name)
    for parts in (("docs", "mapping.md"), ("docs", "design.md")):
        assert f'docs/limits.md, "{TITLE}"' in text(*parts)
    adr = text("docs", "adr", "0014-m-queries-as-checked-text.md")
    assert f'docs/limits.md, "{TITLE}"' in adr
    assert "No M engine ran" in adr
    assert "docs/adr/0014-m-queries-as-checked-text.md" in text("README.md")
    assert "docs/adr/0014-m-queries-as-checked-text.md" in text("docs", "spec.md")


def test_the_readme_says_that_no_m_engine_ran() -> None:
    readme = text("README.md")
    assert "No M engine ran any of it" in readme
    assert "The DAX, the M queries and the role filters have not been run" in readme
    assert "run on a real engine, and that includes the shared M queries" in readme


def test_every_function_used_in_the_model_is_in_the_checker_list() -> None:
    found: set[str] = set()
    texts = [q.text for q in MODEL.queries]
    texts += [p.source for t in MODEL.tables for p in t.partitions]
    for source in texts:
        found.update(re.findall(r"\b[A-Z][A-Za-z0-9]*\.[A-Z][A-Za-z0-9.]*", source))
    assert len(found) > 15
    assert sorted(found - FUNCTIONS) == []
    assert sorted(FUNCTIONS - found) == []
