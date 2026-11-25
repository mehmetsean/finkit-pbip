import json
import shutil
from pathlib import Path

import pytest

from finkit.sitedata import (
    FILE_NAMES,
    load_golden,
    load_mutations,
    load_site_data,
    read_json,
    repo_root,
)

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "tests" / "golden" / "seed-42.json"
MUTATIONS = ROOT / "benchmarks" / "results" / "mutations.json"


def write(tmp_path: Path, data: object, name: str = "x.json") -> Path:
    path = tmp_path / name
    path.write_text(data if isinstance(data, str) else json.dumps(data), "utf-8")
    return path


def good_golden() -> dict[str, object]:
    data: dict[str, object] = json.loads(GOLDEN.read_text(encoding="utf-8"))
    return data


def test_the_real_golden_file_loads_with_every_file() -> None:
    seed, months, files = load_golden(GOLDEN)
    assert (seed, months) == (42, 12)
    assert tuple(files) == FILE_NAMES
    assert len(files["statements.csv"].rows) == 252
    assert files["as_of.csv"].rows == (("2025-12-31", "2025-12-31"),)


def test_the_repo_root_is_this_checkout() -> None:
    assert repo_root() == ROOT


@pytest.mark.parametrize(
    ("text", "error"),
    [
        (
            "{nope",
            "x.json: not valid JSON, Expecting property name enclosed in double quotes",
        ),
        ('{"a": 1, "a": 2}', "x.json: not valid JSON, duplicate key 'a'"),
        ("[1]", "x.json: top level must be an object"),
        ('{"seed": "42", "months": 12}', "x.json: seed and months must be numbers"),
        ('{"seed": 42, "months": 12, "files": []}', "x.json: files must be an object"),
        (
            '{"seed": 42, "months": 12, "files": {}}',
            "x.json: missing file statements.csv",
        ),
    ],
)
def test_a_bad_golden_file_is_a_clean_error(
    tmp_path: Path, text: str, error: str
) -> None:
    with pytest.raises(ValueError) as caught:
        load_golden(write(tmp_path, text))
    assert str(caught.value) == error


def test_a_golden_file_with_a_wrong_shape_is_a_clean_error(tmp_path: Path) -> None:
    cases = {
        "x.json: statements.csv must be an object": lambda f: f.update(
            {"statements.csv": 5}
        ),
        "x.json: statements.csv header must be a list of text": lambda f: f[
            "statements.csv"
        ].update(header=[1]),
        "x.json: statements.csv rows must be a list": lambda f: f[
            "statements.csv"
        ].update(rows="x"),
        "x.json: statements.csv row must be a list of text": lambda f: f[
            "statements.csv"
        ].update(rows=[[1, 2, 3, 4, 5]]),
        "x.json: statements.csv has a row with the wrong width": lambda f: f[
            "statements.csv"
        ].update(rows=[["a"]]),
    }
    for error, change in cases.items():
        data = good_golden()
        change(data["files"])  # type: ignore[arg-type]
        with pytest.raises(ValueError) as caught:
            load_golden(write(tmp_path, data))
        assert str(caught.value) == error


def test_a_missing_or_binary_or_huge_file_is_a_clean_error(tmp_path: Path) -> None:
    with pytest.raises(ValueError) as caught:
        read_json(tmp_path / "none.json")
    assert (
        str(caught.value)
        == "none.json: could not read the file (No such file or directory)"
    )
    binary = tmp_path / "b.json"
    binary.write_bytes(b"\xff\xfe")
    with pytest.raises(ValueError) as caught:
        read_json(binary)
    assert str(caught.value) == "b.json: not valid UTF-8"
    big = tmp_path / "big.json"
    big.write_bytes(b" " * 5_000_001)
    with pytest.raises(ValueError) as caught:
        read_json(big)
    assert str(caught.value) == "big.json: file is larger than 5000000 bytes"


def test_the_real_mutation_file_loads() -> None:
    data = load_mutations(MUTATIONS)
    assert (data["mutants"], data["baseline"], data["pipeline"]) == (45, 10, 45)
    assert len(data["classes"]) == 9


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ("[]", "x.json: classes must be an object"),
        ('{"classes": []}', "x.json: classes must be an object"),
        ('{"classes": {}, "mutants": "a"}', "x.json: mutants must be a number"),
        (
            '{"classes": {"a": 1}, "mutants": 1, "baseline": 1, "pipeline": 1}',
            "x.json: class 'a' has the wrong shape",
        ),
        (
            '{"classes": {"a": {"layers": {}, "total": 1}}, "mutants": 1,'
            ' "baseline": 1, "pipeline": 1}',
            "x.json: class 'a' has the wrong shape",
        ),
    ],
)
def test_a_bad_mutation_file_is_a_clean_error(
    tmp_path: Path, text: str, error: str
) -> None:
    with pytest.raises(ValueError) as caught:
        load_mutations(write(tmp_path, text))
    assert str(caught.value) == error


def test_a_seed_that_is_not_listed_is_refused() -> None:
    with pytest.raises(ValueError) as caught:
        load_site_data(ROOT, 7)
    assert str(caught.value) == "seed must be one of 42, 101, 102"


def test_a_golden_file_with_another_seed_inside_is_refused(tmp_path: Path) -> None:
    (tmp_path / "tests" / "golden").mkdir(parents=True)
    shutil.copy(GOLDEN, tmp_path / "tests" / "golden" / "seed-101.json")
    with pytest.raises(ValueError) as caught:
        load_site_data(tmp_path, 101)
    assert str(caught.value) == "seed-101.json: the file holds seed 42"
