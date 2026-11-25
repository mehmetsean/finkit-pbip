"""Contract files."""

from pathlib import Path

from finkit.contract import (
    MODEL_FILE,
    SNAPSHOT_FILE,
    contract_of,
    filter_snapshot_of,
    snapshot_of,
    to_text,
)
from finkit.tmdlread import read_model

ROOT = Path(__file__).resolve().parent.parent
DEFINITION = ROOT / "model" / "FinKit.SemanticModel" / "definition"
FOLDER = ROOT / "contract"


def texts() -> dict[str, str]:
    model = read_model(DEFINITION)
    return {
        MODEL_FILE: to_text(contract_of(model)),
        SNAPSHOT_FILE: to_text(
            {
                "measures": snapshot_of(model),
                "role_filters": filter_snapshot_of(model),
            }
        ),
    }


def write_all() -> None:
    FOLDER.mkdir(exist_ok=True)
    for name, text in texts().items():
        (FOLDER / name).write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {FOLDER / name}")


if __name__ == "__main__":
    write_all()
