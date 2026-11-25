"""Notice files."""

from pathlib import Path

from finkit.notice import NAME, SAMPLE_TEXT, TEXT

ROOT = Path(__file__).resolve().parent.parent
FOLDERS = {
    "model/FinKit.SemanticModel": TEXT,
    "contract": TEXT,
    "queries": TEXT,
    "mapping": SAMPLE_TEXT,
    "tests/golden": SAMPLE_TEXT,
    "benchmarks/results": SAMPLE_TEXT,
}


def write_all() -> None:
    for folder, text in FOLDERS.items():
        path = ROOT / folder / NAME
        path.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {path}")


if __name__ == "__main__":
    write_all()
