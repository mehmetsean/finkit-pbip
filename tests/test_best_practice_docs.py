import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CI = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")
DOCS = [
    ROOT / "README.md",
    *sorted(ROOT.glob("docs/*.md")),
    *sorted(ROOT.glob("docs/adr/*.md")),
]
CONTRACT = "run: finkit check model/FinKit.SemanticModel --contract contract"
TOOL = r"(analyzer|best practice)"
CLAIM = re.compile(
    rf"\b(runs?|ran|running|is run|are run|checks?|checked)\b[^.\n]{{0,60}}{TOOL}"
    rf"|{TOOL}[^.\n]{{0,60}}\b(runs?|ran|is run|are run)\b",
    re.IGNORECASE,
)
NEGATION = re.compile(r"\b(not|no)\b", re.IGNORECASE)
NEGATED_README = re.compile(
    r"\bno model hygiene analyzer is run in CI\b|\bnot run in CI\b"
)


def job_block(name: str) -> str:
    match = re.search(
        rf"^  {name}:\n(.*?)(?=^  \w[\w-]*:\n|\Z)", CI, re.MULTILINE | re.DOTALL
    )
    assert match is not None
    return match.group(1)


def claims_without_negation(text: str) -> list[str]:
    lines = text.splitlines()
    return [x for x in lines if CLAIM.search(x) and not NEGATION.search(x)]


def test_test_job_has_the_contract_step() -> None:
    assert CONTRACT in job_block("test")
    assert CI.count(CONTRACT) == 1


def test_contract_step_check_fails_without_the_step() -> None:
    broken = CI.replace("--contract contract", "")
    assert CONTRACT not in broken


def test_tmdl_job_is_skipped_for_a_private_repo() -> None:
    assert "!github.event.repository.private" in job_block("tmdl")


def test_job_block_finds_the_ci_job() -> None:
    assert "needs: [test, tmdl]" in job_block("ci")


def test_ci_has_no_analyzer_step() -> None:
    lowered = CI.lower()
    assert "best practice" not in lowered
    assert "tabular" not in lowered


def test_no_doc_claims_an_analyzer_run() -> None:
    assert len(DOCS) > 8
    for path in DOCS:
        if path.name == "best-practice-rules.md":
            continue
        found = claims_without_negation(path.read_text(encoding="utf-8"))
        assert found == [], path.name


def test_readme_says_no_analyzer_runs_in_ci() -> None:
    assert NEGATED_README.search(README) is not None
    assert "docs/best-practice-rules.md" in README


def test_claim_pattern_catches_several_phrasings() -> None:
    phrasings = [
        "CI runs the analyzer on every push.",
        "The analyzer ran in CI.",
        "CI is running the Best Practice Analyzer.",
        "The workflow checks the model with the analyzer.",
        "The Best Practice Analyzer is run in CI.",
    ]
    for text in phrasings:
        assert claims_without_negation(text) == [text]
    assert claims_without_negation("No model hygiene analyzer is run in CI.") == []


def test_model_folder_has_the_definition_files() -> None:
    folder = ROOT / "model" / "FinKit.SemanticModel"
    assert (folder / "definition" / "model.tmdl").is_file()
    assert "model/FinKit.SemanticModel" in (
        ROOT / "docs" / "best-practice-rules.md"
    ).read_text(encoding="utf-8")
