"""Write the DAX query files."""

from pathlib import Path

from finkit.daxspec import QUERIES, render

ROOT = Path(__file__).resolve().parent.parent
FOLDER = ROOT / "queries"


def write_all() -> None:
    FOLDER.mkdir(exist_ok=True)
    for query in QUERIES:
        path = FOLDER / f"{query.stem}.dax"
        path.write_text(render(query), encoding="utf-8", newline="\n")
        print(f"wrote {path}")


if __name__ == "__main__":
    write_all()
