"""DuckDB reference."""

from collections.abc import Sequence
from datetime import date
from typing import Any

import duckdb

from finkit.layout import Layout
from finkit.model import Inputs, MapRow
from finkit.sqlcheck import identity_rows

Table = tuple[tuple[str, ...], list[tuple[str, ...]]]

BUCKETS = ("CURRENT", "D1_30", "D31_60", "D61_90", "OVER_90")

TABLES = """
CREATE TABLE accounts(
  account_id VARCHAR, account_type VARCHAR, normal_balance VARCHAR, role VARCHAR);
CREATE TABLE jl_raw(
  je_id VARCHAR, posting_date DATE, account_id VARCHAR,
  debit HUGEINT, credit HUGEINT);
CREATE TABLE map(
  account_id VARCHAR, statement VARCHAR, line_id VARCHAR);
CREATE TABLE map_cf(account_id VARCHAR, cf_class VARCHAR);
CREATE TABLE lines(line_id VARCHAR, statement VARCHAR, label VARCHAR, ord BIGINT);
CREATE TABLE edges(parent_id VARCHAR, child_id VARCHAR, sign BIGINT);
CREATE TABLE inv(
  side VARCHAR, invoice_id VARCHAR, party_id VARCHAR,
  invoice_date DATE, due_date DATE, cents HUGEINT);
CREATE TABLE settle(
  side VARCHAR, invoice_id VARCHAR, settle_date DATE, cents HUGEINT);
CREATE TABLE budget(period VARCHAR, account_id VARCHAR, cents HUGEINT);
CREATE TABLE cutoff(d DATE);
CREATE VIEW jl AS
  SELECT *, printf('%04d-%02d', year(posting_date), month(posting_date)) AS period
  FROM jl_raw;
"""

VALUES = """
CREATE TABLE {out} AS
WITH RECURSIVE paths(anc, node, sign) AS (
  SELECT line_id, line_id, 1 FROM lines
  UNION ALL
  SELECT p.anc, e.child_id, p.sign * e.sign
  FROM paths p JOIN edges e ON e.parent_id = p.node
),
leaves AS (
  SELECT anc, node, sign FROM paths
  WHERE NOT EXISTS (SELECT 1 FROM edges e WHERE e.parent_id = paths.node)
),
series AS (
  SELECT l.line_id, q.period, COALESCE(a.cents, 0) AS step,
    SUM(COALESCE(a.cents, 0)) OVER (
      PARTITION BY l.line_id ORDER BY q.period) AS running
  FROM lines l CROSS JOIN {periods} q
  LEFT JOIN {activity} a ON a.line_id = l.line_id AND a.period = q.period
)
SELECT x.anc AS line_id, s.period,
  SUM(x.sign * CASE WHEN t.statement = 'BS' THEN s.running ELSE s.step END)
    AS cents
FROM leaves x
JOIN lines t ON t.line_id = x.anc
JOIN series s ON s.line_id = x.node
GROUP BY x.anc, s.period
"""

ACTIVITY = """
CREATE TABLE activity AS
SELECT m.line_id, j.period,
  SUM(CASE WHEN a.normal_balance = 'DEBIT' THEN 1 ELSE -1 END
      * (j.debit - j.credit)) AS cents
FROM jl j
JOIN accounts a ON a.account_id = j.account_id
JOIN map m ON m.account_id = j.account_id
GROUP BY m.line_id, j.period;
CREATE TABLE periods AS SELECT DISTINCT period FROM jl;
CREATE TABLE budget_activity AS
SELECT m.line_id, b.period, SUM(b.cents) AS cents
FROM budget b JOIN map m ON m.account_id = b.account_id
WHERE m.statement = 'PL'
GROUP BY m.line_id, b.period;
CREATE TABLE budget_periods AS
SELECT period FROM periods UNION SELECT period FROM budget_activity;
"""

CASH_FLOW = """
CREATE TABLE cash_parts AS
SELECT q.period,
  -COALESCE(SUM(CASE WHEN a.account_type IN ('REVENUE', 'EXPENSE')
      THEN j.debit - j.credit END), 0) AS net_income,
  {sections}
FROM periods q
LEFT JOIN jl j ON j.period = q.period
LEFT JOIN accounts a ON a.account_id = j.account_id
LEFT JOIN map m ON m.account_id = j.account_id
LEFT JOIN map_cf c ON c.account_id = j.account_id
GROUP BY q.period;
CREATE VIEW cash_flow AS
SELECT *, net_income + non_cash + operating_wc + investing + financing AS net_change
FROM cash_parts
"""

SECTION = """-COALESCE(SUM(CASE WHEN a.account_type NOT IN ('REVENUE', 'EXPENSE')
      AND m.statement = 'BS' AND c.cf_class = '{name}'
      THEN j.debit - j.credit END), 0) AS {column}"""

