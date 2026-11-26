"""Contract files."""

from pathlib import Path

from finkit.contract import contract_texts
from finkit.pbircontract import REPORT_FILE, report_text
from finkit.pbirread import check_bindings, read_report
from finkit.readfile import refuse_link
from finkit.tmdlread import read_model

ROOT = Path(__file__).resolve().parent.parent
DEFINITION = ROOT / "model" / "FinKit.SemanticModel" / "definition"
REPORT = ROOT / "model" / "FinKit.Report"
FOLDER = ROOT / "contract"


def texts() -> dict[str, str]:
    model = read_model(DEFINITION)
    report = read_report(REPORT)
    check_bindings(report, model)
    return {**contract_texts(model), REPORT_FILE: report_text(report)}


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
