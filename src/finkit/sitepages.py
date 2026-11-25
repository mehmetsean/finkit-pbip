"""Page bodies for the static site."""

from finkit.sitedata import Grid, SiteData
from finkit.siteentries import ENTRIES, PYTHON, python_source
from finkit.sitefmt import esc, number, table
from finkit.sitesvg import relationship_svg

NAV = (
    ("index.html", "Overview"),
    ("pl.html", "Profit and loss"),
    ("balance-sheet.html", "Balance sheet"),
    ("cash-flow.html", "Cash flow"),
    ("aging.html", "Aging"),
    ("budget.html", "Budget against actual"),
    ("measures.html", "Measures"),
    ("model.html", "Model"),
    ("local.html", "Check your ledger"),
)

CASH_HEADS = (
    "Net income",
    "Non-cash items",
    "Operating working capital",
    "Investing",
    "Financing",
    "Net change",
)
AGING_HEADS = ("Current", "1 to 30", "31 to 60", "61 to 90", "Over 90", "Total")
SOURCE_LINE = (
    "<p>Each number links to its measure, the DAX text, the Python reference and "
    'the identity checks in <a href="measures.html">Measures</a>.</p>'
)


def _as_of(data: SiteData) -> str:
    return data.files["as_of.csv"].rows[0][0]


def index_page(data: SiteData) -> str:
    identities = data.files["identities.csv"].rows
    passed = sum(1 for r in identities if r[1] == "PASS")
    return f"""<h1>finkit-pbip</h1>
<p>A finance semantic model written as TMDL text, with a Python reference and
checks. This site shows the reference output for one synthetic ledger (seed
{data.seed}, {data.months} months, as of {esc(_as_of(data))}).</p>
<h2>Pages</h2>
<ul>
<li><a href="pl.html">Profit and loss</a> and <a href="balance-sheet.html">balance
sheet</a> by period.</li>
<li><a href="cash-flow.html">Cash flow</a>, indirect, by period.</li>
<li><a href="aging.html">Aging</a> of open receivables and payables.</li>
<li><a href="budget.html">Budget against actual</a> with variance.</li>
<li><a href="measures.html">Measures</a>: DAX text, Python reference and checks
behind each number.</li>
<li><a href="model.html">Model</a>: tables, relationships and the mutation
benchmark.</li>
<li><a href="local.html">Check your ledger</a>: run the Python reference on your own
CSV files in this browser tab.</li>
</ul>
<h2>What the numbers are</h2>
<p>Every amount is an integer number of cents, shown with two decimals. The
numbers are the output of the Python reference, stored in
tests/golden/seed-{data.seed}.json. The test tests/test_site.py compares every
number on these pages with that file. {passed} of {len(identities)} accounting
identities passed for
this ledger; the list is in <a href="measures.html">Measures</a>.</p>
<h2>Limits</h2>
<p>The DAX was written as text. It has not been run on a DAX engine, so these
pages show the Python reference, not DAX results. Power BI Desktop was not used.
The shipped account map fits the synthbiz chart of accounts only.</p>
<h2>Check it yourself</h2>
<pre tabindex="0">pip install -e ".[dev]"
finkit site --out site
pytest tests/test_site.py</pre>"""


def _periods(grid: Grid) -> list[str]:
    return sorted({r[3] for r in grid.rows})


def statement_page(data: SiteData, statement: str) -> str:
    grid = data.files["statements.csv"]
    rows = [r for r in grid.rows if r[0] == statement]
    periods = _periods(grid)
    order: list[str] = []
    labels: dict[str, str] = {}
    amounts: dict[tuple[str, str], str] = {}
    for _, line_id, label, period, cents in rows:
        if line_id not in labels:
            order.append(line_id)
            labels[line_id] = label
        amounts[(line_id, period)] = cents
    key = statement.lower()
    body_rows = [
        [esc(labels[line])] + [number(amounts[(line, p)], key) for p in periods]
        for line in order
    ]
    name = "Profit and loss" if statement == "PL" else "Balance sheet"
    kind = (
        "Activity in each period, natural sign."
        if statement == "PL"
        else "Balances at the end of each period, cumulative from the first period."
    )
    return (
        f"<h1>{name}</h1>\n<p>{kind} Amounts in dollars from integer cents.</p>\n"
        + SOURCE_LINE
        + "\n"
        + table(f"{name} by period", ["Line", *periods], body_rows, f"{name} table")
    )


