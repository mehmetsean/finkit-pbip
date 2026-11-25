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
