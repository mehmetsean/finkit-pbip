"""Benchmark numbers."""

import importlib.util
import subprocess
import sys
import tempfile
from pathlib import Path

from finkit import benchtext
from finkit.pipe import guarded

ROOT = Path(__file__).resolve().parent.parent
STORED = ROOT / "benchmarks" / "results"
USAGE = "usage: python scripts/reproduce_readme.py OUT_DIR [--check] [--timing]"


def load_script(name: str) -> object:
    spec = importlib.util.spec_from_file_location(
        name, ROOT / "benchmarks" / f"{name}.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main(argv: list[str]) -> int:
    args = [a for a in argv[1:] if not a.startswith("--")]
    flags = {a for a in argv[1:] if a.startswith("--")}
    if len(args) != 1 or not flags <= {"--check", "--timing"}:
        print(USAGE, file=sys.stderr)
        return 2
    out = Path(args[0])
    out.mkdir(parents=True, exist_ok=True)
    script = load_script("mutations")
    with tempfile.TemporaryDirectory() as folder:
        outcomes = script.run_all(Path(folder))  # type: ignore[attr-defined]
    from finkit.mutants import results_text

    (out / "mutations.json").write_text(results_text(outcomes), encoding="utf-8")
    if "--timing" in flags:
        subprocess.run(
            [
                sys.executable,
                str(ROOT / "benchmarks" / "timing.py"),
                str(out / "timing.json"),
            ],
            check=True,
            timeout=7200,
        )
        print(f"timing rerun written to {out / 'timing.json'}, not compared (noise)")
    timing_path = STORED / "timing.json"
    data = benchtext.load(out / "mutations.json")
    timing = benchtext.load(timing_path)
    before = benchtext.load(STORED / "timing_before_bulk_load.json")
    print(benchtext.headline(data))
    print(benchtext.mutation_table(data))
    print(benchtext.timing_table(timing))
    print(benchtext.machine_line(timing))
    if "--check" not in flags:
        return 0
    problems = []
    stored = (STORED / "mutations.json").read_text(encoding="utf-8")
    if stored != (out / "mutations.json").read_text(encoding="utf-8"):
        problems.append("benchmarks/results/mutations.json differs from this run")
    doc = (ROOT / "docs" / "benchmark.md").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    wanted = [
        (doc, "docs/benchmark.md", benchtext.mutation_table(data)),
        (doc, "docs/benchmark.md", benchtext.timing_table(timing)),
        (doc, "docs/benchmark.md", benchtext.machine_line(timing)),
        (doc, "docs/benchmark.md", benchtext.headline(data)),
        (readme, "README.md", benchtext.headline(data)),
    ]
    for part in benchtext.prose_parts(data, timing, before):
        wanted.append((doc, "docs/benchmark.md", part))
    problems += benchtext.prose_problems(data, timing)
    for text, name, part in wanted:
        if part not in text:
            problems.append(f"{name} does not contain: {part.splitlines()[0]}")
    for line in problems:
        print(line)
    print("check: FAIL" if problems else "check: PASS")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(guarded(lambda: main(sys.argv)))