def cash_page(data: SiteData) -> str:
    grid = data.files["cash_flow.csv"]
    rows = []
    for row in grid.rows:
        cells = [esc(row[0])]
        for i, cents in enumerate(row[1:]):
            key = "cash-net" if i == 5 else "cash-part"
            cells.append(number(cents, key))
        rows.append(cells)
    return (
        "<h1>Cash flow</h1>\n<p>Indirect method, by period. Net change is the "
        "sum of the five columns before it.</p>\n"
        + SOURCE_LINE
        + "\n"
        + table("Cash flow by period", ["Period", *CASH_HEADS], rows, "Cash flow table")
    )


def _aging_table(data: SiteData, file: str, scope: str, title: str) -> str:
    grid = data.files[file]
    rows = []
    for row in grid.rows:
        who = "Total" if row[0] == "TOTAL" else row[1]
        cells = [esc(who)]
        for i, cents in enumerate(row[2:]):
            key = f"{scope}-total" if i == 5 else f"{scope}-{i}"
            cells.append(number(cents, key))
        rows.append(cells)
    heads = ["Party", *AGING_HEADS]
    return table(title, heads, rows, title)


def aging_page(data: SiteData) -> str:
    return (
        f"<h1>Aging</h1>\n<p>Open amounts by days past due, as of "
        f"{esc(_as_of(data))}, the last posting date.</p>\n"
        + SOURCE_LINE
        + "\n<h2>Receivables by customer</h2>\n"
        + _aging_table(data, "aging_ar.csv", "ar", "Open receivables by customer")
        + "\n<h2>Payables by vendor</h2>\n"
        + _aging_table(data, "aging_ap.csv", "ap", "Open payables by vendor")
    )


def budget_page(data: SiteData) -> str:
    grid = data.files["budget_vs_actual.csv"]
    rows = []
    for period, _, label, actual, budget, variance, bp in grid.rows:
        bp_cell = number(bp, "budget-bp", "data-bp") if bp != "" else "none"
        rows.append(
            [
                esc(f"{period} {label}"),
                number(actual, "budget-actual"),
                number(budget, "budget-budget"),
                number(variance, "budget-variance"),
                bp_cell,
            ]
        )
    return (
        "<h1>Budget against actual</h1>\n<p>Profit and loss lines only. Variance is "
        "actual minus budget. Basis points are 1 percent = 100, shown as none "
        "when the budget is 0.</p>\n"
        + SOURCE_LINE
        + "\n"
        + table(
            "Budget against actual",
            ["Period and line", "Actual", "Budget", "Variance", "Variance (bp)"],
            rows,
            "Budget table",
        )
    )


def _identity_rows(data: SiteData, names: tuple[str, ...], title: str) -> str:
    found = {r[0]: r for r in data.files["identities.csv"].rows}
    rows = []
    for name in names:
        if name not in found:
            raise ValueError(f"identity {ascii(name)} is not in the reference output")
        _, status, detail = found[name]
        rows.append([esc(name), esc(status), esc(detail)])
    return table(
        f"Identity checks for {title}",
        ["Check", "Status", "Detail"],
        rows,
        f"Checks for {title}",
        0,
    )


def _measure_text(data: SiteData, name: str) -> tuple[str, str]:
    for t in data.model.tables:
        for m in t.measures:
            if m.name == name and not m.hidden:
                return m.expression, f"{t.name}, format {m.format_string}"
    raise ValueError(f"measure {ascii(name)} is not a public measure of the model")


