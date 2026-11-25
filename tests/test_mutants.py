import importlib.util
import json
import re
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st
from synthbiz.generate import Params, generate
from synthbiz.io import write_dataset

from finkit import benchtext
from finkit.mutants import (
    BASELINE,
    CLASSES,
    LAYERS,
    PER_CLASS,
    Mutant,
    Outcome,
    Patch,
    PatchError,
    apply_patch,
    catalogue,
    results_text,
    run_mutant,
)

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
        PatchError, match=re.escape("a.txt: expected the text once, found it 0 times")
    ):
        apply_patch(tmp_path, Patch("model", "a.txt", "three", "x"))


def test_a_patch_fails_when_the_text_is_found_twice(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("one one", encoding="utf-8")
    with pytest.raises(
        PatchError, match=re.escape("a.txt: expected the text once, found it 2 times")
    ):
        apply_patch(tmp_path, Patch("model", "a.txt", "one", "x"))


def test_a_patch_fails_on_empty_text_and_on_a_missing_file(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("one", encoding="utf-8")
    with pytest.raises(
        PatchError, match=re.escape("a.txt: the text to replace is empty")
    ):
        apply_patch(tmp_path, Patch("model", "a.txt", "", "x"))
    with pytest.raises(PatchError, match=re.escape("b.txt: could not read the file")):
        apply_patch(tmp_path, Patch("model", "b.txt", "one", "x"))


def test_a_bom_patch_writes_the_three_bytes(tmp_path: Path) -> None:
    (tmp_path / "a.tmdl").write_text("model M\n", encoding="utf-8")
    apply_patch(tmp_path, Patch("model", "a.tmdl", "model M\n", "﻿model M\n"))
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


def test_the_reproduce_script_checks_the_docs(tmp_path: Path) -> None:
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
    assert module.main(["x"]) == 2
    assert module.main(["x", str(tmp_path), "--other"]) == 2
