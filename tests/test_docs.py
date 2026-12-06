import json
import re
import shutil
import subprocess
from datetime import date
from importlib.metadata import metadata, version
from pathlib import Path

import pytest

from finkit import __version__
from finkit.benchtext import defect_words, headline, load
from finkit.build import EXTRA_FILE_NAMES, FILE_NAMES
from finkit.colmap import parse_column_map
from finkit.daxspec import QUERIES
from finkit.files import MAX_BYTES
from finkit.layout import Layout
from finkit.model import Inputs, MapRow
from finkit.notice import DISCLAIMER
from finkit.reference import reference
from finkit.refout import REFERENCE_FILES, reference_tables
from finkit.sitedata import SEEDS
from finkit.sitelocal import PYODIDE_VERSION
from finkit.tables import BRIDGE_SPEC, LAYOUT_SPEC, MAP_SPEC, TABLES
from finkit.tmdlread import is_field, read_model
from helpers import LAYOUT_EDGES, LAYOUT_LINES

Small = tuple[Inputs, tuple[MapRow, ...], Layout]
ROOT = Path(__file__).resolve().parent.parent
MAPPING = (ROOT / "docs" / "mapping.md").read_text(encoding="utf-8")
WILL = re.compile(r"\bwill\b", re.IGNORECASE)
DASHES = re.compile("[" + chr(0x2013) + chr(0x2014) + "]")
LIST_LINE = re.compile(r"^- `([a-z_]+)`: ([a-z_, ]+)$", re.MULTILINE)


def test_mapping_guide_lists_every_table_and_column() -> None:
    found = {name: cols.split(", ") for name, cols in LIST_LINE.findall(MAPPING)}
    expected = {name: [c for c, _ in spec] for name, spec in TABLES.items()}
    assert found == expected
    assert len(found) > 0


def test_mapping_guide_column_map_example_is_valid() -> None:
    blocks = re.findall(r"```json\n(.*?)```", MAPPING, re.DOTALL)
    assert len(blocks) == 1
    parsed = parse_column_map(blocks[0], "example")
    assert parsed["journal_lines"]["debit_cents"] == "Debit"
    assert json.loads(blocks[0]) == parsed


def test_mapping_guide_statement_map_example_matches_columns() -> None:
    blocks = re.findall(r"```csv\n(.*?)```", MAPPING, re.DOTALL)
    assert len(blocks) == 1
    header = blocks[0].splitlines()[0].split(",")
    assert header == [c for c, _ in MAP_SPEC]


def test_no_dash_characters_in_docs_or_code() -> None:
    paths = [ROOT / "README.md", *ROOT.glob("docs/**/*.md"), *ROOT.glob("src/**/*.py")]
    paths += [ROOT / "CHANGELOG.md", ROOT / "THIRD_PARTY_NOTICES.md", ROOT / "DATA.md"]
    paths += [*ROOT.glob("scripts/*.py"), *ROOT.glob("benchmarks/*.py")]
    paths += list(ROOT.glob("tests/*.py")) + list(ROOT.glob("mapping/*.csv"))
    bad = [p.name for p in paths if DASHES.search(p.read_text("utf-8"))]
    assert bad == []
    assert len(paths) > 10


def test_layout_and_bridge_columns_are_listed() -> None:
    layout = ", ".join(c for c, _ in LAYOUT_SPEC)
    bridge = ", ".join(c for c, _ in BRIDGE_SPEC)
    assert f"Columns of layout.csv: {layout}." in MAPPING
    assert f"Columns of bridge.csv: {bridge}." in MAPPING


def test_every_output_file_is_listed_with_its_columns() -> None:
    ref = reference(Inputs(), (), (), (), date(2025, 1, 31))
    tables = reference_tables(ref)
    assert len(REFERENCE_FILES) == 7
    assert set(tables) == set(REFERENCE_FILES)
    for name in REFERENCE_FILES:
        if name.startswith("aging"):
            continue
        header = ", ".join(tables[name][0])
        assert f"- `{name}`: {header}" in MAPPING
    ar = ", ".join(tables["aging_ar.csv"][0])
    assert f"- `aging_ar.csv` and `aging_ap.csv`: {ar}." in MAPPING
    assert tables["aging_ar.csv"][0] == tables["aging_ap.csv"][0]


