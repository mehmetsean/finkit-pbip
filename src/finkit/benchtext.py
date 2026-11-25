"""Tables for docs/benchmark.md."""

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
        f"{data['runs']} runs for Python and pandas, median. "
        f"DuckDB threads limited to {m['duckdb_threads']}. "
        f"One minute load average at the start: {m['load_average_start']}."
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


def method_line(data: dict[str, object]) -> str:
    classes = data["classes"]
    assert isinstance(classes, dict)
    per = {row["total"] for row in classes.values()}
    return (
        f"applies {data['mutants']} planted defects, "
        f"{per.pop() if len(per) == 1 else '?'} in each of {len(classes)} classes."
    )


def ratio_line(timing: dict[str, object]) -> str:
    rows = _rows(timing)
    sizes = [f"{int(r['lines']):,}" for r in rows]
    ratios = [str(round(r["duckdb"] / r["python"])) for r in rows]
    return (
        f"DuckDB took {_join(ratios)} times as long as pure Python at "
        f"{_join(sizes)} lines."
    )


def _join(items: list[str]) -> str:
    return ", ".join(items[:-1]) + " and " + items[-1]


def prose_parts(data: dict[str, object], timing: dict[str, object]) -> list[str]:
    total = data["mutants"]
    return [
        method_line(data),
        f"for these {total} defects",
        f"This runs the {total} mutants",
        ratio_line(timing),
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
    ratios = [r["duckdb"] / r["python"] for r in rows]
    if not all(x > 1 for x in ratios):
        problems.append("pure Python is not faster than DuckDB at every size")
    if ratios != sorted(set(ratios)):
        problems.append("the DuckDB to Python ratio does not grow with the size")
    if [r["duckdb_runs"] for r in rows] != [5, 5, 1]:
        problems.append("DuckDB runs are not 5, 5 and 1")
    if timing["runs"] != 5:
        problems.append("the timing runs are not 5")
    return problems