RAW = """
CREATE TABLE raw AS
SELECT period,
  SUM(assets) OVER w AS assets,
  SUM(liabilities) OVER w AS liabilities,
  SUM(equity) OVER w AS equity,
  SUM(earnings) OVER w AS earnings,
  SUM(liabilities + equity + earnings) OVER w AS other
FROM (
  SELECT j.period,
    SUM(CASE WHEN a.account_type = 'ASSET' THEN j.debit - j.credit
             ELSE 0 END) AS assets,
    SUM(CASE WHEN a.account_type = 'LIABILITY' THEN j.credit - j.debit
             ELSE 0 END) AS liabilities,
    SUM(CASE WHEN a.account_type = 'EQUITY' THEN j.credit - j.debit
             ELSE 0 END) AS equity,
    SUM(CASE WHEN a.account_type NOT IN ('ASSET', 'LIABILITY', 'EQUITY')
             THEN j.credit - j.debit ELSE 0 END) AS earnings
  FROM jl j JOIN accounts a ON a.account_id = j.account_id
  GROUP BY j.period
)
WINDOW w AS (ORDER BY period)
"""

OPEN_ITEMS = """
CREATE TABLE open_items AS
SELECT side, party_id,
  CASE WHEN late <= 0 THEN 'CURRENT' WHEN late <= 30 THEN 'D1_30'
       WHEN late <= 60 THEN 'D31_60' WHEN late <= 90 THEN 'D61_90'
       ELSE 'OVER_90' END AS bucket,
  open_cents
FROM (
  SELECT i.side, i.party_id, cutoff.d - i.due_date AS late,
    i.cents - COALESCE(s.paid, 0) AS open_cents
  FROM inv i CROSS JOIN cutoff
  LEFT JOIN (
    SELECT side, invoice_id, SUM(cents) AS paid
    FROM settle, cutoff WHERE settle_date <= cutoff.d
    GROUP BY side, invoice_id
  ) s ON s.side = i.side AND s.invoice_id = i.invoice_id
  WHERE i.invoice_date <= cutoff.d
)
WHERE open_cents <> 0
"""

AGING = """
SELECT party_id, {sums}
FROM open_items WHERE side = '{side}'
GROUP BY party_id ORDER BY party_id
"""


def _insert(
    con: duckdb.DuckDBPyConnection, table: str, rows: Sequence[Sequence[Any]]
) -> None:
    if not rows:
        return
    kinds = [r[1] for r in con.execute(f"DESCRIBE {table}").fetchall()]
    items = ", ".join(f"unnest(?::{kind}[])" for kind in kinds)
    columns = [list(column) for column in zip(*rows, strict=True)]
    con.execute(f"INSERT INTO {table} SELECT {items}", columns)


def _load(
    con: duckdb.DuckDBPyConnection,
    inputs: Inputs,
    map_rows: tuple[MapRow, ...],
    layout: Layout,
    as_of: date,
) -> None:
    con.execute(TABLES)
    _insert(
        con,
        "accounts",
        [
            (a.account_id, a.account_type, a.normal_balance, a.role)
            for a in inputs.accounts
        ],
    )
    _insert(
        con,
        "jl_raw",
        [
            (x.je_id, x.posting_date, x.account_id, x.debit_cents, x.credit_cents)
            for x in inputs.journal_lines
        ],
    )
    _insert(con, "map", [(m.account_id, m.statement, m.line_id) for m in map_rows])
    _insert(con, "map_cf", [(m.account_id, m.cf_class) for m in map_rows])
    _insert(
        con,
        "lines",
        [(x.line_id, x.statement, x.label, x.order) for x in layout.lines],
    )
    _insert(con, "edges", [(e.parent_id, e.child_id, e.sign) for e in layout.edges])
    for side, invoices, settlements in (
        ("AR", inputs.ar_invoices, inputs.ar_receipts),
        ("AP", inputs.ap_invoices, inputs.ap_payments),
    ):
        _insert(
            con,
            "inv",
            [
                (
                    side,
                    i.invoice_id,
                    i.party_id,
                    i.invoice_date,
                    i.due_date,
                    i.amount_cents,
                )
                for i in invoices
            ],
        )
        _insert(
            con,
            "settle",
            [(side, s.invoice_id, s.settle_date, s.amount_cents) for s in settlements],
        )
    _insert(
        con,
        "budget",
        [(b.period, b.account_id, b.amount_cents) for b in inputs.budget_lines],
    )
    _insert(con, "cutoff", [(as_of,)])


def _text(rows: list[tuple[Any, ...]]) -> list[tuple[str, ...]]:
    return [tuple("" if x is None else str(x) for x in row) for row in rows]


