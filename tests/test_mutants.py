import importlib.util
import json
import re
import shutil
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st
from synthbiz.generate import Params, generate
from synthbiz.io import write_dataset

from finkit import benchtext
from finkit.io import load_inputs
from finkit.mutants import (
    BASELINE,
    CLASSES,
    LAYERS,
    MAP_FILE,
    PER_CLASS,
    Mutant,
    Outcome,
    Patch,
    PatchError,
    apply_patch,
    catalogue,
    numbers_problem,
    results_text,
    run_mutant,
)
from finkit.notice import SAMPLE_TEXT
from finkit.refout import run_reference

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "benchmarks" / "results"
SPEC = importlib.util.spec_from_file_location(
    "mutations_script", ROOT / "benchmarks" / "mutations.py"
)
assert SPEC is not None and SPEC.loader is not None
SCRIPT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SCRIPT)

FIRST_LAYER = {
    "syntax error": "parse",
    "BOM": "files",
    "relationship direction or cardinality": "contract",
    "missing relationship": "contract",
    "account mapped to the wrong line": "numbers",
    "sign flip in the bridge": "numbers",
    "aging bucket boundary": "contract",
    "renamed or deleted measure": "contract",
    "changed DAX expression": "contract",
}


@pytest.fixture(scope="module")
def outcomes(tmp_path_factory: pytest.TempPathFactory) -> list[Outcome]:
    found = SCRIPT.run_all(tmp_path_factory.mktemp("mutants"))
    assert isinstance(found, list)
    return found


def test_the_catalogue_has_five_mutants_for_each_of_nine_classes() -> None:
    mutants = catalogue()
    assert len(CLASSES) == 9
    assert PER_CLASS == 5
    assert len(mutants) == 45
    assert len({m.mutant_id for m in mutants}) == 45
    for kind in CLASSES:
        assert [m.kind for m in mutants].count(kind) == PER_CLASS


def test_the_suite_catches_every_mutant_and_the_baseline_catches_ten(
    outcomes: list[Outcome],
) -> None:
    assert len(outcomes) == 45
    assert sum(o.pipeline_caught for o in outcomes) == 45
    assert sum(o.baseline_caught for o in outcomes) == 10
    assert set(BASELINE) <= set(LAYERS)


@pytest.mark.parametrize("kind", CLASSES)
def test_each_class_is_caught_first_by_the_documented_layer(
    outcomes: list[Outcome], kind: str
) -> None:
    mine = [o for o in outcomes if o.kind == kind]
    assert len(mine) == PER_CLASS
    assert {o.layer for o in mine} == {FIRST_LAYER[kind]}


def test_changed_expressions_are_reported_as_not_verified(
    outcomes: list[Outcome],
) -> None:
    mine = [o for o in outcomes if o.kind == "changed DAX expression"]
    assert len(mine) == PER_CLASS
    for o in mine:
        assert "expression changed. It is not verified on an engine" in o.detail


def test_the_stored_results_equal_a_fresh_run(outcomes: list[Outcome]) -> None:
    stored = (RESULTS / "mutations.json").read_text(encoding="utf-8")
    assert stored == results_text(outcomes)


def test_the_docs_table_is_the_stored_results() -> None:
    data = benchtext.load(RESULTS / "mutations.json")
    doc = (ROOT / "docs" / "benchmark.md").read_text(encoding="utf-8")
    assert benchtext.mutation_table(data) in doc
    timing = benchtext.load(RESULTS / "timing.json")
    assert benchtext.timing_table(timing) in doc
    assert benchtext.machine_line(timing) in doc
    assert benchtext.headline(data) in doc
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert benchtext.headline(data) in readme
    before = benchtext.load(RESULTS / "timing_before_bulk_load.json")
    for part in benchtext.prose_parts(data, timing, before):
        assert part in doc
    assert benchtext.prose_problems(data, timing) == []


