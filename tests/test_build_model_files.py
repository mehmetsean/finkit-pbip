import csv
import re
from datetime import date
from pathlib import Path

import pytest

from finkit.build import EXTRA_FILE_NAMES, FILE_NAMES, build_data, extra_tables
from finkit.cli import main
from finkit.io import load_inputs, load_statement_map
from helpers import LAYOUT_EDGES, LAYOUT_LINES, MAP, write_source

LAYOUT = """line_id,statement,label,order
REVENUE,PL,Revenue,20
RENT,PL,Rent,10
NET_INCOME,PL,Net income,30
CASH,BS,Cash,10
AR,BS,Receivables,20
TOTAL_ASSETS,BS,Total assets,30
AP,BS,Payables,40
CURRENT_EARNINGS,BS,Current earnings,50
TOTAL_LE,BS,Total liabilities and equity,60
"""

BRIDGE = """parent_id,child_id,sign
TOTAL_LE,CURRENT_EARNINGS,1
NET_INCOME,RENT,-1
NET_INCOME,REVENUE,1
TOTAL_ASSETS,CASH,1
TOTAL_ASSETS,AR,1
CURRENT_EARNINGS,NET_INCOME,1
TOTAL_LE,AP,1
"""


def setup(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    source = write_source(tmp_path / "src")
    map_path = tmp_path / "map.csv"
    map_path.write_text(MAP, encoding="utf-8", newline="")
    layout = tmp_path / "layout.csv"
    layout.write_text(LAYOUT, encoding="utf-8", newline="")
    bridge = tmp_path / "bridge.csv"
    bridge.write_text(BRIDGE, encoding="utf-8", newline="")
    return source, map_path, layout, bridge


def read(path: Path) -> list[list[str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.reader(f))


def test_eleven_files_with_layout_and_bridge(tmp_path: Path) -> None:
    source, map_path, layout, bridge = setup(tmp_path)
    out = tmp_path / "out"
    counts = build_data(source, map_path, out, layout_path=layout, bridge_path=bridge)
    assert counts["DimDate.csv"] == 365
    assert counts["DimStatementLine.csv"] == 9
    assert counts["BridgeStatementLine.csv"] == 7
    assert counts["BridgeLeaf.csv"] == 14
    assert counts["FactGL.csv"] == 12
    assert sorted(p.name for p in out.iterdir()) == sorted(
        [*FILE_NAMES, *EXTRA_FILE_NAMES, "NOTICE.txt"]
    )


def test_statement_line_and_bridge_files(tmp_path: Path) -> None:
    source, map_path, layout, bridge = setup(tmp_path)
    out = tmp_path / "out"
    build_data(source, map_path, out, layout_path=layout, bridge_path=bridge)
    lines = read(out / "DimStatementLine.csv")
    assert lines[0] == ["line_id", "statement", "label", "sort_order"]
    assert lines[1] == ["AP", "BS", "Payables", "40"]
    assert ["RENT", "PL", "Rent", "10"] in lines
    edges = read(out / "BridgeStatementLine.csv")
    assert edges[0] == ["parent_id", "child_id", "sign"]
    assert edges[1:4] == [
        ["CURRENT_EARNINGS", "NET_INCOME", "1"],
        ["NET_INCOME", "RENT", "-1"],
        ["NET_INCOME", "REVENUE", "1"],
    ]
    leaves = read(out / "BridgeLeaf.csv")
    assert leaves[0] == ["line_id", "leaf_id", "factor"]
    assert ["CURRENT_EARNINGS", "RENT", "-1"] in leaves
    assert ["CURRENT_EARNINGS", "REVENUE", "1"] in leaves
    assert ["RENT", "RENT", "1"] in leaves


def test_date_file_spans_whole_years_of_all_dates(tmp_path: Path) -> None:
    source, map_path, layout, bridge = setup(tmp_path)
    out = tmp_path / "out"
    build_data(
        source,
        map_path,
        out,
        as_of=date(2026, 3, 1),
        layout_path=layout,
        bridge_path=bridge,
    )
    rows = read(out / "DimDate.csv")
    assert rows[0] == ["date", "year", "quarter", "month", "month_name", "period"]
    assert rows[1][0] == "2025-01-01"
    assert rows[-1][0] == "2026-12-31"
    assert len(rows) - 1 == 365 + 365


def test_date_table_covers_every_date_in_the_data(tmp_path: Path) -> None:
    inputs = load_inputs(write_source(tmp_path / "src"))
    rows = load_statement_map(_write(tmp_path / "m.csv", MAP))
    tables = extra_tables(inputs, rows, LAYOUT_LINES, LAYOUT_EDGES)
    days = {r[0] for r in tables["DimDate.csv"][1]}
    wanted = {x.posting_date.isoformat() for x in inputs.journal_lines}
    wanted |= {b.period + "-01" for b in inputs.budget_lines}
    for inv in inputs.ar_invoices + inputs.ap_invoices:
        wanted |= {inv.invoice_date.isoformat(), inv.due_date.isoformat()}
    assert len(wanted) >= 10
    assert wanted <= days


def test_dates_reach_into_later_years(tmp_path: Path) -> None:
    ar = (
        "invoice_id,customer_id,invoice_date,due_date,amount_cents\n"
        "INV-1,C-1,2025-12-20,2027-01-15,100\n"
    )
    source = write_source(tmp_path / "src", ar_invoices=ar, ar_receipts=_header_only())
    inputs = load_inputs(source)
    rows = load_statement_map(_write(tmp_path / "m.csv", MAP))
    tables = extra_tables(inputs, rows, LAYOUT_LINES, LAYOUT_EDGES)
    assert tables["DimDate.csv"][1][-1][0] == "2027-12-31"


def _header_only() -> str:
    return "receipt_id,customer_id,invoice_id,receipt_date,amount_cents\n"


def _write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8", newline="")
    return path


def test_without_layout_the_seven_files_stay(tmp_path: Path) -> None:
    source, map_path, _, _ = setup(tmp_path)
    out = tmp_path / "out"
    counts = build_data(source, map_path, out)
    assert list(counts) == list(FILE_NAMES)
    assert sorted(p.name for p in out.iterdir()) == sorted([*FILE_NAMES, "NOTICE.txt"])


def test_layout_without_bridge_is_refused(tmp_path: Path) -> None:
    source, map_path, layout, bridge = setup(tmp_path)
    message = "give both the layout file and the bridge file, or neither"
    with pytest.raises(ValueError, match="^" + re.escape(message) + "$"):
        build_data(source, map_path, tmp_path / "o1", layout_path=layout)
    with pytest.raises(ValueError, match="^" + re.escape(message) + "$"):
        build_data(source, map_path, tmp_path / "o2", bridge_path=bridge)
    assert not (tmp_path / "o1").exists()


def test_bad_layout_is_refused_before_writing(tmp_path: Path) -> None:
    source, map_path, layout, bridge = setup(tmp_path)
    bad = _write(tmp_path / "bad.csv", LAYOUT.replace("AR,BS", "AX,BS"))
    message = "layout: edge 'TOTAL_ASSETS' -> 'AR': unknown line 'AR'"
    with pytest.raises(ValueError, match="^" + re.escape(message) + "$"):
        build_data(
            source, map_path, tmp_path / "out", layout_path=bad, bridge_path=bridge
        )
    assert not (tmp_path / "out").exists()


def test_force_replaces_only_model_names(tmp_path: Path) -> None:
    source, map_path, layout, bridge = setup(tmp_path)
    out = tmp_path / "out"
    build_data(source, map_path, out, layout_path=layout, bridge_path=bridge)
    (out / "notes.txt").write_text("keep", encoding="utf-8")
    (out / "DimDate.csv").write_text("old", encoding="utf-8")
    build_data(
        source, map_path, out, force=True, layout_path=layout, bridge_path=bridge
    )
    assert (out / "notes.txt").read_text(encoding="utf-8") == "keep"
    assert (out / "DimDate.csv").read_text(encoding="utf-8").startswith("date,year")


def test_cli_writes_eleven_files(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source, map_path, layout, bridge = setup(tmp_path)
    out = tmp_path / "out"
    args = ["build-data", str(source), "--map", str(map_path), "--out", str(out)]
    args += ["--layout", str(layout), "--bridge", str(bridge)]
    assert main(args) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[-2] == f"build-data: wrote 12 files to {out}"
    assert lines[-1].startswith("Decision support only. Not legal, tax,")
    assert sum(x.startswith("Decision support only") for x in lines) == 1
    assert "DimDate.csv: 365 rows" in lines


def test_cli_layout_alone_is_an_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source, map_path, layout, _ = setup(tmp_path)
    args = ["build-data", str(source), "--map", str(map_path), "--out", "o"]
    assert main([*args, "--layout", str(layout)]) == 1
    err = capsys.readouterr().err
    assert err == "Error: give both the layout file and the bridge file, or neither\n"


def test_empty_journal_builds_with_layout_and_bridge(tmp_path: Path) -> None:
    source, map_path, layout, bridge = setup(tmp_path)
    header = (source / "journal_lines.csv").read_text(encoding="utf-8").splitlines()[0]
    (source / "journal_lines.csv").write_text(header + "\n", encoding="utf-8")
    out = tmp_path / "out"
    kept = {"layout_path": layout, "bridge_path": bridge}
    message = "no journal lines: give an as-of date"
    with pytest.raises(ValueError, match="^" + re.escape(message) + "$"):
        build_data(source, map_path, out, **kept)
    assert not out.exists()
    counts = build_data(source, map_path, out, as_of=date(2030, 6, 1), **kept)
    assert counts["FactGL.csv"] == 0
    assert counts["DimStatementLine.csv"] == 9
    rows = read(out / "DimDate.csv")
    assert rows[1][0] == "2025-01-01" and rows[-1][0] == "2030-12-31"