def _statements(con: duckdb.DuckDBPyConnection) -> Table:
    rows = con.execute(
        """
        SELECT l.statement, l.line_id, l.label, v.period, v.cents
        FROM lines l JOIN vals_statement v ON v.line_id = l.line_id
        ORDER BY (l.statement <> 'PL'), l.ord, l.line_id, v.period
        """
    ).fetchall()
    header = ("statement", "line_id", "label", "period", "amount_cents")
    return header, _text(rows)


def _cash_flow(con: duckdb.DuckDBPyConnection) -> Table:
    rows = con.execute(
        """
        SELECT period, net_income, non_cash, operating_wc, investing, financing,
          net_change
        FROM cash_flow ORDER BY period
        """
    ).fetchall()
    header = (
        "period",
        "net_income_cents",
        "non_cash_cents",
        "operating_wc_cents",
        "investing_cents",
        "financing_cents",
        "net_change_cents",
    )
    return header, _text(rows)


def _aging(con: duckdb.DuckDBPyConnection, side: str) -> Table:
    sums = ", ".join(
        f"COALESCE(SUM(CASE WHEN bucket = '{b}' THEN open_cents END), 0)"
        for b in BUCKETS
    )
    parties = con.execute(AGING.format(sums=sums, side=side)).fetchall()
    total = con.execute(
        f"SELECT {sums} FROM open_items WHERE side = '{side}'"
    ).fetchall()
    rows = [("PARTY", str(r[0]), *_text([r[1:]])[0], str(sum(r[1:]))) for r in parties]
    rows.append(("TOTAL", "", *_text(total)[0], str(sum(total[0]))))
    header = (
        "scope",
        "party_id",
        *(f"{b.lower()}_cents" for b in BUCKETS),
        "total_cents",
    )
    return header, rows


def _budget(con: duckdb.DuckDBPyConnection) -> Table:
    rows = con.execute(
        """
        SELECT a.period, l.line_id, l.label, a.cents, b.cents, a.cents - b.cents,
          CASE WHEN b.cents = 0 THEN NULL
            ELSE CASE WHEN a.cents < b.cents THEN -1 ELSE 1 END
              * ((abs(a.cents - b.cents) * 20000 + abs(b.cents))
                 // (2 * abs(b.cents)))
            END
        FROM lines l
        JOIN vals_actual a ON a.line_id = l.line_id
        JOIN vals_budget b ON b.line_id = l.line_id AND b.period = a.period
        WHERE l.statement = 'PL'
        ORDER BY a.period, l.ord, l.line_id
        """
    ).fetchall()
    header = (
        "period",
        "line_id",
        "label",
        "actual_cents",
        "budget_cents",
        "variance_cents",
        "variance_bp",
    )
    return header, _text(rows)


def sql_reference_tables(
    inputs: Inputs,
    map_rows: tuple[MapRow, ...],
    layout: Layout,
    as_of: date | None = None,
) -> dict[str, Table]:
    if as_of is None:
        if not inputs.journal_lines:
            raise ValueError("no journal lines: give an as-of date")
        as_of = max(x.posting_date for x in inputs.journal_lines)
    last = max((x.posting_date for x in inputs.journal_lines), default=None)
    con = duckdb.connect(":memory:")
    try:
        _load(con, inputs, map_rows, layout, as_of)
        con.execute(ACTIVITY)
        con.execute(
            VALUES.format(out="vals_statement", periods="periods", activity="activity")
        )
        con.execute(
            VALUES.format(
                out="vals_actual", periods="budget_periods", activity="activity"
            )
        )
        con.execute(
            VALUES.format(
                out="vals_budget",
                periods="budget_periods",
                activity="budget_activity",
            )
        )
        names = (
            ("non_cash", "NON_CASH"),
            ("operating_wc", "OPERATING_WC"),
            ("investing", "INVESTING"),
            ("financing", "FINANCING"),
        )
        sections = ",\n  ".join(SECTION.format(name=n, column=c) for c, n in names)
        con.execute(CASH_FLOW.format(sections=sections))
        con.execute(RAW)
        con.execute(OPEN_ITEMS)
        identities = identity_rows(con)
        return {
            "statements.csv": _statements(con),
            "cash_flow.csv": _cash_flow(con),
            "aging_ar.csv": _aging(con, "AR"),
            "aging_ap.csv": _aging(con, "AP"),
            "budget_vs_actual.csv": _budget(con),
            "identities.csv": (("name", "status", "detail"), list(identities)),
            "as_of.csv": (
                ("as_of", "last_posting_date"),
                [(as_of.isoformat(), last.isoformat() if last else "")],
            ),
        }
    finally:
        con.close()
