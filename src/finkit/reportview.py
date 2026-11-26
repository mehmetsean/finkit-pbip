"""Report view."""

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

from finkit.cli import month_argument, path_argument
from finkit.compare import Files, Values, expected_values, load_expected
from finkit.fieldview import series_of
from finkit.notice import DISCLAIMER
from finkit.pbircontract import check_target, report_folder
from finkit.pbirread import (
    NOTE,
    Field,
    Report,
    check_bindings,
    read_pbism,
    read_report,
)
from finkit.pipe import guarded
from finkit.readfile import plain
from finkit.tmdlread import Model, read_model

COLUMN = "a column, the view lists no values for it"
MODEL = Path("model") / "FinKit.SemanticModel"

Series = dict[tuple[str, str], int | None]


@dataclass(frozen=True)
class FieldView:
    role: str
    field: Field
    source: str
    series: Series | None


@dataclass(frozen=True)
class VisualView:
    page: str
    visual: str
    kind: str
    title: str
    fields: tuple[FieldView, ...]


def _field(role: str, field: Field, expected: dict[str, Values]) -> FieldView:
    if field.kind == "column":
        return FieldView(role, field, COLUMN, None)
    source, series = series_of(field.name, expected)
    return FieldView(role, field, source, series)


def view(
    model: Model, report: Report, files: Files, start_month: int = 1
) -> tuple[VisualView, ...]:
    check_bindings(report, model)
    if not 1 <= start_month <= 12:
        raise ValueError("fiscal start month must be from 1 to 12")
    names = {m.name.lower(): m.name for t in model.tables for m in t.measures}
    expected = expected_values(files, start_month)
    found = []
    for page in report.pages:
        for v in page.visuals:
            fields = []
            for role, items in v.roles:
                for item in items:
                    if item.kind == "measure":
                        name = names[item.name.lower()]
                        item = Field(item.kind, item.table, name)
                    fields.append(_field(role, item, expected))
            found.append(VisualView(page.name, v.name, v.kind, v.title, tuple(fields)))
    return tuple(found)


def lines(views: tuple[VisualView, ...]) -> list[str]:
    found = []
    for v in views:
        found.append(f"visual {v.page}.{v.visual} ({v.kind}): {v.title}")
        for f in v.fields:
            name = f"{f.field.table}[{f.field.name}]"
            count = "" if f.series is None else f", {len(f.series)} values"
            found.append(f"  {f.role}: {name}: {f.source}{count}")
            for (key, period), value in sorted((f.series or {}).items()):
                shown = "blank" if value is None else str(value)
                found.append(f"    key {key!a} period {period!a} value {shown}")
    return [plain(x) for x in found]


def main(argv: list[str] | None = None) -> int:
    return guarded(lambda: _main(argv))


def _main(argv: list[str] | None) -> int:
    parser = argparse.ArgumentParser(prog="python -m finkit.reportview")
    parser.add_argument("reference", type=path_argument)
    parser.add_argument("--model", type=path_argument, default=MODEL)
    parser.add_argument("--fiscal-start-month", type=month_argument, default=1)
    args = parser.parse_args(argv)
    try:
        folder = report_folder(args.model)
        if folder is None:
            raise ValueError("the model folder name must end in .SemanticModel")
        report = read_report(folder)
        check_target(report, folder, args.model)
        read_pbism(args.model)
        found = view(
            read_model(args.model / "definition"),
            report,
            load_expected(args.reference),
            args.fiscal_start_month,
        )
    except ValueError as e:
        print(plain(f"Error: {e}"), file=sys.stderr)
        return 1
    for line in lines(found):
        print(line)
    print(
        "The values are each measure's whole series from the reference output, not "
        f"filtered the way a visual filters. {NOTE}"
    )
    print(DISCLAIMER)
    return 0


if __name__ == "__main__":
    sys.exit(main())
