"""Identities in SQL."""

import duckdb

SHOW = 5
TOTALS = (
    "TOTAL_ASSETS",
    "TOTAL_LIABILITIES",
    "TOTAL_EQUITY",
    "TOTAL_LIABILITIES_AND_EQUITY",
)

Row = tuple[str, str, str]


def _shown(items: list[str]) -> str:
    text = "; ".join(items[:SHOW])
    if len(items) > SHOW:
        text += f"; and {len(items) - SHOW} more"
    return text


def _one(con: duckdb.DuckDBPyConnection, sql: str) -> int:
    row = con.execute(sql).fetchone()
    assert row is not None
    return int(row[0])


def _count_periods(con: duckdb.DuckDBPyConnection) -> int:
    return _one(con, "SELECT COUNT(*) FROM periods")


def entries_balance(con: duckdb.DuckDBPyConnection) -> Row:
    name = "journal entries balance"
    if _one(con, "SELECT COUNT(*) FROM jl") == 0:
        return (name, "SKIP", "no journal lines")
    rows = con.execute(
        "SELECT je_id, SUM(debit - credit) AS t FROM jl GROUP BY je_id ORDER BY je_id"
    ).fetchall()
    bad = [f"{ascii(je)} off by {t}" for je, t in rows if t != 0]
    if bad:
        return (name, "FAIL", _shown(bad))
    return (name, "PASS", f"{len(rows)} entries")


def balance_sheet_equation(con: duckdb.DuckDBPyConnection) -> Row:
    name = "assets equal liabilities plus equity plus current earnings"
    if _count_periods(con) == 0:
        return (name, "SKIP", "no periods")
    rows = con.execute("SELECT period, assets, other FROM raw ORDER BY period")
    bad = [f"{p}: assets {a}, other side {o}" for p, a, o in rows.fetchall() if a != o]
    if bad:
        return (name, "FAIL", _shown(bad))
    return (name, "PASS", f"{_count_periods(con)} periods")


def layout_totals(con: duckdb.DuckDBPyConnection) -> Row:
    name = "layout totals equal the account type totals"
    present = [
        x
        for x in TOTALS
        if _one(con, f"SELECT COUNT(*) FROM lines WHERE line_id = '{x}'") > 0
    ]
    if not present:
        return (name, "SKIP", "none of the four total lines is in the layout")
    if _count_periods(con) == 0:
        return (name, "SKIP", "no periods")
    bad: list[str] = []
    for line_id in present:
        rows = con.execute(
            f"""
            SELECT r.period
            FROM raw r JOIN vals_statement v
              ON v.line_id = '{line_id}' AND v.period = r.period
            WHERE v.cents <> CASE '{line_id}'
              WHEN 'TOTAL_ASSETS' THEN r.assets
              WHEN 'TOTAL_LIABILITIES' THEN r.liabilities
              WHEN 'TOTAL_EQUITY' THEN r.equity + r.earnings
              ELSE r.other END
            ORDER BY r.period
            """
        ).fetchall()
        bad.extend(f"{line_id} {p}" for (p,) in rows)
    if bad:
        return (name, "FAIL", _shown(bad))
    return (name, "PASS", f"lines checked: {len(present)}")


def cash_change(con: duckdb.DuckDBPyConnection) -> Row:
    name = "cash flow equals the change in cash"
    if _one(con, "SELECT COUNT(*) FROM accounts WHERE role = 'CASH'") == 0:
        return (name, "SKIP", "no account with role CASH")
    if _count_periods(con) == 0:
        return (name, "SKIP", "no periods")
    rows = con.execute(
        """
        SELECT f.period, f.net_change, COALESCE(c.moved, 0)
        FROM cash_flow f LEFT JOIN (
          SELECT j.period, SUM(j.debit - j.credit) AS moved
          FROM jl j JOIN accounts a ON a.account_id = j.account_id
          WHERE a.role = 'CASH' GROUP BY j.period
        ) c ON c.period = f.period
        ORDER BY f.period
        """
    ).fetchall()
    bad = [f"{p}: cash flow {n}, cash {m}" for p, n, m in rows if n != m]
    if bad:
        return (name, "FAIL", _shown(bad))
    return (name, "PASS", f"{len(rows)} periods")


def _compare(
    name: str, left: tuple[str, int], right: tuple[str, int], nothing: str | None
) -> Row:
    if nothing is not None:
        return (name, "SKIP", nothing)
    if left[1] == right[1]:
        return (name, "PASS", f"{left[0]} and {right[0]} are {left[1]}")
    return (name, "FAIL", f"{left[0]} {left[1]}, {right[0]} {right[1]}")


def _side(con: duckdb.DuckDBPyConnection, side: str) -> tuple[int, int, int]:
    count = _one(
        con,
        f"""SELECT COUNT(*) FROM inv, cutoff
            WHERE inv.side = '{side}' AND inv.invoice_date <= cutoff.d""",
    )
    aged = _one(
        con,
        f"SELECT COALESCE(SUM(open_cents), 0) FROM open_items WHERE side = '{side}'",
    )
    billed = _one(
        con,
        f"""SELECT COALESCE(SUM(inv.cents), 0) FROM inv, cutoff
            WHERE inv.side = '{side}' AND inv.invoice_date <= cutoff.d""",
    )
    paid = _one(
        con,
        f"""SELECT COALESCE(SUM(s.cents), 0) FROM settle s, cutoff
            WHERE s.side = '{side}' AND s.settle_date <= cutoff.d
              AND s.invoice_id IN (
                SELECT invoice_id FROM inv
                WHERE side = '{side}' AND invoice_date <= cutoff.d)""",
    )
    return count, aged, billed - paid


def _control(con: duckdb.DuckDBPyConnection, role: str) -> tuple[int, int]:
    row = con.execute(
        """
        SELECT COUNT(*), COALESCE(SUM(j.debit - j.credit), 0)
        FROM jl j JOIN accounts a ON a.account_id = j.account_id, cutoff
        WHERE a.role = ? AND j.posting_date <= cutoff.d
        """,
        [role],
    ).fetchone()
    assert row is not None
    return int(row[0]), int(row[1])


def subledger_rows(con: duckdb.DuckDBPyConnection) -> list[Row]:
    ar_count, ar_aged, ar_open = _side(con, "AR")
    ap_count, ap_aged, ap_open = _side(con, "AP")
    ar_posts, ar_control = _control(con, "AR_CONTROL")
    ap_posts, ap_balance = _control(con, "AP_CONTROL")
    ap_control = -ap_balance
    none = "no invoices up to the as-of date"
    both = "no invoices and no postings to the control account"
    return [
        _compare(
            "aging buckets equal open receivables",
            ("aging buckets", ar_aged),
            ("subledger", ar_open),
            none if ar_count == 0 else None,
        ),
        _compare(
            "aging buckets equal open payables",
            ("aging buckets", ap_aged),
            ("subledger", ap_open),
            none if ap_count == 0 else None,
        ),
        _compare(
            "open receivables equal the control account",
            ("subledger", ar_open),
            ("control account", ar_control),
            both if ar_posts == 0 and ar_count == 0 else None,
        ),
        _compare(
            "open payables equal the control account",
            ("subledger", ap_open),
            ("control account", ap_control),
            both if ap_posts == 0 and ap_count == 0 else None,
        ),
    ]


def identity_rows(con: duckdb.DuckDBPyConnection) -> list[Row]:
    return [
        entries_balance(con),
        balance_sheet_equation(con),
        layout_totals(con),
        cash_change(con),
        *subledger_rows(con),
    ]
