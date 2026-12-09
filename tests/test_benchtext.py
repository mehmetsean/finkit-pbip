from pathlib import Path

from finkit import benchtext

RESULTS = Path(__file__).resolve().parent.parent / "benchmarks" / "results"


def stored() -> tuple[dict[str, object], dict[str, object]]:
    data = benchtext.load(RESULTS / "mutations.json")
    timing = benchtext.load(RESULTS / "timing.json")
    return data, timing


def test_the_stored_results_have_no_prose_problem() -> None:
    data, timing = stored()
    assert benchtext.prose_problems(data, timing) == []


def test_a_class_with_another_count_is_a_problem() -> None:
    data, timing = stored()
    classes = data["classes"]
    assert isinstance(classes, dict)
    first = next(iter(classes))
    changed = {**classes, first: {**classes[first], "total": 4}}
    problems = benchtext.prose_problems({**data, "classes": changed}, timing)
    assert problems == ["the classes do not all hold 5 mutants"]


def test_a_missing_class_is_a_problem() -> None:
    data, timing = stored()
    classes = data["classes"]
    assert isinstance(classes, dict)
    fewer = dict(list(classes.items())[:-1])
    problems = benchtext.prose_problems({**data, "classes": fewer}, timing)
    assert problems == ["the number of classes is not 9"]


def test_other_timing_runs_are_a_problem() -> None:
    data, timing = stored()
    problems = benchtext.prose_problems(data, {**timing, "runs": 3})
    assert problems == ["the timing runs are not 5"]


def test_every_problem_is_listed_at_once() -> None:
    data, timing = stored()
    classes = data["classes"]
    rows = timing["rows"]
    assert isinstance(classes, dict) and isinstance(rows, list)
    one = {"x": {**next(iter(classes.values())), "total": 4}}
    bad_rows = [{**r, "duckdb_runs": 1} for r in rows]
    problems = benchtext.prose_problems(
        {**data, "classes": one}, {**timing, "rows": bad_rows, "runs": 1}
    )
    assert problems == [
        "the classes do not all hold 5 mutants",
        "the number of classes is not 9",
        "DuckDB runs are not 5, 5 and 5",
        "the timing runs are not 5",
    ]
