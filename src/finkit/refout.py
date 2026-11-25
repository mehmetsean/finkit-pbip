"""Reference files."""

from datetime import date
from pathlib import Path

from finkit.aging import BUCKETS, Aging
from finkit.build import Table, write_tables
from finkit.colmap import load_column_map
from finkit.identities import Result
from finkit.io import load_bridge, load_inputs, load_layout, load_statement_map
from finkit.layout import Edge, LayoutLine, build_layout
from finkit.model import Inputs, MapRow
from finkit.reference import Reference, reference
from finkit.sqlref import sql_reference_tables
from finkit.statements import check_map

ENGINES = ("python", "sql")

REFERENCE_FILES = (
    "statements.csv",
    "cash_flow.csv",
    "aging_ar.csv",
    "aging_ap.csv",
    "budget_vs_actual.csv",
    "identities.csv",
    "as_of.csv",
)


def _statement_rows(ref: Reference) -> list[tuple[str, ...]]:
    lines = sorted(
        ref.layout.lines, key=lambda x: (x.statement != "PL", x.order, x.line_id)
    )
    return [
        (x.statement, x.line_id, x.label, p, str(ref.amounts[x.line_id][p]))
        for x in lines
        for p in ref.periods
    ]


def _aging_table(aging: Aging) -> Table:
    header = (
        "scope",
        "party_id",
        *(f"{b.lower()}_cents" for b in BUCKETS),
        "total_cents",
    )
    rows = []
    for party in sorted(aging.by_party):
        buckets = aging.by_party[party]
        cells = [str(buckets[b]) for b in BUCKETS]
        rows.append(("PARTY", party, *cells, str(sum(buckets.values()))))
    cells = [str(aging.total[b]) for b in BUCKETS]
    rows.append(("TOTAL", "", *cells, str(sum(aging.total.values()))))
    return header, rows


def reference_tables(ref: Reference) -> dict[str, Table]:
    return {
        "statements.csv": (
            ("statement", "line_id", "label", "period", "amount_cents"),
            _statement_rows(ref),
        ),
        "cash_flow.csv": (
            (
                "period",
                "net_income_cents",
                "non_cash_cents",
                "operating_wc_cents",
                "investing_cents",
                "financing_cents",
                "net_change_cents",
            ),
            [
                (
                    r.period,
                    str(r.net_income),
                    str(r.non_cash),
                    str(r.operating_wc),
                    str(r.investing),
                    str(r.financing),
                    str(r.net_change),
                )
                for r in ref.cash_flow
            ],
        ),
        "aging_ar.csv": _aging_table(ref.aging_ar),
        "aging_ap.csv": _aging_table(ref.aging_ap),
        "budget_vs_actual.csv": (
            (
                "period",
                "line_id",
                "label",
                "actual_cents",
                "budget_cents",
                "variance_cents",
                "variance_bp",
            ),
            [
                (
                    r.period,
                    r.line_id,
                    r.label,
                    str(r.actual_cents),
                    str(r.budget_cents),
                    str(r.variance_cents),
                    "" if r.variance_bp is None else str(r.variance_bp),
                )
                for r in ref.budget
            ],
        ),
        "identities.csv": (
            ("name", "status", "detail"),
            [(r.name, r.status, r.detail) for r in ref.identities],
        ),
        "as_of.csv": (
            ("as_of", "last_posting_date"),
            [(ref.as_of.isoformat(), ref.last_posting)],
        ),
    }


def _run_sql(
    inputs: Inputs,
    map_rows: tuple[MapRow, ...],
    lines: tuple[LayoutLine, ...],
    edges: tuple[Edge, ...],
    as_of: date | None,
    out: Path,
    force: bool,
) -> tuple[Result, ...]:
    check_map(inputs, map_rows)
    layout = build_layout(lines, edges, map_rows)
    tables = sql_reference_tables(inputs, map_rows, layout, as_of)
    write_tables(out, tables, force, REFERENCE_FILES)
    return tuple(
        Result(name, status != "FAIL", detail, status == "SKIP")
        for name, status, detail in tables["identities.csv"][1]
    )


def run_reference(
    source: Path,
    map_path: Path,
    layout_path: Path,
    bridge_path: Path,
    out: Path,
    column_map_path: Path | None = None,
    as_of: date | None = None,
    force: bool = False,
    engine: str = "python",
) -> tuple[Result, ...]:
    column_map = load_column_map(column_map_path) if column_map_path else None
    inputs = load_inputs(source, column_map)
    map_rows = load_statement_map(map_path)
    lines = load_layout(layout_path)
    edges = load_bridge(bridge_path)
    if engine == "sql":
        return _run_sql(inputs, map_rows, lines, edges, as_of, out, force)
    ref = reference(inputs, map_rows, lines, edges, as_of)
    write_tables(out, reference_tables(ref), force, REFERENCE_FILES)
    return ref.identities