@pytest.fixture(scope="module")
def source(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("source")
    write_dataset(
        generate(Params(seed=42, months=12, budget_and_cash_flow=True)), folder
    )
    return folder


def run_one(
    mutant: Mutant, source: Path, work: Path, contract: Path | None = None
) -> Outcome:
    return run_mutant(
        mutant,
        ROOT / "model" / "FinKit.SemanticModel",
        ROOT / "mapping",
        contract or ROOT / "contract",
        source,
        ROOT / "tests" / "golden" / "seed-42.json",
        work,
    )


def test_an_unchanged_mapping_patch_is_not_caught(source: Path, tmp_path: Path) -> None:
    line = "6900,PL,OPERATING_EXPENSE"
    mutant = Mutant("same", "none", Patch("mapping", "statement_map.csv", line, line))
    out = run_one(mutant, source, tmp_path)
    assert out.layer is None
    assert out.detail == "not caught"
    assert not out.pipeline_caught
    assert not out.baseline_caught


def test_an_unchanged_model_patch_is_not_caught(source: Path, tmp_path: Path) -> None:
    line = "model Model\n"
    path = "definition/model.tmdl"
    out = run_one(
        Mutant("same", "none", Patch("model", path, line, line)), source, tmp_path
    )
    assert out.layer is None


def test_a_mapping_the_reference_refuses_is_caught_by_the_numbers_layer(
    source: Path, tmp_path: Path
) -> None:
    patch = Patch(
        "mapping",
        "statement_map.csv",
        "6500,PL,DEPRECIATION",
        "6500,PL,OPERATING_EXPENSE",
    )
    out = run_one(Mutant("refused", "none", patch), source, tmp_path)
    assert out.layer == "numbers"
    assert out.detail.startswith(
        "reference refused: layout: line 'DEPRECIATION' has no map account"
    )


def test_a_bad_contract_file_is_reported_by_the_contract_layer(
    source: Path, tmp_path: Path
) -> None:
    contract = tmp_path / "contract"
    contract.mkdir()
    (contract / "model.json").write_text("[]", encoding="utf-8")
    (contract / "dax_snapshot.json").write_text("{}", encoding="utf-8")
    line = "model Model\n"
    path = "definition/model.tmdl"
    mutant = Mutant("same", "none", Patch("model", path, line, line))
    out = run_one(mutant, source, tmp_path / "work", contract)
    assert out.layer == "contract"
    assert out.detail == "model.json: top level must be an object"


def test_every_patch_target_is_found_exactly_once(tmp_path: Path) -> None:
    for number, mutant in enumerate(catalogue()):
        root = tmp_path / str(number)
        base = ROOT / "model" / "FinKit.SemanticModel"
        if mutant.patch.area == "mapping":
            base = ROOT / "mapping"
        target = root / mutant.patch.path
        target.parent.mkdir(parents=True)
        target.write_bytes((base / mutant.patch.path).read_bytes())
        apply_patch(root, mutant.patch)
        assert target.read_text(encoding="utf-8") != (
            base / mutant.patch.path
        ).read_text(encoding="utf-8")


def test_a_patch_fails_when_the_text_is_missing(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("one two", encoding="utf-8")
    with pytest.raises(
        PatchError,
        match="^" + re.escape("a.txt: expected the text once, found it 0 times") + "$",
    ):
        apply_patch(tmp_path, Patch("model", "a.txt", "three", "x"))


def test_a_patch_fails_when_the_text_is_found_twice(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("one one", encoding="utf-8")
    with pytest.raises(
        PatchError,
        match="^" + re.escape("a.txt: expected the text once, found it 2 times") + "$",
    ):
        apply_patch(tmp_path, Patch("model", "a.txt", "one", "x"))


def test_a_patch_fails_on_empty_text_and_on_a_missing_file(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("one", encoding="utf-8")
    with pytest.raises(
        PatchError, match="^" + re.escape("a.txt: the text to replace is empty") + "$"
    ):
        apply_patch(tmp_path, Patch("model", "a.txt", "", "x"))
    with pytest.raises(
        PatchError,
        match="^"
        + re.escape(
            "b.txt: could not read the file ([Errno 2] No such file or directory: "
            + repr(str(tmp_path / "b.txt"))
            + ")"
        )
        + "$",
    ):
        apply_patch(tmp_path, Patch("model", "b.txt", "one", "x"))


def test_a_bom_patch_writes_the_three_bytes(tmp_path: Path) -> None:
    (tmp_path / "a.tmdl").write_text("model M\n", encoding="utf-8")
    apply_patch(tmp_path, Patch("model", "a.tmdl", "model M\n", "\ufeffmodel M\n"))
    assert (tmp_path / "a.tmdl").read_bytes() == b"\xef\xbb\xbfmodel M\n"


@given(
    st.text(alphabet="abc \n", max_size=30),
    st.text(alphabet="xyz", min_size=1, max_size=5),
    st.text(alphabet="abc \n", max_size=30),
    st.text(alphabet="def", max_size=5),
)
def test_a_patch_and_its_reverse_restore_the_file(
    before: str, old: str, after: str, new: str
) -> None:
    import tempfile

    text = before + old + after
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root / "a.txt").write_text(text, encoding="utf-8", newline="")
        apply_patch(root, Patch("model", "a.txt", old, new))
        patched = (root / "a.txt").read_bytes().decode("utf-8")
        assert patched == before + new + after
        if new:
            apply_patch(root, Patch("model", "a.txt", new, old))
            restored = (root / "a.txt").read_bytes().decode("utf-8")
            assert restored == text


def test_the_results_file_has_the_documented_shape() -> None:
    data = json.loads((RESULTS / "mutations.json").read_text(encoding="utf-8"))
    assert data["mutants"] == 45
    assert list(data["classes"]) == list(CLASSES)
    assert len(data["each"]) == 45


def test_the_table_text_for_a_small_result() -> None:
    data = {
        "mutants": 3,
        "baseline": 1,
        "pipeline": 2,
        "classes": {
            "a": {
                "total": 2,
                "baseline": 1,
                "pipeline": 2,
                "layers": {"files": 1, "parse": 1},
            },
            "b": {"total": 1, "baseline": 0, "pipeline": 0, "layers": {"none": 1}},
        },
    }
    assert benchtext.mutation_table(data) == (
        "| Class | Mutants | Baseline B | Pipeline | Layer that caught them |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| a | 2 | 1 | 2 | files 1, parse 1 |\n"
        "| b | 1 | 0 | 0 | none 1 |\n"
        "| all | 3 | 1 | 2 | |\n"
    )
    assert benchtext.headline(data) == (
        "The pipeline caught 2 of 3 planted defects and the baseline caught 1 of 3."
    )


def test_the_reproduce_script_checks_the_docs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    spec = importlib.util.spec_from_file_location(
        "reproduce", ROOT / "scripts" / "reproduce_readme.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.main(["x", str(tmp_path / "out"), "--check"]) == 0
    assert (tmp_path / "out" / "mutations.json").read_text(encoding="utf-8") == (
        RESULTS / "mutations.json"
    ).read_text(encoding="utf-8")
    notice = (tmp_path / "out" / "NOTICE.txt").read_text(encoding="utf-8")
    assert notice == SAMPLE_TEXT
    assert SAMPLE_TEXT in capsys.readouterr().out
    assert module.main(["x"]) == 2
    assert "OUT_DIR [--check] [--timing]" in capsys.readouterr().err
    assert module.main(["x", str(tmp_path), "--other"]) == 2


def by_kind(outcomes: list[Outcome], kind: str) -> list[Outcome]:
    mine = [o for o in outcomes if o.kind == kind]
    assert len(mine) == PER_CLASS
    return mine


def test_account_mapping_mutants_pass_every_identity_and_fail_the_golden_file(
    source: Path, tmp_path: Path
) -> None:
    mutants = [m for m in catalogue() if m.kind == "account mapped to the wrong line"]
    assert len(mutants) == PER_CLASS
    for number, mutant in enumerate(mutants):
        mapping = tmp_path / f"map{number}"
        shutil.copytree(ROOT / "mapping", mapping)
        apply_patch(mapping, mutant.patch)
        results = run_reference(
            source,
            mapping / MAP_FILE,
            mapping / "layout.csv",
            mapping / "bridge.csv",
            tmp_path / f"out{number}",
        )
        assert len(results) > 0
        assert [r.name for r in results if r.status == "FAIL"] == []
        golden = ROOT / "tests" / "golden" / "seed-42.json"
        assert numbers_problem(
            source, mapping, golden, tmp_path / f"again{number}"
        ) == ("statements.csv differs from the golden file")


def test_account_mapping_outcomes_name_the_golden_comparison(
    outcomes: list[Outcome],
) -> None:
    for o in by_kind(outcomes, "account mapped to the wrong line"):
        assert o.layer == "numbers"
        assert o.detail == "statements.csv differs from the golden file"


def test_sign_flip_mutants_fail_the_named_layout_identity(
    outcomes: list[Outcome],
) -> None:
    for o in by_kind(outcomes, "sign flip in the bridge"):
        assert o.layer == "numbers"
        assert o.detail == (
            "identity failed: layout totals equal the account type totals"
        )


RELATION_ENDS = (
    "FactGL.account_id -> DimAccount.account_id",
    "FactBudget.account_id -> DimAccount.account_id",
    "FactAROpen.party_id -> DimCustomer.customer_id",
    "FactGL.posting_date -> DimDate.date",
    "FactAPOpen.party_id -> DimVendor.vendor_id",
)
MISSING_ENDS = (
    "FactGL.account_id -> DimAccount.account_id",
    "FactGL.posting_date -> DimDate.date",
    "FactBudget.account_id -> DimAccount.account_id",
    "FactAROpen.party_id -> DimCustomer.customer_id",
    "FactAPOpen.party_id -> DimVendor.vendor_id",
)
CHANGED_TAILS = (
    "many to one | bothDirections | active",
    "many to one | bothDirections | active",
    "many to one | bothDirections | active",
    "many to many | oneDirection | active",
    "many to many | oneDirection | active",
)
GONE = "relationships: in the contract, not in the model: "
EXTRA = "relationships: in the model, not in the contract: "
ORIGINAL = "many to one | oneDirection | active"


def test_direction_and_cardinality_mutants_report_the_old_and_the_new_relationship(
    outcomes: list[Outcome],
) -> None:
    mine = by_kind(outcomes, "relationship direction or cardinality")
    for o, ends, tail in zip(mine, RELATION_ENDS, CHANGED_TAILS, strict=True):
        assert o.layer == "contract"
        assert o.detail == (f"{GONE}{ends} | {ORIGINAL}; {EXTRA}{ends} | {tail}")


def test_missing_relationship_mutants_report_only_the_missing_relationship(
    outcomes: list[Outcome],
) -> None:
    mine = by_kind(outcomes, "missing relationship")
    for o, ends in zip(mine, MISSING_ENDS, strict=True):
        assert o.layer == "contract"
        assert o.detail == f"{GONE}{ends} | {ORIGINAL}"
        assert EXTRA not in o.detail


def test_the_stored_results_keep_the_detail_of_each_mutant(
    outcomes: list[Outcome],
) -> None:
    data = json.loads((RESULTS / "mutations.json").read_text(encoding="utf-8"))
    assert [e[2] for e in data["each"]] == [o.detail for o in outcomes]
    assert all(len(e) == 3 and e[2] for e in data["each"])


def test_the_prose_checks_fail_on_a_changed_result() -> None:
    data = benchtext.load(RESULTS / "mutations.json")
    timing = benchtext.load(RESULTS / "timing.json")
    assert benchtext.prose_problems(data, timing) == []
    rows = timing["rows"]
    assert isinstance(rows, list)
    assert [r["duckdb_runs"] for r in rows] == [5, 5, 5]
    fewer = {**timing, "rows": [{**r, "duckdb_runs": 1} for r in rows]}
    assert "DuckDB runs are not 5, 5 and 5" in benchtext.prose_problems(data, fewer)


def test_the_timing_sentences_follow_the_numbers() -> None:
    def make(pairs: list[tuple[float, float]], load: float, cores: int) -> dict:
        rows = [
            {"lines": 10 ** (i + 4), "python": p, "duckdb": d, "duckdb_runs": 5}
            for i, (p, d) in enumerate(pairs)
        ]
        return {
            "machine": {"load_average_start": load, "cores": cores},
            "rows": rows,
        }

    falling = make([(1.0, 3.0), (2.0, 3.0), (4.0, 4.0)], 12.5, 10)
    assert benchtext.ratio_line(falling) == (
        "DuckDB took 3.0, 1.5 and 1.0 times as long as pure Python at "
        "10,000, 100,000 and 1,000,000 lines."
    )
    assert (
        benchtext.trend_line(falling) == "The ratio fell as the number of lines grew."
    )
    rising = make([(1.0, 1.0), (1.0, 2.0), (1.0, 3.0)], 1.0, 10)
    assert benchtext.trend_line(rising) == "The ratio rose as the number of lines grew."
    mixed = make([(1.0, 1.0), (1.0, 3.0), (1.0, 2.0)], 1.0, 10)
    unclear = "The ratio did not move in one direction as the number of lines grew."
    assert benchtext.trend_line(mixed) == unclear
    tie_then_fall = make([(1.0, 2.0), (1.0, 2.0), (1.0, 1.0)], 1.0, 10)
    assert benchtext.trend_line(tie_then_fall) == unclear
    tie_then_rise = make([(1.0, 1.0), (1.0, 1.0), (1.0, 2.0)], 1.0, 10)
    assert benchtext.trend_line(tie_then_rise) == unclear
    python_wins = "In this run pure Python took less time than DuckDB at every size."
    duckdb_wins = "In this run DuckDB took less time than pure Python at every size."
    neither = "In this run neither engine took less time at every size."
    assert benchtext.faster_line(make([(1.0, 3.0), (2.0, 3.0)], 1.0, 10)) == python_wins
    assert benchtext.faster_line(make([(3.0, 1.0), (3.0, 2.0)], 1.0, 10)) == duckdb_wins
    assert benchtext.faster_line(mixed) == neither
    assert benchtext.faster_line(falling) == neither
    assert benchtext.faster_line(make([(3.0, 1.0), (2.0, 2.0)], 1.0, 10)) == neither
    assert benchtext.faster_line(make([(1.0, 3.0), (3.0, 1.0)], 1.0, 10)) == neither
    assert benchtext.busy_line(falling) == (
        "The machine was busy: the load average at the start (12.5) was above "
        "the number of cores (10), so the seconds are rough."
    )
    assert benchtext.busy_line(rising) == (
        "The machine was not busy: the load average at the start (1.0) was not "
        "above the number of cores (10)."
    )
    assert benchtext.busy_line(make([(1.0, 1.0)], 10.0, 10)).startswith(
        "The machine was not busy"
    )
    assert benchtext.before_line(falling, rising) == (
        "Before the bulk load, one benchmark run of the earlier code gave DuckDB times of "
        "3.000, 3.000 and 4.000 seconds (load average 12.5 at the start, stored "
        "in benchmarks/results/timing_before_bulk_load.json). The same sizes now "
        "take 1.000, 2.000 and 3.000 seconds."
    )


def test_the_run_words_and_the_intro_follow_the_stored_counts() -> None:
    data = benchtext.load(RESULTS / "mutations.json")
    timing = benchtext.load(RESULTS / "timing.json")
    same = "5 runs each for Python, DuckDB and pandas, median."
    assert benchtext.run_words(timing) == same
    assert f"pandas 3.1.1. {same} DuckDB threads" in benchtext.machine_line(timing)
    rows = timing["rows"]
    assert isinstance(rows, list)
    one = {**timing, "rows": [{**rows[0], "duckdb_runs": 1}, *rows[1:]]}
    assert benchtext.run_words(one) == (
        "5 runs for Python and pandas, median. The DuckDB runs are in the table."
    )
    assert benchtext.run_words({**timing, "runs": 3}) == (
        "3 runs for Python and pandas, median. The DuckDB runs are in the table."
    )
    assert benchtext.intro_line(data, timing) == (
        "The check covers the tables, the machine line, the counts in the method "
        "sentence and the sentences made from the stored results: 5 mutants in "
        "each of 9 classes, DuckDB runs of 5, 5 and 5, which engine took less "
        "time, the ratios, the ratio trend, the machine load and the earlier run."
    )
    assert "DuckDB runs of 1, 5 and 5, which" in benchtext.intro_line(data, one)
    classes = data["classes"]
    assert isinstance(classes, dict)
    first = next(iter(classes))
    fewer = {k: v for k, v in classes.items() if k != first}
    assert "5 mutants in each of 8 classes" in benchtext.intro_line(
        {**data, "classes": fewer}, timing
    )
    uneven = {**classes, first: {**classes[first], "total": 4}}
    assert "4 and 5 mutants in each of 9 classes" in benchtext.intro_line(
        {**data, "classes": uneven}, timing
    )
    doc = (ROOT / "docs" / "benchmark.md").read_text(encoding="utf-8")
    before = benchtext.load(RESULTS / "timing_before_bulk_load.json")
    parts = benchtext.prose_parts(data, timing, before)
    assert benchtext.intro_line(data, timing) in parts
    assert benchtext.faster_line(timing) in parts
    assert doc.splitlines()[2].count(benchtext.intro_line(data, timing)) == 1
    assert "In this run" in doc and doc.count("In this run") == doc.count(
        benchtext.faster_line(timing)
    )


TIMING = importlib.util.spec_from_file_location(
    "timing_script", ROOT / "benchmarks" / "timing.py"
)
assert TIMING is not None and TIMING.loader is not None
TIMING_SCRIPT = importlib.util.module_from_spec(TIMING)
TIMING.loader.exec_module(TIMING_SCRIPT)


def test_the_timing_helpers_scale_a_ledger_and_run_a_call(source: Path) -> None:
    base = load_inputs(source)
    start = len(base.journal_lines)
    for extra in (0, 2, 3, 7):
        grown = TIMING_SCRIPT.scaled(base, start + extra)
        assert len(grown.journal_lines) == start + extra
        added = grown.journal_lines[start:]
        assert sum(x.amount_cents for x in added) == 0
    with pytest.raises(
        ValueError, match="^" + re.escape("one extra line cannot balance") + "$"
    ):
        TIMING_SCRIPT.scaled(base, start + 1)
    with pytest.raises(
        ValueError,
        match="^" + re.escape("the base ledger is larger than the size") + "$",
    ):
        TIMING_SCRIPT.scaled(base, start - 1)
    calls: list[int] = []
    seconds = TIMING_SCRIPT.median_seconds(lambda: calls.append(1), 3)
    assert len(calls) == 3
    assert seconds >= 0
