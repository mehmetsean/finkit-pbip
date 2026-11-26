"""Compare results."""

import csv
import io
from bisect import bisect_right
from pathlib import Path

from finkit.daxspec import BUCKETS, COLUMNS, QUERIES
from finkit.io import INT_RE, PERIOD_RE
from finkit.jsonread import parse_json
from finkit.readfile import FileTooLarge, cut, find_file, kind_of, plain, read_limited

FILES = (
    "statements.csv",
    "cash_flow.csv",
    "aging_ar.csv",
    "aging_ap.csv",
    "budget_vs_actual.csv",
    "identities.csv",
    "as_of.csv",
)
BALANCE_IDENTITY = "assets equal liabilities plus equity plus current earnings"
CASH_IDENTITY = "cash flow equals the change in cash"
BUCKET_COLUMNS = dict(
    zip(
        BUCKETS,
        (
            "current_cents",
            "d1_30_cents",
            "d31_60_cents",
            "d61_90_cents",
            "over_90_cents",
        ),
        strict=True,
    )
)
MAX_BYTES = 100_000_000
MAX_ROWS = 2_000_000

Key = tuple[str, str, str]
Values = dict[Key, int | None]
Rows = list[list[str]]
Files = dict[str, tuple[list[str], Rows]]
Period = tuple[int, int]


def shown(text: str) -> str:
    return plain(cut(text))


def to_cents(text: str, where: str) -> int:
    if not INT_RE.fullmatch(text):
        raise ValueError(f"{where}: not a whole number of cents: {shown(text)}")
    return int(text)


def read_text(path: Path) -> str:
    name = plain(path.name)
    try:
        raw = read_limited(find_file(path, True) or path, MAX_BYTES)
        return raw.decode("utf-8-sig")
    except FileTooLarge:
        raise ValueError(f"{name}: file is larger than {MAX_BYTES} bytes") from None
    except UnicodeDecodeError:
        raise ValueError(f"{name}: not valid UTF-8") from None
    except OSError as e:
        raise ValueError(f"{name}: could not read the file ({e.strerror})") from None


def read_csv(text: str, name: str) -> tuple[list[str], Rows]:
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    rows: Rows = []
    try:
        for row in reader:
            if row:
                rows.append(row)
            if len(rows) > MAX_ROWS:
                raise ValueError(f"{name}: more than {MAX_ROWS} rows")
    except csv.Error as e:
        raise ValueError(f"{name}: line {reader.line_num}: bad CSV, {e}") from None
    if not rows:
        raise ValueError(f"{name}: the file is empty")
    return rows[0], rows[1:]


def parse_results(text: str, name: str) -> Values:
    header, rows = read_csv(text, name)
    if header != list(COLUMNS):
        raise ValueError(f"{name}: the header must be {','.join(COLUMNS)}")
    if not rows:
        raise ValueError(f"{name}: no data rows")
    measures = {q.measure for q in QUERIES}
    found: Values = {}
    for number, row in enumerate(rows, start=2):
        if len(row) != len(COLUMNS):
            raise ValueError(
                f"{name}: line {number}: expected {len(COLUMNS)} columns, "
                f"found {len(row)}"
            )
        measure, key, period, value = row
        if measure not in measures:
            raise ValueError(f"{name}: line {number}: unknown measure {shown(measure)}")
        cell = None if value == "" else to_cents(value, f"{name}: line {number}")
        if (measure, key, period) in found:
            raise ValueError(f"{name}: line {number}: the row appears twice")
        found[(measure, key, period)] = cell
    return found


def _need_list(value: object, where: str) -> list[object]:
    if not isinstance(value, list):
        raise ValueError(f"{where} must be a list")
    return value


