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
ACRONYM = "bp" + "a"
TOPIC = re.compile(
    rf"analyzer|best practice|tabular editor|\b{ACRONYM}\b", re.IGNORECASE
)
ALLOWED = (
    "No model hygiene analyzer is run in CI",
    "analyzer is not run in CI",
)
LINK_FILE = "performance.md"
LINK = (
    "[Performance Analyzer](https://learn.microsoft.com/en-us/power-bi/"
    "create-reports/performance-analyzer)"
)
README_SENTENCE = "- No model hygiene analyzer is run in CI."
CONTRACT_LINE = re.compile(
    r"^\s+- run: finkit check model/FinKit\.SemanticModel --contract contract\s*$",
    re.MULTILINE,
)
PRIVATE_RUNS_ON = (
    "runs-on: ${{ github.event.repository.private && "
    "fromJSON('[\"self-hosted\",\"tuzunko-local\"]') || 'ubuntu-latest' }}"
)
BANNED_WORDS = (ACRONYM, "best", "analyzer", "tabular")
REQUIRED_RUNS = [
    "ruff check .",
    "ruff format --check .",
    "mypy --strict src",
    "pytest",
    "finkit check model/FinKit.SemanticModel --contract contract",
]
TRIGGERS = "\non:\n  push:\n    branches: [main]\n  pull_request:\n"
CI_JOB_LINES = [
    "    needs: [test, tmdl]\n",
    "    if: always()\n",
    "      TEST_RESULT: ${{ needs.test.result }}\n",
    "      TMDL_RESULT: ${{ needs.tmdl.result }}\n",
]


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
    ok = ok and "continue-on-error" not in ci
    return ok and "|| true" not in block and "      - run: pytest\n" in block


def run_steps_ok(ci: str) -> bool:
    block = job_block(ci, "test")
    lines = block.splitlines()
    return all(lines.count("      - run: " + x) == 1 for x in REQUIRED_RUNS)


def triggers_ok(ci: str) -> bool:
    return TRIGGERS in ci


def tmdl_job_ok(ci: str) -> bool:
    return "    runs-on: ubuntu-latest\n" in job_block(ci, "tmdl")


def ci_job_ok(ci: str) -> bool:
    block = job_block(ci, "ci")
    needed = [
        'test "$TEST_RESULT" = "success"',
        'case "$TMDL_RESULT" in success|skipped) ;; *) exit 1 ;; esac',
    ]
    ok = all(x in block for x in needed) and "exit 0" not in block
    return ok and all(x in block for x in CI_JOB_LINES)


def runs_on_ok(ci: str) -> bool:
    return PRIVATE_RUNS_ON in job_block(ci, "test") and PRIVATE_RUNS_ON in job_block(
        ci, "ci"
    )


def tool_free(ci: str) -> bool:
    lowered = ci.lower()
    return not any(word in lowered for word in BANNED_WORDS)


def leftover(line: str, name: str) -> str:
    if name == LINK_FILE:
        line = line.replace(LINK, "")
    for phrase in ALLOWED:
        line = line.replace(phrase, "")
    return line


def unallowed_lines(text: str, name: str = "") -> list[str]:
    lines = [x for x in text.splitlines() if TOPIC.search(x)]
    return [x for x in lines if TOPIC.search(leftover(x, name))]


def test_contract_step_in_the_test_job() -> None:
    assert contract_step_ok(CI)


def test_test_job_has_every_required_run_step() -> None:
    assert run_steps_ok(CI)


def test_triggers_are_push_to_main_and_pull_request() -> None:
    assert triggers_ok(CI)


def test_tmdl_job_runs_on_ubuntu() -> None:
    assert tmdl_job_ok(CI)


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


def test_new_ci_mutations_are_caught() -> None:
    step = "      - run: pytest\n"
    assert not contract_step_ok(
        CI.replace(step, step + "        continue-on-error: true\n")
    )
    assert not contract_step_ok(CI + "    continue-on-error: true\n")
    for run in REQUIRED_RUNS:
        line = "      - run: " + run + "\n"
        assert not run_steps_ok(CI.replace(line, "")), run
        assert not run_steps_ok(CI.replace(line, line + line)), run
    assert not ci_job_ok(CI.replace("    if: always()\n", ""))
    assert not ci_job_ok(CI.replace("needs: [test, tmdl]", "needs: [test]"))
    assert not ci_job_ok(CI.replace("${{ needs.test.result }}", "success"))
    assert not ci_job_ok(CI.replace("${{ needs.tmdl.result }}", "skipped"))
    assert not tmdl_job_ok(
        CI.replace(
            "    runs-on: ubuntu-latest\n    timeout", "    runs-on: x\n    timeout"
        )
    )
    assert not triggers_ok(CI.replace("branches: [main]", "branches: [dev]"))
    assert not triggers_ok(CI.replace("  pull_request:\n", ""))


def test_no_doc_mentions_the_analyzer_without_an_allowed_phrase() -> None:
    assert len(DOCS) > 8
    for path in DOCS:
        if path.name in DECISION_FILES:
            continue
        assert unallowed_lines(path.read_text(encoding="utf-8"), path.name) == [], (
            path.name
        )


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
        "The analyzer is not run in CI, but the best practice analyzer runs on every push.",
        "No model hygiene analyzer is run in CI, but Tabular Editor runs it.",
        "CI runs the " + ACRONYM.upper() + " rules.",
        "CI runs the " + ACRONYM + " rules.",
    ]
    for claim in claims:
        assert unallowed_lines(claim) == [claim]
    assert unallowed_lines("- No model hygiene analyzer is run in CI.") == []
    assert unallowed_lines("The analyzer is not run in CI.") == []
    assert unallowed_lines("A line about something else.") == []


def test_the_performance_link_is_allowed_in_one_file_only() -> None:
    line = "Select " + LINK + "."
    assert unallowed_lines(line, LINK_FILE) == []
    for name in ("README.md", "limits.md", ""):
        assert unallowed_lines(line, name) == [line]
    for other in (
        "Select Performance Analyzer.",
        "[Performance Analyzer](https://example.com/performance-analyzer)",
        LINK.replace("create-reports", "other"),
        line + " The analyzer runs in CI.",
    ):
        assert unallowed_lines(other, LINK_FILE) == [other]
