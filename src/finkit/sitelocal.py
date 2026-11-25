"""The local check page and its Python bundle."""

from pathlib import Path

from finkit.sitefmt import esc
from finkit.tables import REQUIRED, TABLES

PYODIDE_VERSION = "0.29.5"
PYODIDE_URL = f"https://cdn.jsdelivr.net/pyodide/v{PYODIDE_VERSION}/full/pyodide.js"
PYODIDE_SRI = "sha384-VR47TfKeAmT7vMej7bwOVg0tHTQLLGMSIpsXtFMCZG5OpKZSIXoSLtGY//qHcxc6"

MODULES = (
    "__init__",
    "model",
    "layout",
    "statements",
    "cashflow",
    "aging",
    "budget",
    "identities",
    "reference",
    "io",
    "readfile",
    "colmap",
    "jsonread",
    "tables",
    "localcheck",
)
DEFAULTS = {
    "map": "statement_map.csv",
    "layout": "layout.csv",
    "bridge": "bridge.csv",
}
SOURCE = Path(__file__).resolve().parent


def local_bundle(root: Path) -> dict[str, object]:
    modules = {
        f"finkit/{name}.py": (SOURCE / f"{name}.py").read_text(encoding="utf-8")
        for name in MODULES
    }
    defaults = {
        key: (root / "mapping" / file).read_text(encoding="utf-8")
        for key, file in DEFAULTS.items()
    }
    tables = {
        name: {"required": name in REQUIRED, "columns": [c for c, _ in spec]}
        for name, spec in TABLES.items()
    }
    return {"modules": modules, "defaults": defaults, "tables": tables}


def _file_row(name: str) -> str:
    need = "required" if name in REQUIRED else "optional"
    return (
        f'<div class="field">\n<label for="file-{name}">'
        f"{esc(name)}.csv ({need})</label>\n"
        f'<input type="file" id="file-{name}" data-table="{name}" '
        'accept=".csv,text/csv">\n'
        f'<div class="mapper" id="mapper-{name}" hidden></div>\n</div>'
    )


def local_body() -> str:
    rows = "\n".join(_file_row(name) for name in TABLES)
    return f"""<h1>Check your ledger</h1>
<p><strong>Your files stay in this browser tab.</strong> The page reads them and
hands them to a Python runtime (Pyodide) that runs inside the tab. Nothing is
uploaded and no server sees your data. The only request to another site is the download
of the Python runtime from cdn.jsdelivr.net (Pyodide {PYODIDE_VERSION}), and it
starts only when you press the first button. The rest of this site works without
it.</p>
<noscript><p>This page needs JavaScript. The other pages do not.</p></noscript>
<div id="local-app" data-pyodide-url="{esc(PYODIDE_URL)}"
data-pyodide-sri="{esc(PYODIDE_SRI)}" data-pyodide-version="{PYODIDE_VERSION}">
<h2>1. Load the Python runtime</h2>
<p>This runs the same pure Python reference as <code>finkit reference</code>:
the statements, cash flow, aging and the accounting identities, plus the map
checks. It does not run the DuckDB engine or any DAX.</p>
<p><button type="button" id="load-runtime">Load the Python runtime</button></p>
<p id="status" role="status">The runtime is not loaded.</p>
<h2>2. Choose your CSV files</h2>
<p>Each file is named after a table in docs/mapping.md. Files over 20 MB are refused
here. If your column names differ, pick the matching column in the list under the
file.</p>
<form id="local-form" autocomplete="off" novalidate>
{rows}
<h2>3. Account map</h2>
<p><label><input type="checkbox" id="use-default" checked> Use the shipped map,
layout and bridge (the synthbiz chart of accounts)</label></p>
<div id="own-map" hidden>
<div class="field"><label for="file-map">Statement map CSV</label>
<input type="file" id="file-map" accept=".csv,text/csv"></div>
<div class="field"><label for="file-layout">Layout CSV</label>
<input type="file" id="file-layout" accept=".csv,text/csv"></div>
<div class="field"><label for="file-bridge">Bridge CSV</label>
<input type="file" id="file-bridge" accept=".csv,text/csv"></div>
</div>
<h2>4. Run</h2>
<p><button type="submit" id="run-check" disabled>Run the check</button></p>
</form>
<section id="result" aria-live="polite" aria-label="Result"></section>
</div>"""