def _need_text(value: object, where: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{where} must be text")
    return value


def parse_expected(text: str, name: str) -> Files:
    data = parse_json(text, name)
    if not isinstance(data, dict):
        raise ValueError(f"{name}: top level must be an object")
    files = data.get("files")
    if not isinstance(files, dict):
        raise ValueError(f"{name}: files must be an object")
    result: Files = {}
    for table in FILES:
        entry = files.get(table)
        if not isinstance(entry, dict):
            raise ValueError(f"{name}: files has no object for {table}")
        where = f"{name}: {table}"
        header = [
            _need_text(x, f"{where} header")
            for x in _need_list(entry.get("header"), f"{where} header")
        ]
        rows: Rows = []
        for row in _need_list(entry.get("rows"), f"{where} rows"):
            cells = [
                _need_text(x, f"{where} row cell")
                for x in _need_list(row, f"{where} row")
            ]
            if len(cells) != len(header):
                raise ValueError(
                    f"{where}: a row has {len(cells)} cells, "
                    f"the header has {len(header)}"
                )
            rows.append(cells)
        result[table] = (header, rows)
    return result


def load_expected(path: Path) -> Files:
    kind = kind_of(path, follow=True)
    if kind != "folder":
        return parse_expected(read_text(path), plain(path.name))
    result: Files = {}
    for table in FILES:
        header, rows = read_csv(read_text(path / table), table)
        for row in rows:
            if len(row) != len(header):
                raise ValueError(
                    f"{table}: a row has {len(row)} cells, the header has {len(header)}"
                )
        result[table] = (header, rows)
    return result


def columns(files: Files, table: str, names: tuple[str, ...]) -> list[tuple[str, ...]]:
    header = files[table][0]
    places = []
    for name in names:
        if header.count(name) != 1:
            raise ValueError(f"{table}: needs exactly one column {name}")
        places.append(header.index(name))
    return [tuple(row[i] for i in places) for row in files[table][1]]


def parse_period(text: str, where: str) -> Period:
    if not PERIOD_RE.fullmatch(text):
        raise ValueError(f"{where}: not a period in the form YYYY-MM: {shown(text)}")
    return int(text[:4]), int(text[5:7])


def fiscal_year(period: Period, start_month: int) -> int:
    year, month = period
    if start_month == 1 or month < start_month:
        return year
    return year + 1


def put(values: Values, key: Key, value: int | None, table: str) -> None:
    if key in values:
        measure, name, period = key
        where = f"{shown(name) or '-'} {shown(period) or '-'}"
        raise ValueError(f"{table}: a second row for {shown(measure)} {where}")
    values[key] = value


def statement_values(files: Files, start_month: int) -> dict[str, Values]:
    rows = columns(
        files, "statements.csv", ("statement", "line_id", "period", "amount_cents")
    )
    kind: dict[str, str] = {}
    series: dict[str, dict[Period, int]] = {}
    texts: dict[tuple[str, Period], str] = {}
    for statement, line, text, amount in rows:
        period = parse_period(text, "statements.csv")
        if statement not in ("PL", "BS"):
            raise ValueError(
                f"statements.csv: statement must be PL or BS: {shown(statement)}"
            )
        if kind.setdefault(line, statement) != statement:
            raise ValueError(f"statements.csv: line {shown(line)} is both PL and BS")
        if (line, period) in texts:
            raise ValueError(f"statements.csv: a second row for {shown(line)} {text}")
        series.setdefault(line, {})[period] = to_cents(amount, "statements.csv")
        texts[(line, period)] = text
    amounts: Values = {}
    ytd: Values = {}
    prior: Values = {}
    for line, own in series.items():
        order = sorted(own)
        running = 0
        year = None
        for period in order:
            text = texts[(line, period)]
            amounts[("Statement Amount", line, text)] = own[period]
            fy = fiscal_year(period, start_month)
            if fy != year:
                year, running = fy, 0
            running += own[period]
            ytd[("YTD", line, text)] = own[period] if kind[line] == "BS" else running
            before = (period[0] - 1, period[1])
            if kind[line] == "PL":
                prior[("Prior Year", line, text)] = own.get(before, 0)
            else:
                at = bisect_right(order, before)
                prior[("Prior Year", line, text)] = own[order[at - 1]] if at else 0
    return {"Statement Amount": amounts, "YTD": ytd, "Prior Year": prior}


def budget_values(files: Files) -> dict[str, Values]:
    names = (
        "period",
        "line_id",
        "actual_cents",
        "budget_cents",
        "variance_cents",
        "variance_bp",
    )
    result: dict[str, Values] = {
        "Actual": {},
        "Budget": {},
        "Variance": {},
        "Variance Percent": {},
    }
    for period, line, actual, budget, variance, basis in columns(
        files, "budget_vs_actual.csv", names
    ):
        parse_period(period, "budget_vs_actual.csv")
        where = "budget_vs_actual.csv"
        cell = None if basis == "" else to_cents(basis, where)
        got = {
            "Actual": to_cents(actual, where),
            "Budget": to_cents(budget, where),
            "Variance": to_cents(variance, where),
            "Variance Percent": cell,
        }
        for measure, value in got.items():
            put(result[measure], (measure, line, period), value, where)
    return result


def identity_status(files: Files, name: str) -> str:
    found = [
        r for r in columns(files, "identities.csv", ("name", "status")) if r[0] == name
    ]
    if len(found) != 1:
        raise ValueError(f"identities.csv: needs exactly one row for {name}")
    status = found[0][1]
    if status == "FAIL":
        raise ValueError(
            f"identities.csv: the identity {name} failed in the reference, "
            "so no expected value can be derived"
        )
    if status not in ("PASS", "SKIP"):
        raise ValueError(f"identities.csv: unknown status {shown(status)}")
    return status


def check_as_of(files: Files) -> None:
    rows = columns(files, "as_of.csv", ("as_of", "last_posting_date"))
    if len(rows) != 1:
        raise ValueError("as_of.csv: needs exactly one row")
    as_of, last = rows[0]
    if last == "":
        raise ValueError("as_of.csv: the reference had no journal lines")
    if as_of != last:
        raise ValueError(
            f"as_of.csv: the reference used the as-of date {shown(as_of)} but "
            f"the DAX measures use the last posting date {shown(last)}, "
            "run the reference without --as-of"
        )


def cash_values(files: Files) -> dict[str, Values]:
    result: dict[str, Values] = {
        "Cash Flow Net Change": {},
        "Balance Check": {},
        "Cash Tie Check": {},
    }
    balance = identity_status(files, BALANCE_IDENTITY)
    tie = identity_status(files, CASH_IDENTITY)
    for period, net in columns(files, "cash_flow.csv", ("period", "net_change_cents")):
        parse_period(period, "cash_flow.csv")
        key = ("Cash Flow Net Change", "", period)
        put(
            result["Cash Flow Net Change"],
            key,
            to_cents(net, "cash_flow.csv"),
            "cash_flow.csv",
        )
        if balance == "PASS":
            result["Balance Check"][("Balance Check", "", period)] = 0
        if tie == "PASS":
            result["Cash Tie Check"][("Cash Tie Check", "", period)] = 0
    return result


def aging_values(files: Files, table: str, prefix: str) -> dict[str, Values]:
    names = ("scope", "party_id", *BUCKET_COLUMNS.values())
    result: dict[str, Values] = {f"{prefix} {b}": {} for b in BUCKETS}
    for scope, party, *cells in columns(files, table, names):
        if scope not in ("PARTY", "TOTAL"):
            raise ValueError(f"{table}: scope must be PARTY or TOTAL: {shown(scope)}")
        key = party if scope == "PARTY" else ""
        for bucket, cell in zip(BUCKETS, cells, strict=True):
            measure = f"{prefix} {bucket}"
            put(result[measure], (measure, key, ""), to_cents(cell, table), table)
    return result


def expected_values(files: Files, start_month: int) -> dict[str, Values]:
    check_as_of(files)
    result = statement_values(files, start_month)
    result.update(budget_values(files))
    result.update(cash_values(files))
    result.update(aging_values(files, "aging_ar.csv", "AR"))
    result.update(aging_values(files, "aging_ap.csv", "AP"))
    return result


def cell_text(value: int | None) -> str:
    return "blank" if value is None else str(value)


def line_text(word: str, key: Key, rest: str) -> str:
    measure, name, period = key
    where = f"{shown(measure)} | {shown(name) or '-'} | {shown(period) or '-'}"
    return f"{word}: {where}: {rest}"


def compare_values(
    expected: dict[str, Values], got: Values
) -> tuple[list[str], int, list[str]]:
    present = {key[0] for key in got}
    problems: list[str] = []
    checked = 0
    for measure in sorted(present):
        wanted = expected[measure]
        mine = {key: value for key, value in got.items() if key[0] == measure}
        for key in sorted(set(wanted) | set(mine)):
            if key not in mine:
                problems.append(
                    line_text("missing", key, f"expected {cell_text(wanted[key])}")
                )
            elif key not in wanted:
                problems.append(
                    line_text("unexpected", key, f"got {cell_text(mine[key])}")
                )
            elif wanted[key] != mine[key]:
                text = f"expected {cell_text(wanted[key])}, got {cell_text(mine[key])}"
                problems.append(line_text("mismatch", key, text))
        checked += len(wanted)
    absent = sorted(q.measure for q in QUERIES if q.measure not in present)
    return problems, checked, absent


def run_compare(
    expected_path: Path, results_path: Path, start_month: int
) -> tuple[list[str], int, list[str]]:
    files = load_expected(expected_path)
    expected = expected_values(files, start_month)
    got = parse_results(read_text(results_path), plain(results_path.name))
    return compare_values(expected, got)
