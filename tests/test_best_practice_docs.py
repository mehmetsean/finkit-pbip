import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CI = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")
CONTRACT_STEP = re.compile(
    r"^\s+- run: finkit check model/FinKit\.SemanticModel --contract contract\s*$",
    re.MULTILINE,
)
CLAIM = re.compile(
    r"(runs?|ran|running)[^.\n]{0,60}(analyzer|Best Practice Analyzer)", re.IGNORECASE
)


def test_ci_keeps_the_contract_step() -> None:
    assert len(CONTRACT_STEP.findall(CI)) == 1


def test_contract_step_regex_rejects_a_missing_step() -> None:
    assert CONTRACT_STEP.search(CI.replace("--contract contract", "")) is None


def test_ci_has_no_analyzer_step() -> None:
    lowered = CI.lower()
    assert "best practice" not in lowered
    assert "tabular" not in lowered


def test_readme_does_not_claim_analyzer_in_ci() -> None:
    assert "docs/best-practice-rules.md" in README
    for line in README.splitlines():
        if CLAIM.search(line):
            assert "not" in line.lower() or "no " in line.lower()


def test_claim_pattern_catches_a_claim() -> None:
    assert CLAIM.search("CI runs the analyzer rules on every push.")


def test_rules_guide_lists_the_model_folder() -> None:
    guide = (ROOT / "docs" / "best-practice-rules.md").read_text(encoding="utf-8")
    assert "model/FinKit.SemanticModel" in guide
    assert (ROOT / "model" / "FinKit.SemanticModel").is_dir()
