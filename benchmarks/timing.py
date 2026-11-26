"""Timing run."""

import json
import os
import platform
import random
import statistics
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from importlib.metadata import version
from pathlib import Path

import duckdb
import pandas as pd
from synthbiz.generate import Params, generate
from synthbiz.io import write_dataset

from finkit.build import write_sample_notice
from finkit.io import load_bridge, load_inputs, load_layout, load_statement_map
from finkit.layout import Edge, LayoutLine, build_layout
from finkit.model import Inputs, JournalLine, MapRow
from finkit.notice import SAMPLE_TEXT
from finkit.pipe import guarded
from finkit.readfile import plain, reason
from finkit.reference import reference
from finkit.sqlref import sql_reference_tables
from finkit.statements import check_map

ROOT = Path(__file__).resolve().parent.parent
SIZES = (10_000, 100_000, 1_000_000)
RUNS = 5
THREADS = 2
SEED = 7


def cpu_name() -> str:
    if sys.platform == "darwin":
        out = subprocess.run(
            ["/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string"],
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
        if out.stdout.strip():
            return out.stdout.strip()
    return platform.processor() or platform.machine()


def scaled(base: Inputs, count: int) -> Inputs:
    rng = random.Random(SEED)
    skip = {a.account_id for a in base.accounts if a.role}
    ids = sorted(a.account_id for a in base.accounts if a.account_id not in skip)
    dates = sorted({x.posting_date for x in base.journal_lines})
    lines = list(base.journal_lines)
    missing = count - len(lines)
    if missing < 0:
        raise ValueError("the base ledger is larger than the size")
    n = 0
    if missing == 1:
        raise ValueError("one extra line cannot balance")
    while missing > 0:
        n += 1
        size = 3 if missing % 2 == 1 else 2
        day = rng.choice(dates)
        picks = rng.sample(ids, size)
        cents = rng.randint(1, 100_000)
        if size == 2:
            parts = [(picks[0], cents, 0), (picks[1], 0, cents)]
        else:
            parts = [
                (picks[0], cents * 2, 0),
                (picks[1], 0, cents),
                (picks[2], 0, cents),
            ]
        for k, (account, debit, credit) in enumerate(parts):
            lines.append(
                JournalLine(f"JL-F{n}-{k}", f"JE-F{n}", day, account, debit, credit)
            )
        missing -= size
    return replace(base, journal_lines=tuple(lines))


def median_seconds(call: Callable[[], object], runs: int = RUNS) -> float:
    times = []
    for _ in range(runs):
        start = time.perf_counter()
        call()
        times.append(time.perf_counter() - start)
    return statistics.median(times)


def pandas_groupby(inputs: Inputs) -> object:
    frame = pd.DataFrame(
        {
            "period": [x.period for x in inputs.journal_lines],
            "account": [x.account_id for x in inputs.journal_lines],
            "cents": [x.amount_cents for x in inputs.journal_lines],
        }
    )
    return frame.groupby(["period", "account"])["cents"].sum()


def time_size(
    inputs: Inputs,
    rows: tuple[MapRow, ...],
    lines: tuple[LayoutLine, ...],
    edges: tuple[Edge, ...],
) -> dict[str, object]:
    layout = build_layout(lines, edges, rows)
    as_of: date = max(x.posting_date for x in inputs.journal_lines)

    def run_sql() -> object:
        check_map(inputs, rows)
        return sql_reference_tables(inputs, rows, layout, as_of)

    return {
        "lines": len(inputs.journal_lines),
        "python": median_seconds(lambda: reference(inputs, rows, lines, edges)),
        "duckdb": median_seconds(run_sql),
        "duckdb_runs": RUNS,
        "pandas": median_seconds(lambda: pandas_groupby(inputs)),
    }


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python benchmarks/timing.py OUT.json", file=sys.stderr)
        return 2
    if "FINKIT_SCRATCH" not in os.environ:
        print("set FINKIT_SCRATCH to a folder with free space", file=sys.stderr)
        return 2
    out = Path(argv[1])
    try:
        write_sample_notice(out.parent)
    except (OSError, ValueError) as e:
        print(f"Error: cannot write to {plain(argv[1])}: {reason(e)}", file=sys.stderr)
        return 1
    load_start = round(os.getloadavg()[0], 1)
    real_connect = duckdb.connect

    def limited(database: str = ":memory:") -> duckdb.DuckDBPyConnection:
        return real_connect(database, config={"threads": THREADS})

    parent = Path(os.environ["FINKIT_SCRATCH"]) / "tmp"
    parent.mkdir(parents=True, exist_ok=True)
    folder = tempfile.TemporaryDirectory(dir=parent)
    duckdb.connect = limited  # type: ignore[assignment]
    try:
        scratch = Path(folder.name)
        write_dataset(
            generate(Params(seed=42, months=12, budget_and_cash_flow=True)), scratch
        )
        base = load_inputs(scratch)
        rows = load_statement_map(ROOT / "mapping" / "statement_map.csv")
        lines = load_layout(ROOT / "mapping" / "layout.csv")
        edges = load_bridge(ROOT / "mapping" / "bridge.csv")
        results = []
        for size in SIZES:
            row = time_size(scaled(base, size), rows, lines, edges)
            print(row)
            results.append(row)
    finally:
        duckdb.connect = real_connect  # type: ignore[assignment]
        folder.cleanup()
    data = {
        "machine": {
            "cpu": cpu_name(),
            "cores": os.cpu_count(),
            "os": platform.platform(),
            "python": platform.python_version(),
            "duckdb": version("duckdb"),
            "pandas": version("pandas"),
            "duckdb_threads": THREADS,
            "load_average_start": load_start,
        },
        "runs": RUNS,
        "rows": results,
    }
    try:
        out.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    except OSError as e:
        print(f"Error: cannot write to {plain(argv[1])}: {reason(e)}", file=sys.stderr)
        return 1
    print(SAMPLE_TEXT, end="")
    return 0


if __name__ == "__main__":
    sys.exit(guarded(lambda: main(sys.argv)))
