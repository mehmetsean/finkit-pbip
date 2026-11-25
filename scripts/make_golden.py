"""Write the golden reference files for the synthbiz seeds."""

import csv
import json
import tempfile
from pathlib import Path

from synthbiz.generate import Params, generate
from synthbiz.io import write_dataset

from finkit.cli import main
from finkit.refout import REFERENCE_FILES

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "tests" / "golden"
MAPPING = ROOT / "mapping"
SEEDS = (42, 101, 102)
MONTHS = 12


def read_rows(path: Path) -> tuple[list[str], list[list[str]]]:
    with path.open(newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    return rows[0], rows[1:]


def run_seed(seed: int, work: Path, engine: str) -> dict[str, object]:
    source = work / "source"
    source.mkdir()
    write_dataset(
        generate(Params(seed=seed, months=MONTHS, budget_and_cash_flow=True)), source
    )
    out = work / "out"
    code = main(
        [
            "reference",
            str(source),
            "--map",
            str(MAPPING / "statement_map.csv"),
            "--layout",
            str(MAPPING / "layout.csv"),
            "--bridge",
            str(MAPPING / "bridge.csv"),
            "--out",
            str(out),
            "--engine",
            engine,
        ]
    )
    if code != 0:
        raise SystemExit(f"seed {seed}: the reference returned {code}")
    files = {}
    for name in REFERENCE_FILES:
        header, rows = read_rows(out / name)
        files[name] = {"header": header, "rows": rows}
    return {"seed": seed, "months": MONTHS, "files": files}


def to_text(data: dict[str, object]) -> str:
    files = data["files"]
    assert isinstance(files, dict)
    parts = []
    for name, table in files.items():
        rows = ",\n".join("    " + json.dumps(r) for r in table["rows"])
        header = json.dumps(table["header"])
        parts.append(
            f'  {json.dumps(name)}: {{\n   "header": {header},\n'
            f'   "rows": [\n{rows}\n   ]}}'
        )
    head = f'{{\n "seed": {data["seed"]},\n "months": {data["months"]},\n "files": {{\n'
    return head + ",\n".join(parts) + "\n }\n}\n"


def golden_path(seed: int) -> Path:
    return GOLDEN / f"seed-{seed}.json"


def write_all() -> None:
    GOLDEN.mkdir(exist_ok=True)
    for seed in SEEDS:
        with tempfile.TemporaryDirectory() as folder:
            data = run_seed(seed, Path(folder), "python")
        golden_path(seed).write_text(to_text(data), encoding="utf-8")
        print(f"wrote {golden_path(seed)}")


if __name__ == "__main__":
    write_all()
