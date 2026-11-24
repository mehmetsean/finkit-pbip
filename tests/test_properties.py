import csv
import os
import tempfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from finkit.build import FILE_NAMES, build_data
from finkit.io import load_inputs, load_statement_map
from finkit.tables import TABLES
from helpers import MAP, write_source

ACCOUNTS = ["1000", "1100", "2000", "4000", "5000"]
DATES = st.dates(min_value=date(2020, 1, 1), max_value=date(2030, 12, 31))
CENTS = st.integers(min_value=0, max_value=10**9)
SIGNED = st.integers(min_value=-(10**6), max_value=10**9)
LAST = date(2031, 1, 1)


@dataclass
class Ledger:
    journal: list[tuple[str, date, int, int]]
    ar: list[tuple[str, date, date, int]]
    receipts: list[tuple[int, date, int]]
    ap: list[tuple[str, date, date, int]]
    payments: list[tuple[int, date, int]]
    budget: list[tuple[str, str, int]]


def settle_strategy(count: int) -> st.SearchStrategy[list[tuple[int, date, int]]]:
    if count == 0:
        return st.just([])
    index = st.integers(min_value=0, max_value=count - 1)
    return st.lists(st.tuples(index, DATES, SIGNED), max_size=6)


@st.composite
def ledgers(draw: st.DrawFn) -> Ledger:
    journal = draw(
        st.lists(st.tuples(st.sampled_from(ACCOUNTS), DATES, CENTS, CENTS), max_size=8)
    )
    ar = draw(
        st.lists(
            st.tuples(st.sampled_from(["C-1", "C-2"]), DATES, DATES, SIGNED),
            max_size=4,
        )
    )
    ap = draw(
        st.lists(
            st.tuples(st.just("V-1"), DATES, DATES, SIGNED),
            max_size=4,
        )
    )
    budget = draw(
        st.lists(
            st.tuples(
                st.sampled_from(["2025-01", "2025-02"]),
                st.sampled_from(ACCOUNTS),
                SIGNED,
            ),
            max_size=4,
        )
    )
    receipts = draw(settle_strategy(len(ar)))
    payments = draw(settle_strategy(len(ap)))
    return Ledger(journal, ar, receipts, ap, payments, budget)


def csv_text(header: list[str], rows: list[list[str]]) -> str:
    return ",".join(header) + "\n" + "".join(",".join(r) + "\n" for r in rows)


def texts(ledger: Ledger, order: dict[str, list[int]] | None = None) -> dict[str, str]:
    def pick(name: str, rows: list[list[str]]) -> list[list[str]]:
        if order is None:
            return rows
        return [rows[i] for i in order[name]]

    journal = [
        [f"JL-{i}", f"JE-{i}", d.isoformat(), a, str(dr), str(cr)]
        for i, (a, d, dr, cr) in enumerate(ledger.journal)
    ]
    ar = [
        [f"INV-{i}", c, d.isoformat(), due.isoformat(), str(x)]
        for i, (c, d, due, x) in enumerate(ledger.ar)
    ]
    rec = [
        [f"R-{i}", f"INV-{n}", d.isoformat(), str(x)]
        for i, (n, d, x) in enumerate(ledger.receipts)
    ]
    ap = [
        [f"BILL-{i}", c, d.isoformat(), due.isoformat(), str(x)]
        for i, (c, d, due, x) in enumerate(ledger.ap)
    ]
    pay = [
        [f"PAY-{i}", f"BILL-{n}", d.isoformat(), str(x)]
        for i, (n, d, x) in enumerate(ledger.payments)
    ]
    bud = [[f"B-{i}", p, a, str(x)] for i, (p, a, x) in enumerate(ledger.budget)]

    def header(table: str) -> list[str]:
        return [name for name, _ in TABLES[table]]

    return {
        "journal_lines": csv_text(header("journal_lines"), pick("journal", journal)),
        "ar_invoices": csv_text(header("ar_invoices"), pick("ar", ar)),
        "ar_receipts": csv_text(header("ar_receipts"), pick("rec", rec)),
        "ap_invoices": csv_text(header("ap_invoices"), pick("ap", ap)),
        "ap_payments": csv_text(header("ap_payments"), pick("pay", pay)),
        "budget_lines": csv_text(header("budget_lines"), pick("bud", bud)),
    }


def run_build(
    folder: Path, ledger: Ledger, order: dict[str, list[int]] | None, as_of: date
) -> dict[str, bytes]:
    source = write_source(folder / "src", **texts(ledger, order))
    map_path = folder / "map.csv"
    map_path.write_text(MAP, encoding="utf-8", newline="")
    out = folder / "out"
    build_data(source, map_path, out, as_of=as_of)
    return {name: (out / name).read_bytes() for name in FILE_NAMES}


def read_rows(data: bytes) -> list[dict[str, str]]:
    lines = data.decode("utf-8").splitlines()
    return list(csv.DictReader(lines))


@st.composite
def ledger_and_orders(
    draw: st.DrawFn,
) -> tuple[Ledger, dict[str, list[int]]]:
    ledger = draw(ledgers())
    sizes = {
        "journal": len(ledger.journal),
        "ar": len(ledger.ar),
        "rec": len(ledger.receipts),
        "ap": len(ledger.ap),
        "pay": len(ledger.payments),
        "bud": len(ledger.budget),
    }
    order = {
        name: draw(st.permutations(list(range(size)))) for name, size in sizes.items()
    }
    return ledger, order


