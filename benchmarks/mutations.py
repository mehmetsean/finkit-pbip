"""Mutation run."""

import sys
import tempfile
from pathlib import Path

from synthbiz.generate import Params, generate
from synthbiz.io import write_dataset

from finkit.mutants import Outcome, catalogue, results_text, run_mutant
from finkit.pipe import guarded
from finkit.readfile import cut

ROOT = Path(__file__).resolve().parent.parent
SEED = 42
MONTHS = 12


def run_all(work: Path) -> list[Outcome]:
    source = work / "source"
    source.mkdir()
    write_dataset(
        generate(Params(seed=SEED, months=MONTHS, budget_and_cash_flow=True)), source
    )
    return [
        run_mutant(
            m,
            ROOT / "model" / "FinKit.SemanticModel",
            ROOT / "mapping",
            ROOT / "contract",
            source,
            ROOT / "tests" / "golden" / f"seed-{SEED}.json",
            work,
        )
        for m in catalogue()
    ]


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python benchmarks/mutations.py OUT.json", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory() as folder:
        outcomes = run_all(Path(folder))
    for o in outcomes:
        print(f"{o.mutant_id}: {o.layer or 'NOT CAUGHT'}: {cut(o.detail, 90)}")
    Path(argv[1]).write_text(results_text(outcomes), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(guarded(lambda: main(sys.argv)))
