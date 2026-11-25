import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CI = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")
DECISION_FILES = {"best-practice-rules.md", "0010-best-practice-rules-manual.md"}
DOCS = [
    ROOT / "README.md",
    *sorted(ROOT.glob("docs/*.md")),
    *sorted(ROOT.glob("docs/adr/*.md")),
]
TOPIC = re.compile(r"analyzer|best practice", re.IGNORECASE)
ALLOWED = ("No model hygiene analyzer is run in CI", "not run in CI")
README_SENTENCE = "- No model hygiene analyzer is run in CI."
CONTRACT_LINE = re.compile(
    r"^\s+- run: finkit check model/FinKit\.SemanticModel --contract contract\s*$",
    re.MULTILINE,
)
PRIVATE_RUNS_ON = (
    "runs-on: ${{ github.event.repository.private && "
    "fromJSON('[\"self-hosted\",\"tuzunko-local\"]') || 'ubuntu-latest' }}"
)
BANNED_WORDS = ("bp" + "a", "best", "analyzer", "tabular")


def job_block(ci: str, name: str) -> str:
    pattern = rf"^  {name}:\n(.*?)(?=^  \w[\w-]*:\n|\Z)"
    match = re.search(pattern, ci, re.MULTILINE | re.DOTALL)
    assert match is not None
    return match.group(1)


def job_names(ci: str) -> list[str]:
    jobs = ci.split("\njobs:\n", 1)[1]
    return re.findall(r"^  ([\w-]+):\n", jobs, re.MULTILINE)


def contract_step_ok(ci: str) -> bool:
    block = job_block(ci, "test")
    ok = len(CONTRACT_LINE.findall(block)) == 1
    return ok and "|| true" not in block and "      - run: pytest\n" in block


def ci_job_ok(ci: str) -> bool:
    block = job_block(ci, "ci")
    needed = [
        'test "$TEST_RESULT" = "success"',
        'case "$TMDL_RESULT" in success|skipped) ;; *) exit 1 ;; esac',
    ]
    return all(x in block for x in needed) and "exit 0" not in block


def runs_on_ok(ci: str) -> bool:
    return PRIVATE_RUNS_ON in job_block(ci, "test") and PRIVATE_RUNS_ON in job_block(
        ci, "ci"
    )


def tool_free(ci: str) -> bool:
    lowered = ci.lower()
    return not any(word in lowered for word in BANNED_WORDS)


def unallowed_lines(text: str) -> list[str]:
    lines = [x for x in text.splitlines() if TOPIC.search(x)]
    return [x for x in lines if not any(phrase in x for phrase in ALLOWED)]


def test_contract_step_in_the_test_job() -> None:
    assert contract_step_ok(CI)


def test_ci_job_checks_both_results() -> None:
    assert ci_job_ok(CI)


def test_private_runs_on_in_test_and_ci_jobs() -> None:
    assert runs_on_ok(CI)


def test_tmdl_job_is_skipped_for_a_private_repo() -> None:
    assert "if: ${{ !github.event.repository.private }}" in job_block(CI, "tmdl")


def test_job_names_and_no_analyzer_words() -> None:
    assert job_names(CI) == ["test", "tmdl", "ci"]
    assert tool_free(CI)


def test_ci_mutations_are_caught() -> None:
    assert not contract_step_ok(CI.replace("--contract contract", ""))
    assert not contract_step_ok(
        CI.replace("contract\n\n  tmdl", "contract || true\n\n  tmdl")
    )
    assert not contract_step_ok(CI.replace("- run: pytest\n", "- run: pytest -x\n"))
    assert not contract_step_ok(
        CI.replace("--contract contract", "--contract contract2")
    )
    assert not ci_job_ok(CI.replace('test "$TEST_RESULT" = "success"', "exit 0"))
    assert not ci_job_ok(CI.replace("*) exit 1 ;;", "*) exit 0 ;;"))
    assert not ci_job_ok(CI.replace("success|skipped", "success|skipped|failure"))
    assert not runs_on_ok(CI.replace("self-hosted", "ubuntu-latest", 1))
    assert not runs_on_ok(
        CI.replace(
            "tuzunko-local\"]') || 'ubuntu-latest' }}\n    steps", "x\n    steps"
        )
    )
    assert not tool_free(CI + "      - run: echo Best Practice\n")
    assert not tool_free(CI + "      - run: echo Tabular\n")
    assert not tool_free(CI + "      - run: echo " + "bp" + "a\n")
    assert job_names(CI + "\n  extra:\n    steps: []\n") != ["test", "tmdl", "ci"]


def test_no_doc_mentions_the_analyzer_without_an_allowed_phrase() -> None:
    assert len(DOCS) > 8
    for path in DOCS:
        if path.name in DECISION_FILES:
            continue
        assert unallowed_lines(path.read_text(encoding="utf-8")) == [], path.name


def test_readme_has_the_exact_sentence_and_the_guide_link() -> None:
    assert [x for x in README.splitlines() if x.startswith(README_SENTENCE)] != []
    assert len([x for x in README.splitlines() if TOPIC.search(x)]) == 1
    assert "docs/best-practice-rules.md" in README


def test_claim_lines_are_caught() -> None:
    claims = [
        "CI runs the analyzer on every push.",
        "The workflow executes the Best Practice Analyzer.",
        "The build includes the analyzer.",
        "No result from one is claimed, and the analyzer is run in CI.",
        "No setup needed, the analyzer runs in CI.",
        "The analyzer passes before merge.",
    ]
    for claim in claims:
        assert unallowed_lines(claim) == [claim]
    assert unallowed_lines("- No model hygiene analyzer is run in CI.") == []
    assert unallowed_lines("The analyzer is not run in CI.") == []
    assert unallowed_lines("A line about something else.") == []