@settings(deadline=None)
@given(ledger_and_orders(), DATES)
def test_shuffled_rows_give_same_files(
    case: tuple[Ledger, dict[str, list[int]]], as_of: date
) -> None:
    ledger, order = case
    with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
        first = run_build(Path(a), ledger, None, as_of)
        second = run_build(Path(b), ledger, order, as_of)
    assert first == second


@settings(deadline=None)
@given(ledgers(), DATES)
def test_open_sums_match_independent_arithmetic(ledger: Ledger, as_of: date) -> None:
    with tempfile.TemporaryDirectory() as folder:
        files = run_build(Path(folder), ledger, None, as_of)
    ar_rows = read_rows(files["FactAROpen.csv"])
    ap_rows = read_rows(files["FactAPOpen.csv"])
    for rows, invoices, settles in (
        (ar_rows, ledger.ar, ledger.receipts),
        (ap_rows, ledger.ap, ledger.payments),
    ):
        live = {i for i, inv in enumerate(invoices) if inv[1] <= as_of}
        total = sum(invoices[i][3] for i in live)
        settled = sum(x for n, d, x in settles if n in live and d <= as_of)
        assert len(rows) == len(live)
        assert sum(int(r["amount_cents"]) for r in rows) == total
        assert sum(int(r["settled_cents"]) for r in rows) == settled
        assert sum(int(r["open_cents"]) for r in rows) == total - settled


@settings(deadline=None)
@given(ledgers())
def test_output_reloads_into_the_same_rows(ledger: Ledger) -> None:
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        run_build(root, ledger, None, LAST)
        original = load_inputs(root / "src")
        back = root / "back"
        back.mkdir()
        names = {
            "DimAccount.csv": "chart_of_accounts.csv",
            "FactGL.csv": "journal_lines.csv",
            "FactBudget.csv": "budget_lines.csv",
            "DimCustomer.csv": "customers.csv",
            "DimVendor.csv": "vendors.csv",
        }
        for built, source_name in names.items():
            data = (root / "out" / built).read_bytes()
            (back / source_name).write_bytes(data)
        again = load_inputs(back)
    assert again.accounts == tuple(
        sorted(original.accounts, key=lambda a: a.account_id)
    )
    assert again.journal_lines == tuple(
        sorted(original.journal_lines, key=lambda x: x.line_id)
    )
    assert again.budget_lines == tuple(
        sorted(original.budget_lines, key=lambda x: x.budget_id)
    )
    assert again.customers == original.customers
    assert again.vendors == original.vendors
    assert len(again.journal_lines) == len(ledger.journal)
    assert len(again.budget_lines) == len(ledger.budget)
    assert len(again.accounts) == 5


ALL_FILES = [*TABLES, "statement_map"]
TOKENS = st.sampled_from(
    [
        "",
        "x",
        "1",
        "-1",
        "0",
        "2025-01-01",
        "2025-13-01",
        "C-1",
        "1000",
        '"',
        "ASSET",
        "PL",
        "BS",
    ]
)
CELL = st.one_of(TOKENS, st.text(max_size=6))


def loader_outcome(name: str, data: bytes) -> None:
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        source = write_source(root / "src")
        if name == "statement_map":
            path = root / "statement_map.csv"
            path.write_bytes(data)
            try:
                load_statement_map(path)
            except ValueError:
                pass
            return
        (source / f"{name}.csv").write_bytes(data)
        try:
            load_inputs(source)
        except ValueError:
            pass


@settings(deadline=None)
@given(st.sampled_from(ALL_FILES), st.binary(max_size=400))
def test_loader_random_bytes_only_value_error(name: str, data: bytes) -> None:
    loader_outcome(name, data)


@settings(deadline=None)
@given(
    st.sampled_from(ALL_FILES),
    st.lists(st.lists(CELL, max_size=7), max_size=6),
    st.booleans(),
)
def test_loader_random_rows_only_value_error(
    name: str, rows: list[list[str]], valid_header: bool
) -> None:
    fields = MAP.splitlines()[0] if name == "statement_map" else None
    names = fields.split(",") if fields else [n for n, _ in TABLES[name]]
    head = names if valid_header else ["a", "b"]
    text = ",".join(head) + "\n" + "".join(",".join(r) + "\n" for r in rows)
    loader_outcome(name, text.encode("utf-8"))


MODES = st.sampled_from([0o000, 0o200, 0o400, 0o444, 0o500, 0o555, 0o644, 0o700, 0o755])
TARGETS = 13


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores file modes")
@settings(deadline=None, max_examples=60)
@given(st.lists(MODES, min_size=TARGETS, max_size=TARGETS))
def test_file_modes_only_give_value_error(modes: list[int]) -> None:
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        source = write_source(root / "src")
        map_path = root / "map.csv"
        map_path.write_text(MAP, encoding="utf-8", newline="")
        cmap = root / "cm.json"
        cmap.write_text("{}", encoding="utf-8")
        parent = root / "parent"
        parent.mkdir()
        targets = [source, *sorted(source.iterdir()), map_path, cmap, parent]
        assert len(targets) == TARGETS
        try:
            for path, mode in reversed(list(zip(targets, modes, strict=True))):
                os.chmod(path, mode)
            try:
                build_data(source, map_path, parent / "out", cmap)
            except ValueError:
                pass
        finally:
            for path in targets:
                os.chmod(path, 0o755)
