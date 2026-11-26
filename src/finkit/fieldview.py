"""Field choices."""

from dataclasses import dataclass

from finkit.compare import Files, expected_values
from finkit.fieldparam import parse_rows
from finkit.tmdlread import (
    Model,
    check_field_parameters,
    check_unique,
    fold,
    is_field,
)

STORED = "stored in the reference output"
DERIVED = "derived from the reference output"
NONE = "the Python reference has no value for this measure"
DERIVED_MEASURES = ("YTD", "Prior Year", "Balance Check", "Cash Tie Check")


@dataclass(frozen=True)
class Choice:
    label: str
    table: str
    measure: str
    source: str
    series: dict[tuple[str, str], int | None] | None


def _cut(text: str) -> str:
    return ascii(text[:80])


def choose(
    model: Model, parameter: str, label: str, files: Files, start_month: int = 1
) -> Choice:
    check_unique(model)
    check_field_parameters(model)
    if not 1 <= start_month <= 12:
        raise ValueError("fiscal start month must be from 1 to 12")
    found = [t for t in model.tables if t.name == parameter and is_field(t)]
    if not found:
        raise ValueError(
            f"table {_cut(parameter)} is not a field parameter in the model"
        )
    rows = parse_rows(found[0].partitions[0].source)
    chosen = [r for r in rows if r.label == label]
    if not chosen:
        raise ValueError(f"label {_cut(label)} is not in {_cut(parameter)}")
    table, measure = next(
        (t.name, m.name)
        for t in model.tables
        for m in t.measures
        if fold(m.name) == fold(chosen[0].measure)
    )
    values = expected_values(files, start_month).get(measure)
    if values is None:
        return Choice(label, table, measure, NONE, None)
    source = DERIVED if measure in DERIVED_MEASURES else STORED
    series = {(key, period): value for (_, key, period), value in values.items()}
    return Choice(label, table, measure, source, series)
