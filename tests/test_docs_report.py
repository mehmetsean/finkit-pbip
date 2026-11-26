import json
import re
import unicodedata
from pathlib import Path

from finkit import pbirread
from finkit.contract import MAX_SHOWN
from finkit.pbirread import read_report
from finkit.tmdlread import read_model

ROOT = Path(__file__).resolve().parent.parent
REPORT = read_report(ROOT / "model" / "FinKit.Report")
TITLE = "The report was not opened in Power BI"
ADR = "docs/adr/0017-report-pages-as-checked-text.md"


def text(name: str) -> str:
    return (ROOT / name).read_text("utf-8")


def section(page: str, title: str) -> str:
    return page.split(f"\n## {title}\n", 1)[1].split("\n## ", 1)[0]


def test_the_visual_table_in_the_guide_is_the_report() -> None:
    page = section(text("docs/mapping.md"), "Report")
    rows = [
        [c.strip() for c in line.strip("|").split("|")]
        for line in page.splitlines()
        if line.startswith("| ")
    ][2:]
    assert rows == [
        [
            p.name,
            v.name,
            v.kind,
            ", ".join(f"{f.table}[{f.name}]" for _, items in v.roles for f in items),
        ]
        for p in REPORT.pages
        for v in p.visuals
    ]
    assert len(rows) == 7


def test_the_limits_in_the_guide_are_the_code_ones() -> None:
    page = section(text("docs/mapping.md"), "Report")
    for phrase in (
        f"a file over {pbirread.MAX_BYTES} bytes",
        f"more than {pbirread.MAX_TOTAL} bytes in total",
        f"more than {pbirread.MAX_PAGES} pages",
        f"more than {pbirread.MAX_VISUALS} visuals on a page",
        f"a title over {pbirread.MAX_TITLE} characters or alt text over "
        f"{pbirread.MAX_ALT},",
        f"more than {pbirread.ROLES['tableEx'][0][2]} fields",
        f"more than {pbirread.ROLES['clusteredColumnChart'][1][2]} measures",
    ):
        assert phrase in page, phrase
    design = section(text("docs/design.md"), "Report pages")
    assert f"(at most {pbirread.MAX_TOTAL})" in design
    assert f"v at most {pbirread.MAX_VISUALS}." in design


def test_the_record_names_the_schema_versions_the_reader_pins() -> None:
    record = text(ADR)
    addresses = [
        value for name, value in vars(pbirread).items() if name.endswith("_SCHEMA")
    ]
    assert len(addresses) == 7
    for address in addresses:
        kind, version = address.split("/")[-3:-1]
        assert f"{kind} {version}" in record
    types = ", ".join(f"`{x}`" for x in list(pbirread.ROLES)[:-1])
    assert f"{types} and `{list(pbirread.ROLES)[-1]}`" in record


def test_every_page_says_the_report_was_not_opened() -> None:
    for name in ("README.md", "docs/limits.md", ADR, "docs/mapping.md"):
        assert "not opened in Power BI Desktop or the service" in text(name), name
    assert (
        pbirread.NOTE == "The report was not opened in Power BI Desktop or the service"
    )
    for name in ("README.md", "docs/mapping.md", ADR):
        assert f'docs/limits.md, "{TITLE}"' in text(name), name
    assert f"\n## {TITLE}\n" in text("docs/limits.md")
    for name in ("README.md", "docs/spec.md"):
        assert ADR in text(name)


def test_the_docs_describe_the_pbism_file_and_the_check_scope() -> None:
    assert (ROOT / "model" / "FinKit.SemanticModel" / "definition.pbism").exists()
    for name in ("README.md", "docs/limits.md", "docs/mapping.md", ADR):
        assert "definition.pbism" in text(name), name
        assert "no definition.pbism" not in text(name), name
    for name in ("README.md", "docs/mapping.md", "CHANGELOG.md"):
        assert "report: not checked" in text(name), name
    assert "python -m finkit.reportview tests/golden/seed-42.json" in text(
        "CHANGELOG.md"
    )


def test_the_docs_say_what_is_written_about_totals() -> None:
    limits = section(text("docs/limits.md"), TITLE)
    assert "blank unless every statement line in the filter" in limits
    budget = REPORT.pages[0].visuals[2]
    assert "a row that is blank in all four may not appear" in budget.alt
    assert "not checked on an engine" in budget.alt


def test_the_aging_alt_text_says_a_party_with_nothing_open_shows_zeros() -> None:
    model = read_model(ROOT / "model" / "FinKit.SemanticModel" / "definition")
    measures = {m.name: m for t in model.tables for m in t.measures}
    aging = next(p for p in REPORT.pages if p.name == "aging")
    for visual in aging.visuals:
        party = {"receivables": "customer", "payables": "vendor"}[visual.name]
        assert f"every {party} in cents" in visual.alt
        assert f"A {party} with nothing open is expected to show zeros" in visual.alt
        used = [f.name for _, items in visual.roles for f in items[1:]]
        assert len(used) == 5
        for name in used:
            assert measures[name].expression.rstrip().endswith(") + 0"), name


def test_the_ci_test_job_has_thirty_minutes() -> None:
    job = text(".github/workflows/ci.yml").split("  tmdl:")[0]
    assert "timeout-minutes: 30\n" in job


def test_no_hidden_character_is_written_literally_in_a_tracked_file() -> None:
    paths = [ROOT / "README.md", ROOT / "CHANGELOG.md", ROOT / "pyproject.toml"]
    for folder in ("src", "tests", "scripts", "benchmarks", "docs", "model"):
        paths += [
            p
            for p in (ROOT / folder).rglob("*")
            if p.suffix
            in (".py", ".md", ".json", ".tmdl", ".js", ".css", ".csv", ".dax", ".pbir")
        ]
    hidden = ("Cc", "Cf", "Cs", "Co", "Zl", "Zp")
    bad = [
        path.name
        for path in paths
        if any(
            unicodedata.category(c) in hidden and c not in "\n\t\r"
            for c in path.read_text("utf-8")
        )
    ]
    assert bad == []
    assert len(paths) > 100


def test_the_report_has_no_bookmark_and_no_field_parameter() -> None:
    files = list((ROOT / "model" / "FinKit.Report").rglob("*.json"))
    assert len(files) > 10
    for path in files:
        body = json.dumps(json.loads(path.read_text("utf-8")))
        assert not re.search("bookmark|MetricSelector|fieldParameters", body)


def test_the_shown_line_cap_in_the_guide_is_the_code_one() -> None:
    guide = text("docs/mapping.md")
    assert f"After {MAX_SHOWN} difference lines" in guide
    assert f"at most {MAX_SHOWN} and then the number of the rest" in guide
    assert f"At most {MAX_SHOWN} difference lines are printed" in guide
    assert f"at most {MAX_SHOWN} problem or difference lines" in text("CHANGELOG.md")
