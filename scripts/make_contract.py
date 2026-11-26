"""Contract files."""

from pathlib import Path

from finkit.contract import contract_texts
from finkit.readfile import refuse_link
from finkit.tmdlread import read_model

ROOT = Path(__file__).resolve().parent.parent
DEFINITION = ROOT / "model" / "FinKit.SemanticModel" / "definition"
FOLDER = ROOT / "contract"


def texts() -> dict[str, str]:
    return contract_texts(read_model(DEFINITION))


def write_all() -> None:
    made = texts()
    refuse_link(FOLDER)
    FOLDER.mkdir(exist_ok=True)
    for name in made:
        refuse_link(FOLDER / name)
    for name, text in made.items():
        (FOLDER / name).write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {FOLDER / name}")


if __name__ == "__main__":
    write_all()