def test_every_identity_is_described_in_the_guide(small: Small) -> None:
    inputs, rows, _ = small
    ref = reference(inputs, rows, LAYOUT_LINES, LAYOUT_EDGES)
    assert len(ref.identities) == 8
    for result in ref.identities:
        assert f"- {result.name}: " in MAPPING


def test_no_will_in_public_text() -> None:
    paths = [ROOT / "README.md", ROOT / "THIRD_PARTY_NOTICES.md", ROOT / "CHANGELOG.md"]
    paths += [ROOT / "DATA.md", *ROOT.glob("docs/**/*.md")]
    bad = [p.name for p in paths if WILL.search(p.read_text("utf-8"))]
    assert bad == []
    assert len(paths) > 8


def test_every_skip_reason_is_in_the_guide() -> None:
    ref = reference(Inputs(), (), (), (), date(2025, 1, 31))
    assert len(ref.identities) == 8
    for result in ref.identities:
        assert result.status == "SKIP"
        assert result.detail in MAPPING


PATH_RE = re.compile(
    r"\b((?:tests|scripts|src/finkit|docs|mapping|queries|contract)/[A-Za-z0-9_./-]+\.[a-z]+)"
)


def test_every_file_named_in_the_docs_exists() -> None:
    texts = [ROOT / "README.md", ROOT / "DATA.md", *ROOT.glob("docs/**/*.md")]
    texts = [x for x in texts if x.name != "spec.md"]
    names = set()
    for path in texts:
        names.update(PATH_RE.findall(path.read_text("utf-8")))
    assert len(names) > 10
    missing = sorted(n for n in names if not (ROOT / n).exists())
    assert missing == []


def test_counts_in_the_docs_match_the_model() -> None:
    model = read_model(ROOT / "model" / "FinKit.SemanticModel" / "definition")
    measures = [m for t in model.tables for m in t.measures]
    public = [m for m in measures if not m.hidden]
    data_tables = [t for t in model.tables if t.group is None and not is_field(t)]
    assert (len(measures), len(public), len(QUERIES), len(data_tables)) == (
        24,
        20,
        20,
        11,
    )
    assert [t.name for t in model.tables if t.group is not None] == ["TimeCalc"]
    assert [t.name for t in model.tables if is_field(t)] == ["MetricSelector"]
    readme = (ROOT / "README.md").read_text("utf-8")
    assert "24 DAX measures (20 public, 4 hidden helpers)" in readme
    assert "24 measures: 20 public and 4 hidden helpers" in MAPPING
    assert "eleven tables" in readme and "24 measures" in readme
    assert (
        "eleven data tables, the calculation group table TimeCalc and the field "
        "parameter table MetricSelector (both described below). The data tables "
        "are FactGL," in readme
    )
    queries = sorted(p.name for p in (ROOT / "queries").glob("*.dax"))
    assert len(queries) == len(public)
    assert "20 query files" in readme
    log = (ROOT / "CHANGELOG.md").read_text("utf-8")
    assert "eleven tables, 24 DAX measures, 20 query files" in log


def test_the_changelog_count_check_would_catch_a_wrong_count() -> None:
    right = "eleven tables, 24 DAX measures, 20 query files"
    log = (ROOT / "CHANGELOG.md").read_text("utf-8")
    assert right in log
    assert right not in log.replace("24 DAX", "25 DAX")


LIMITS = (ROOT / "docs" / "limits.md").read_text("utf-8")
README = (ROOT / "README.md").read_text("utf-8")
TEST_NAME = re.compile(r"`(test_[a-z0-9_]+)`")
NUMBER = re.compile(r"(?<![\w./-])\d[\d.,]*\d|\b\d\b")


def test_every_test_named_in_the_limits_page_exists() -> None:
    names = TEST_NAME.findall(LIMITS)
    assert len(names) >= 3
    source = "\n".join(p.read_text("utf-8") for p in ROOT.glob("tests/test_*.py"))
    for name in names:
        assert f"def {name}(" in source


