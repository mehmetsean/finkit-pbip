"""Cardinality numbers."""

import sys
import tempfile
from pathlib import Path

from synthbiz.generate import Params, generate
from synthbiz.io import write_dataset

from finkit.build import build_tables, extra_tables, write_sample_notice
from finkit.cardinality import Tables, add_computed, column_table, relationship_table
from finkit.io import load_bridge, load_inputs, load_layout, load_statement_map
from finkit.notice import SAMPLE_TEXT
from finkit.pipe import guarded
from finkit.readfile import plain, reason
from finkit.tmdlread import read_model

ROOT = Path(__file__).resolve().parent.parent
DOC = ROOT / "docs" / "performance.md"
USAGE = "usage: python scripts/reproduce_performance.py OUT_DIR [--check]"


def build(source: Path) -> Tables:
    mapping = ROOT / "mapping"
    inputs = load_inputs(source)
    rows = load_statement_map(mapping / "statement_map.csv")
    tables = build_tables(inputs, rows)
    lines = load_layout(mapping / "layout.csv")
    edges = load_bridge(mapping / "bridge.csv")
    tables.update(extra_tables(inputs, rows, lines, edges))
    return add_computed(tables)


def main(argv: list[str]) -> int:
    args = [a for a in argv[1:] if not a.startswith("--")]
    flags = {a for a in argv[1:] if a.startswith("--")}
    if len(args) != 1 or not flags <= {"--check"}:
        print(USAGE, file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory() as folder:
        write_dataset(
            generate(Params(seed=42, months=12, budget_and_cash_flow=True)),
            Path(folder),
        )
        tables = build(Path(folder))
    model = read_model(ROOT / "model" / "FinKit.SemanticModel" / "definition")
    parts = [column_table(model, tables), relationship_table(model, tables)]
    text = "\n".join(parts)
    out = Path(args[0])
    try:
        out.mkdir(parents=True, exist_ok=True)
        write_sample_notice(out)
        full = f"{text}\n{SAMPLE_TEXT}"
        (out / "cardinality.md").write_text(full, encoding="utf-8")
    except (OSError, ValueError) as e:
        print(f"Error: cannot write to {plain(args[0])}: {reason(e)}", file=sys.stderr)
        return 1
    print(full, end="")
    if "--check" not in flags:
        return 0
    doc = DOC.read_text(encoding="utf-8")
    missing = [p.splitlines()[0] for p in parts if f"\n\n{p}\n" not in doc]
    for header in missing:
        print(f"docs/performance.md does not hold this table: {header}")
    print("check: FAIL" if missing else "check: PASS")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(guarded(lambda: main(sys.argv)))
