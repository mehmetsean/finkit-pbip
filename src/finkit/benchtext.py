"""Benchmark tables."""

import json
from pathlib import Path


def mutation_table(data: dict[str, object]) -> str:
    classes = data["classes"]
    assert isinstance(classes, dict)
    lines = [
        "| Class | Mutants | Baseline B | Pipeline | Layer that caught them |",
        "| --- | --- | --- | --- | --- |",
    ]
    for name, row in classes.items():
        layers = ", ".join(f"{k} {v}" for k, v in row["layers"].items())
        lines.append(
            f"| {name} | {row['total']} | {row['baseline']} | {row['pipeline']} "
            f"| {layers} |"
        )
    lines.append(
        f"| all | {data['mutants']} | {data['baseline']} | {data['pipeline']} | |"
    )
    return "\n".join(lines) + "\n"


def timing_table(data: dict[str, object]) -> str:
    lines = [
        "| GL lines | Pure Python (s) | DuckDB (s) | DuckDB runs "
        "| pandas groupby (s) |",
        "| --- | --- | --- | --- | --- |",
    ]
    rows = data["rows"]
    assert isinstance(rows, list)
    for row in rows:
        lines.append(
            f"| {row['lines']:,} | {row['python']:.3f} | {row['duckdb']:.3f} "
            f"| {row['duckdb_runs']} | {row['pandas']:.3f} |"
        )
    return "\n".join(lines) + "\n"


def machine_line(data: dict[str, object]) -> str:
    m = data["machine"]
    assert isinstance(m, dict)
    return (
        f"CPU {m['cpu']}, {m['cores']} cores, OS {m['os']}, "
        f"Python {m['python']}, duckdb {m['duckdb']}, pandas {m['pandas']}. "
        f"{run_words(data)} "
        f"DuckDB threads limited to {m['duckdb_threads']}. "
        f"One minute load average at the start: {m['load_average_start']}."
    )


def run_words(timing: dict[str, object]) -> str:
    runs = timing["runs"]
    if all(r["duckdb_runs"] == runs for r in _rows(timing)):
        return f"{runs} runs each for Python, DuckDB and pandas, median."
    return (
        f"{runs} runs for Python and pandas, median. The DuckDB runs are in the table."
    )


def load(path: Path) -> dict[str, object]:
    data = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def headline(data: dict[str, object]) -> str:
    return (
        f"The pipeline caught {data['pipeline']} of {data['mutants']} planted "
        f"defects and the baseline caught {data['baseline']} of {data['mutants']}."
    )


def _rows(timing: dict[str, object]) -> list[dict[str, float]]:
    rows = timing["rows"]
    assert isinstance(rows, list)
    return rows


def defect_words(data: dict[str, object]) -> str:
    classes = data["classes"]
    assert isinstance(classes, dict)
    per = {row["total"] for row in classes.values()}
    return (
        f"{data['mutants']} planted defects, "
        f"{per.pop() if len(per) == 1 else '?'} in each of {len(classes)} classes"
    )


def method_line(data: dict[str, object]) -> str:
    return f"applies {defect_words(data)}."


def _ratios(timing: dict[str, object]) -> list[float]:
    return [r["duckdb"] / r["python"] for r in _rows(timing)]


def ratio_line(timing: dict[str, object]) -> str:
    rows = _rows(timing)
    sizes = [f"{int(r['lines']):,}" for r in rows]
    ratios = [f"{x:.1f}" for x in _ratios(timing)]
    return (
        f"DuckDB took {_join(ratios)} times as long as pure Python at "
        f"{_join(sizes)} lines."
    )


def faster_line(timing: dict[str, object]) -> str:
    ratios = _ratios(timing)
    if all(x > 1 for x in ratios):
        return "In this run pure Python took less time than DuckDB at every size."
    if all(x < 1 for x in ratios):
        return "In this run DuckDB took less time than pure Python at every size."
    return "In this run neither engine took less time at every size."


def trend_line(timing: dict[str, object]) -> str:
    ratios = _ratios(timing)
    pairs = list(zip(ratios, ratios[1:], strict=False))
    if all(a > b for a, b in pairs):
        word = "fell"
    elif all(a < b for a, b in pairs):
        word = "rose"
    else:
        word = "did not move in one direction"
    return f"The ratio {word} as the number of lines grew."


def busy_line(timing: dict[str, object]) -> str:
    machine = timing["machine"]
    assert isinstance(machine, dict)
    load = machine["load_average_start"]
    cores = machine["cores"]
    if load > cores:
        return (
            f"The machine was busy: the load average at the start ({load}) was "
            f"above the number of cores ({cores}), so the seconds are rough."
        )
    return (
        f"The machine was not busy: the load average at the start ({load}) was "
        f"not above the number of cores ({cores})."
    )


def before_line(before: dict[str, object], timing: dict[str, object]) -> str:
    seconds = [f"{r['duckdb']:.3f}" for r in _rows(before)]
    machine = before["machine"]
    assert isinstance(machine, dict)
    now = [f"{r['duckdb']:.3f}" for r in _rows(timing)]
    return (
        "Before the bulk load, one benchmark run of the earlier code gave DuckDB "
        f"times of {_join(seconds)} seconds "
        f"(load average {machine['load_average_start']} at the start, "
        "stored in benchmarks/results/timing_before_bulk_load.json). "
        f"The same sizes now take {_join(now)} seconds."
    )


def _join(items: list[str]) -> str:
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " and " + items[-1]


def intro_line(data: dict[str, object], timing: dict[str, object]) -> str:
    classes = data["classes"]
    assert isinstance(classes, dict)
    per = sorted({row["total"] for row in classes.values()})
    runs = [str(r["duckdb_runs"]) for r in _rows(timing)]
    return (
        "The check covers the tables, the machine line, the counts in the method "
        "sentence and the sentences made from the stored results: "
        f"{_join([str(x) for x in per])} mutants in each of {len(classes)} "
        f"classes, DuckDB runs of {_join(runs)}, which engine took less time, "
        "the ratios, the ratio trend, the machine load and the earlier run."
    )


def prose_parts(
    data: dict[str, object], timing: dict[str, object], before: dict[str, object]
) -> list[str]:
    total = data["mutants"]
    return [
        intro_line(data, timing),
        method_line(data),
        f"for these {total} defects",
        f"This runs the {total} mutants",
        faster_line(timing),
        ratio_line(timing),
        trend_line(timing),
        busy_line(timing),
        before_line(before, timing),
    ]


def prose_problems(data: dict[str, object], timing: dict[str, object]) -> list[str]:
    problems = []
    classes = data["classes"]
    assert isinstance(classes, dict)
    if {row["total"] for row in classes.values()} != {5}:
        problems.append("the classes do not all hold 5 mutants")
    if len(classes) != 9:
        problems.append("the number of classes is not 9")
    rows = _rows(timing)
    if [r["duckdb_runs"] for r in rows] != [5, 5, 5]:
        problems.append("DuckDB runs are not 5, 5 and 5")
    if timing["runs"] != 5:
        problems.append("the timing runs are not 5")
    return problems