def measures_page(data: SiteData) -> str:
    parts = [
        "<h1>Measures</h1>",
        "<p>The measure, the DAX text, the Python function and the identity checks "
        "behind each number on the other pages. The DAX has not been run on an "
        "engine. Check names are the ones printed by "
        "<code>finkit reference</code>.</p>",
    ]
    for entry in ENTRIES:
        parts.append(f'<section id="e-{entry.key}">\n<h2>{esc(entry.title)}</h2>')
        if entry.measure is None:
            parts.append(
                "<p>Measure: none. This number has no DAX measure; the Python "
                "reference is its only source.</p>"
            )
        else:
            dax, where = _measure_text(data, entry.measure)
            parts.append(
                f"<p>Measure: <strong>{esc(entry.measure)}</strong> ({esc(where)}).</p>"
                f'\n<pre tabindex="0"><code>{esc(dax)}</code></pre>'
            )
        func = PYTHON[entry.python]
        parts.append(
            f'<p>Python reference: <a href="#py-{entry.python}">'
            f"{esc(func[0])}.{esc(func[1])}</a>.</p>"
        )
        parts.append(_identity_rows(data, entry.identities, entry.title))
        parts.append("</section>")
    parts.append("<h2>Python reference source</h2>")
    for key in PYTHON:
        name, source = python_source(key)
        parts.append(
            f'<section id="py-{key}">\n<h3>{esc(name)}</h3>\n'
            f'<pre tabindex="0"><code>{esc(source)}</code></pre>\n</section>'
        )
    return "\n".join(parts)


def model_page(data: SiteData) -> str:
    tables = sorted(data.model.tables, key=lambda t: t.name)
    rows = [
        [
            esc(t.name),
            esc(", ".join(c.name for c in t.columns) or "none"),
            esc(", ".join(m.name for m in t.measures if not m.hidden) or "none"),
        ]
        for t in tables
    ]
    rel_rows = [
        [
            esc(r.from_column),
            esc(r.to_column),
            esc(f"{r.from_cardinality} to {r.to_cardinality}"),
            esc(r.direction),
            "yes" if r.active else "no",
        ]
        for r in data.model.relationships
    ]
    svg = relationship_svg(data.model.relationships, [t.name for t in tables])
    return (
        "<h1>Model</h1>\n<p>The model is TMDL text in model/FinKit.SemanticModel. "
        "TimeCalc is a calculation group and MetricSelector is a field parameter "
        "table. Neither has a relationship, and neither was run on an engine. "
        "The tables, their columns and the public measures:</p>\n"
        + table(
            "Model tables", ["Table", "Columns", "Public measures"], rows, "Tables", 0
        )
        + "\n<h2>Relationships</h2>\n<p>Each relationship is many to one with one "
        "filter direction. The drawing marks the many side with * and the one "
        "side with 1.</p>\n"
        + svg
        + "\n"
        + table(
            "Relationships",
            ["From", "To", "Cardinality", "Filter direction", "Active"],
            rel_rows,
            "Relationships table",
            0,
        )
        + "\n<h2>Mutation benchmark</h2>\n"
        + _mutation_section(data)
    )


def _mutation_section(data: SiteData) -> str:
    m = data.mutations
    rows = []
    for label, row in m["classes"].items():
        layers = ", ".join(f"{k} {v}" for k, v in row["layers"].items())
        rows.append(
            [
                esc(label),
                str(row["total"]),
                str(row["baseline"]),
                str(row["pipeline"]),
                esc(layers),
            ]
        )
    rows.append(["all", str(m["mutants"]), str(m["baseline"]), str(m["pipeline"]), ""])
    return (
        f"<p>The pipeline caught {m['pipeline']} of {m['mutants']} planted defects "
        f"and the baseline caught {m['baseline']} of {m['mutants']}. The baseline is "
        "the file check plus the strict parse. The defects are planted by the "
        "author of the checks, so this is not a catch rate for real models, and "
        "no DAX was run on an engine. This table is read from "
        "benchmarks/results/mutations.json, a record that nothing reruns on this "
        "site; scripts/reproduce_readme.py reruns it.</p>\n"
        + table(
            "Planted defects caught",
            ["Class", "Defects", "Baseline", "Pipeline", "Layer that caught them"],
            rows,
            "Mutation benchmark table",
            3,
        )
    )