def test_every_limit_has_a_check_line() -> None:
    sections = LIMITS.split("\n## ")[1:]
    assert len(sections) >= 8
    for section in sections:
        assert "Check:" in section or "Checks:" in section, section.splitlines()[0]


def test_limits_page_has_the_disclaimer_and_no_will() -> None:
    assert DISCLAIMER in LIMITS
    assert not WILL.search(LIMITS)
    assert not DASHES.search(LIMITS)


def prose_numbers(text: str) -> set[str]:
    text = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    lines = [x for x in text.splitlines() if not x.startswith("    ")]
    text = re.sub(r"`[^`]*`", "", "\n".join(lines))
    return set(NUMBER.findall(text))


def test_every_number_in_the_readme_prose_has_a_source() -> None:
    mutations = json.loads(
        (ROOT / "benchmarks" / "results" / "mutations.json").read_text("utf-8")
    )
    model = read_model(ROOT / "model" / "FinKit.SemanticModel" / "definition")
    measures = [m for t in model.tables for m in t.measures]
    hidden = [m for m in measures if m.hidden]
    golden = json.loads((ROOT / "tests" / "golden" / "seed-42.json").read_text("utf-8"))
    ref = reference(Inputs(), (), (), (), date(2025, 1, 31))
    known = {
        str(len(measures)),
        str(len(measures) - len(hidden)),
        str(len(hidden)),
        str(mutations["mutants"]),
        str(mutations["baseline"]),
        str(len(mutations["classes"])),
        *(str(c["total"]) for c in mutations["classes"].values()),
        version("synthbiz"),
        __version__,
        PYODIDE_VERSION,
        str(golden["months"]),
        str(len(ref.identities)),
        str(MAX_BYTES // 1_000_000),
        *(str(s) for s in SEEDS),
    }
    int_re = (ROOT / "src" / "finkit" / "io.py").read_text("utf-8")
    digits = re.search(r"INT_RE = re\.compile\(.*\{1,(\d+)\}", int_re)
    assert digits is not None
    port = re.search(r"http\.server (\d+)", README)
    assert port is not None
    notices = (ROOT / "THIRD_PARTY_NOTICES.md").read_text("utf-8")
    image = re.search(r"dotnet/sdk:(\d+\.\d+)", notices)
    assert image is not None
    plain = {digits.group(1), port.group(1), image.group(1)}
    assert "8.0" in README and "18 digits" in README and "localhost:8000" in README
    found = prose_numbers(README)
    assert len(found) > 10
    assert sorted(found - known - plain) == []
    assert known <= found


def test_the_readme_numbers_check_would_catch_an_unknown_number() -> None:
    assert "777" in prose_numbers("The tool is 777 times faster.")
    assert "777" not in prose_numbers("Run `777` here.\n\n    777\n")


def test_the_shell_facts_in_the_limits_page_hold() -> None:
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text("utf-8")
    assert "dax" not in ci.lower()
    if not (ROOT / ".git").exists() or shutil.which("git") is None:
        pytest.skip("not a git checkout")
    out = subprocess.run(
        ["git", "ls-files"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    ).stdout.splitlines()
    assert not [x for x in out if "dax-results" in x.lower()]
    assert sorted(x for x in out if x.endswith(".csv")) == [
        "mapping/bridge.csv",
        "mapping/layout.csv",
        "mapping/statement_map.csv",
    ]


CI_NAMES = {
    "ruff check .": "ruff",
    "ruff format --check .": "ruff format",
    "mypy --strict src": "mypy --strict",
    "pytest": "pytest",
    'finkit site --out "$RUNNER_TEMP/site"': "`finkit site`",
    "finkit check model/FinKit.SemanticModel --contract contract": (
        "`finkit check` with the contract"
    ),
}
CI_TOOLS = re.compile(
    r"The test job in \.github/workflows/ci\.yml runs (.+?) and (.+?)\. "
)
NOT_IN_CI = (
    "`scripts/reproduce_readme.py --check` and the Docker TMDL round trip "
    "are not in CI."
)


def ci_text_problems(readme: str, ci: str) -> list[str]:
    section = readme.split("## Checks run locally", 1)[1].split("## Limits", 1)[0]
    job = ci.split("\n  test:\n", 1)[1].split("\n  tmdl:\n", 1)[0]
    runs = re.findall(r"^      - run: (.+)$", job, re.MULTILINE)
    checks = runs[runs.index('uv pip install -e ".[dev]"') + 1 :]
    found = CI_TOOLS.search(section)
    if found is None:
        return ["the README has no sentence that lists the test job"]
    named = [*found.group(1).split(", "), found.group(2)]
    problems = []
    if [CI_NAMES.get(c, c) for c in checks] != named:
        problems.append("the README list is not the run lines of the test job")
    if NOT_IN_CI not in section:
        problems.append("the README does not say what is not in CI")
    if "reproduce_readme" in job or "tmdl_check" in job:
        problems.append("the test job runs a check the README calls not in CI")
    return problems


def test_ci_text_matches_the_workflow() -> None:
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text("utf-8")
    section = README.split("## Checks run locally", 1)[1].split("## Limits", 1)[0]
    assert ci_text_problems(README, ci) == []
    assert len(CI_NAMES) == 6
    assert "tmdl job" in section
    assert "private" not in section
    assert "if: ${{ !github.event.repository.private }}" in ci.split("  tmdl:")[1]


CI_MUTANTS = (
    ("ci", "      - run: mypy --strict src\n", ""),
    ("ci", "      - run: ruff format --check .\n", ""),
    ("ci", "      - run: ruff check .\n", ""),
    ("ci", "      - run: pytest\n", ""),
    ("ci", '      - run: finkit site --out "$RUNNER_TEMP/site"\n', ""),
    (
        "ci",
        "      - run: finkit check model/FinKit.SemanticModel --contract contract\n",
        "",
    ),
    ("ci", "      - run: pytest\n", "      - run: pytest\n      - run: pyright\n"),
    (
        "ci",
        "      - run: pytest\n",
        "      - run: pytest\n      - run: bash scripts/tmdl_check.sh\n",
    ),
    ("readme", "mypy --strict, pytest,", "mypy --strict, pytest, semgrep,"),
    ("readme", "runs ruff, ruff format, mypy", "runs ruff, mypy"),
    ("readme", "are not in CI.", "also runs in CI."),
)


@pytest.mark.parametrize(("where", "old", "new"), CI_MUTANTS)
def test_the_ci_text_check_fails_on_a_changed_line(
    where: str, old: str, new: str
) -> None:
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text("utf-8")
    job = ci.split("\n  tmdl:\n", 1)[0]
    rest = ci[len(job) :]
    section = README.split("## Checks run locally", 1)[1].split("## Limits", 1)[0]
    if where == "ci":
        assert job.count(old) == 1
        assert ci_text_problems(README, job.replace(old, new) + rest) != []
    else:
        assert section.count(old) == 1
        assert ci_text_problems(README.replace(old, new), ci) != []


def test_the_data_page_names_the_pinned_synthbiz_commit() -> None:
    data = (ROOT / "DATA.md").read_text("utf-8")
    project = (ROOT / "pyproject.toml").read_text("utf-8")
    pin = re.search(r"mehmetsean/synthbiz@([0-9a-f]{40})\"", project)
    assert pin is not None
    assert f"commit {pin.group(1)} (version {version('synthbiz')})" in data
    assert f"commit {pin.group(1)}." in (ROOT / "THIRD_PARTY_NOTICES.md").read_text(
        "utf-8"
    )
    stated = metadata("synthbiz")["License-Expression"]
    assert f"gives the license as {stated}," in data
    assert f"prints `{version('synthbiz')} {stated}`" in data
    for seed in SEEDS:
        assert f"seed-{seed}.json" in data
    assert "Synthetic data only. No real company data is in this repo." in data
    license_line = README.split("## License\n\n", 1)[1].split("\n", 1)[0]
    assert license_line.startswith("All rights reserved. You may view the code")
    assert license_line in data
    assert "Where the data comes from: DATA.md." in README


def test_adr_map_in_the_spec_matches_the_files() -> None:
    spec = (ROOT / "docs" / "spec.md").read_text("utf-8")
    section = spec.split("## Decision numbers and ADR files", 1)[1].split("\n## ", 1)[0]
    named = re.findall(r"docs/adr/(\d{4}-[a-z0-9-]+\.md)", section)
    files = sorted(p.name for p in (ROOT / "docs" / "adr").glob("*.md"))
    assert len(named) == len(set(named)) > 0
    assert sorted(named) == files
    mapped = dict(re.findall(r"- Spec (\d) is docs/adr/(\S+)\.", section))
    assert sorted(mapped) == ["1", "2", "3", "4", "5", "8", "9"]
    for number, name in mapped.items():
        assert (ROOT / "docs" / "adr" / name).exists(), number
    for number in ("6", "7"):
        assert f"- Spec {number} has no ADR file (planned)." in section
    assert not any(n.startswith(("0007", "0008")) for n in files)


def test_changelog_lists_what_is_not_built() -> None:
    log = (ROOT / "CHANGELOG.md").read_text("utf-8")
    section = log.split("## Not built in v0.1", 1)[1]
    words = (
        "`finkit mutate`",
        "retained earnings",
        "workflow linter",
        "optional engine check",
        "ecision records for spec decisions 6 and 7",
    )
    for word in words:
        assert word in section
    spec = (ROOT / "docs" / "spec.md").read_text("utf-8")
    status = spec.split("\n", 3)[2]
    assert "Planned and not built:" in status
    design = (ROOT / "docs" / "design.md").read_text("utf-8").split("\n", 3)[2]
    assert "Not built:" in design
    for word in words:
        assert word in status
        assert word in design


def _readme_bullet(start: str) -> str:
    readme = (ROOT / "README.md").read_text("utf-8")
    found = [x for x in readme.splitlines() if x.startswith(start)]
    assert len(found) == 1, start
    return found[0]


def test_readme_lists_the_real_reference_files() -> None:
    bullet = _readme_bullet("- `finkit reference SOURCE")
    written = bullet.split(" It writes ", 1)[1].split(", prints", 1)[0]
    assert re.findall(r"[a-z_]+\.csv", written) == list(REFERENCE_FILES)
    assert len(REFERENCE_FILES) == 7
    assert "NOTICE.txt" in bullet


def test_readme_lists_the_real_build_data_files() -> None:
    bullet = _readme_bullet("- `finkit build-data SOURCE")
    first, second = bullet.split("With `--layout", 1)
    assert re.findall(r"[A-Za-z]+\.csv", first.split("writes ", 1)[1]) == list(
        FILE_NAMES
    )
    extra = second.split("it also writes ", 1)[1].split(", the eleven", 1)[0]
    assert re.findall(r"[A-Za-z]+\.csv", extra) == list(EXTRA_FILE_NAMES)
    assert len(FILE_NAMES) + len(EXTRA_FILE_NAMES) == 11
    assert "NOTICE.txt" in bullet


def test_readme_opens_with_problem_measured_and_result() -> None:
    readme = (ROOT / "README.md").read_text("utf-8")
    first = readme.split("\n## ", 1)[0].split("\n\n")[1:4]
    heads = ["**Problem.**", "**What was measured.**", "**Result.**"]
    assert all(x.startswith(h) for x, h in zip(first, heads, strict=True))
    assert all(len(x.split()) <= 65 for x in first)
    mutations = load(ROOT / "benchmarks" / "results" / "mutations.json")
    golden = json.loads((ROOT / "tests" / "golden" / "seed-42.json").read_text("utf-8"))
    assert headline(mutations) in first[2]
    assert "python scripts/reproduce_readme.py out --check" in first[2]
    assert defect_words(mutations) in first[1]
    assert f"synthetic data (synthbiz seed 42, {golden['months']} months)" in first[1]
