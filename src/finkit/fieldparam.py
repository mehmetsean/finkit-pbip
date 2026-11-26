"""Field rows."""

import re
from dataclasses import dataclass

MAX_ROWS = 50
MAX_LABEL = 60
MAX_LINE = 400
NOTE = "The field parameter was not run on an engine"
METADATA = ("{", '  "version": 3,', '  "kind": 2', "}")
ROW_RE = re.compile(
    r"    \(\"([A-Za-z][A-Za-z0-9]*(?: [A-Za-z0-9]+)*)\", "
    r"NAMEOF\('((?:(?![\[\]'|])[ -~])+)'\[((?:(?![\[\]'\"|])[ -~])+)\]\), "
    r"(0|[1-9][0-9]{0,2})\)(,?)"
)


def _cut(text: str, limit: int = 80) -> str:
    return text if len(text) <= limit else text[: limit - 4] + " ..."


@dataclass(frozen=True)
class FieldRow:
    label: str
    table: str
    measure: str
    order: int


def refuse(message: str) -> ValueError:
    return ValueError(f"{message}. {NOTE}")


def shown_target(table: str, measure: str) -> str:
    return ascii(_cut(f"'{table}'[{measure}]"))


def row_text(row: FieldRow) -> str:
    return f"(\"{row.label}\", NAMEOF('{row.table}'[{row.measure}]), {row.order})"


def _row(line: str, number: int, last: bool) -> FieldRow:
    start = f"field parameter row {number}"
    if len(line) > MAX_LINE:
        raise refuse(f"{start} is longer than {MAX_LINE} characters")
    found = ROW_RE.fullmatch(line)
    if found is None:
        raise refuse(f"{start} is outside the grammar: {ascii(_cut(line))}")
    label, table, measure, order, comma = found.groups()
    if len(label) > MAX_LABEL:
        raise refuse(f"{start}: label longer than {MAX_LABEL} characters")
    if last and comma:
        raise refuse(f"{start} is the last row and cannot end with a comma")
    if not last and not comma:
        raise refuse(f"{start} needs a comma at the end")
    return FieldRow(label, table, measure, int(order))


def parse_rows(text: str) -> tuple[FieldRow, ...]:
    lines = text.split("\n")
    if len(lines) < 2 or lines[0] != "{" or lines[-1] != "}":
        raise refuse("field parameter rows must start with { and end with }")
    body = lines[1:-1]
    if not body:
        raise refuse("field parameter has no rows")
    if len(body) > MAX_ROWS:
        raise refuse(f"field parameter has more than {MAX_ROWS} rows")
    rows: list[FieldRow] = []
    labels: set[str] = set()
    orders: set[int] = set()
    targets: set[tuple[str, str]] = set()
    for number, line in enumerate(body, start=1):
        row = _row(line, number, number == len(body))
        target = (row.table.lower(), row.measure.lower())
        if row.label.lower() in labels:
            raise refuse(f"field parameter label {ascii(row.label)} appears twice")
        if row.order in orders:
            raise refuse(f"field parameter order {row.order} appears twice")
        if target in targets:
            shown = shown_target(row.table, row.measure)
            raise refuse(f"field parameter measure {shown} appears twice")
        labels.add(row.label.lower())
        orders.add(row.order)
        targets.add(target)
        rows.append(row)
    return tuple(rows)
