"""Browser check."""

import json
import tempfile
from pathlib import Path

from finkit.colmap import parse_column_map
from finkit.io import load_bridge, load_inputs, load_layout, load_statement_map
from finkit.readfile import cut
from finkit.reference import reference
from finkit.tables import TABLES

MAX_TEXT = 40_000_000


def _empty(error: str) -> dict[str, object]:
    return {
        "ok": False,
        "error": error,
        "statements": [],
        "cash_flow": [],
        "identities": [],
        "failed": 0,
        "as_of": "",
    }


def _run(
    files: dict[str, str],
    column_map: str,
    map_text: str,
    layout_text: str,
    bridge_text: str,
) -> dict[str, object]:
    for name in files:
        if name not in TABLES:
            return _empty(f"unknown table name {ascii(cut(name))}")
    cmap = None
    if column_map.strip():
        try:
            cmap = parse_column_map(column_map, "column map")
        except ValueError as e:
            return _empty(str(e))
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for name, text in files.items():
            (folder / f"{name}.csv").write_text(text, encoding="utf-8", newline="")
        for name, text in (
            ("map.csv", map_text),
            ("layout.csv", layout_text),
            ("bridge.csv", bridge_text),
        ):
            (folder / name).write_text(text, encoding="utf-8", newline="")
        inputs = load_inputs(folder, cmap)
        map_rows = load_statement_map(folder / "map.csv")
        lines = load_layout(folder / "layout.csv")
        edges = load_bridge(folder / "bridge.csv")
    ref = reference(inputs, map_rows, lines, edges)
    ordered = sorted(
        ref.layout.lines, key=lambda x: (x.statement != "PL", x.order, x.line_id)
    )
    statements = [
        [x.statement, x.line_id, x.label, p, str(ref.amounts[x.line_id][p])]
        for x in ordered
        for p in ref.periods
    ]
    return {
        "ok": True,
        "error": "",
        "statements": statements,
        "cash_flow": [[r.period, str(r.net_change)] for r in ref.cash_flow],
        "identities": [[r.name, r.status, r.detail] for r in ref.identities],
        "failed": sum(1 for r in ref.identities if r.status == "FAIL"),
        "as_of": ref.as_of.isoformat(),
    }


def run_local(
    files: dict[str, str],
    column_map: str,
    map_text: str,
    layout_text: str,
    bridge_text: str,
) -> str:
    if sum(len(t) for t in files.values()) > MAX_TEXT:
        return json.dumps(_empty(f"the files are larger than {MAX_TEXT} characters"))
    try:
        result = _run(files, column_map, map_text, layout_text, bridge_text)
    except UnicodeEncodeError:
        result = _empty("text is not valid UTF-8")
    except (ValueError, OSError) as e:
        result = _empty(cut(str(e), 400))
    return json.dumps(result)


def run_json(payload: str) -> str:
    try:
        data = json.loads(payload)
    except ValueError:
        return json.dumps(_empty("the request is not valid JSON"))
    if not isinstance(data, dict):
        return json.dumps(_empty("the request is not an object"))
    files = data.get("files")
    column_map = data.get("column_map")
    map_text = data.get("map")
    layout_text = data.get("layout")
    bridge_text = data.get("bridge")
    if (
        not isinstance(files, dict)
        or not all(isinstance(k, str) and isinstance(v, str) for k, v in files.items())
        or not isinstance(column_map, str)
        or not isinstance(map_text, str)
        or not isinstance(layout_text, str)
        or not isinstance(bridge_text, str)
    ):
        return json.dumps(_empty("the request has the wrong shape"))
    return run_local(files, column_map, map_text, layout_text, bridge_text)
