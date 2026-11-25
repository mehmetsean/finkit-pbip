import csv
import re
from collections import Counter
from pathlib import Path

import pytest
from synthbiz.generate import Params, generate
from synthbiz.io import write_dataset

from finkit.build import OPEN_HEADER, build_tables
from finkit.io import load_inputs, load_statement_map
from finkit.mref import Cell, Grid, append, merge_left, pivot, unpivot_other
from finkit.tmdlread import read_model

ROOT = Path(__file__).resolve().parent.parent
DEFINITION = ROOT / "model" / "FinKit.SemanticModel" / "definition"
MODEL = read_model(DEFINITION)
TEXT = {q.name: " ".join(q.text.split()) for q in MODEL.queries}
MONTHS = 12
WHOLE = {"amount_cents", "settled_cents", "open_cents"}


def raw(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


@pytest.fixture(scope="module")
def sample(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, dict[str, Grid]]:
    source = tmp_path_factory.mktemp("synthbiz-m")
    write_dataset(
        generate(Params(seed=42, months=MONTHS, budget_and_cash_flow=True)), source
    )
    inputs = load_inputs(source)
    rows = load_statement_map(ROOT / "mapping" / "statement_map.csv")
    grids = {}
    for name, (header, body) in build_tables(inputs, rows).items():
        typed: list[tuple[Cell, ...]] = [
            tuple(int(c) if h in WHOLE else c for h, c in zip(header, r, strict=True))
            for r in body
        ]
        grids[name.removesuffix(".csv")] = Grid(header, tuple(typed))
    return source, grids


def loads(name: str) -> list[tuple[str, list[str]]]:
    found = re.findall(r'LoadCsv\("(\w+)\.csv", \{(.*?)\}\)', TEXT[name])
    return [(table, re.findall(r'\{"(\w+)", ', cols)) for table, cols in found]


def test_every_load_in_the_queries_names_the_columns_the_builder_writes(
    sample: tuple[Path, dict[str, Grid]],
) -> None:
    _, grids = sample
    count = 0
    for name in TEXT:
        for table, columns in loads(name):
            assert columns == list(grids[table].columns), (name, table)
            count += 1
    assert count == sum(t.count('LoadCsv("') for t in TEXT.values())
    assert count > 0


def test_the_open_item_files_have_the_header_the_append_needs(
    sample: tuple[Path, dict[str, Grid]],
) -> None:
    _, grids = sample
    assert grids["FactAROpen"].columns == OPEN_HEADER
    assert grids["FactAPOpen"].columns == OPEN_HEADER
    assert [t for t, _ in loads("OpenItemsAppended")] == ["FactAROpen", "FactAPOpen"]


def test_append_of_receivable_and_payable_items(
    sample: tuple[Path, dict[str, Grid]],
) -> None:
    _, grids = sample
    ar, ap = grids["FactAROpen"], grids["FactAPOpen"]
    assert len(ar.rows) > 0 and len(ap.rows) > 0
    both = append([ar, ap])
    assert both.columns == OPEN_HEADER
    assert len(both.rows) == len(ar.rows) + len(ap.rows)
    assert both.rows[: len(ar.rows)] == ar.rows
    assert both.rows[len(ar.rows) :] == ap.rows


def test_merge_of_customer_names_agrees_with_the_raw_customer_file(
    sample: tuple[Path, dict[str, Grid]],
) -> None:
    source, grids = sample
    query = TEXT["ReceivablesWithCustomer"]
    assert 'Table.NestedJoin(Open, {"party_id"}, Customers, {"customer_id"}' in query
    assert 'Table.ExpandTableColumn(Joined, "customer", {"customer_name"}' in query
    names = {
        r["customer_id"]: r["customer_name"] for r in raw(source / "customers.csv")
    }
    ar = grids["FactAROpen"]
    merged = merge_left(
        ar,
        "party_id",
        grids["DimCustomer"],
        "customer_id",
        ("customer_name",),
        ("customer_name",),
    )
    assert len(ar.rows) > 0
    assert len(merged.rows) == len(ar.rows)
    assert merged.columns == (*OPEN_HEADER, "customer_name")
    for row in merged.rows:
        assert row[-1] == names[str(row[1])]
    assert len({r[-1] for r in merged.rows}) > 1


def test_budget_unpivot_of_the_wide_table_equals_the_budget_rows(
    sample: tuple[Path, dict[str, Grid]],
) -> None:
    source, grids = sample
    query = TEXT["BudgetWide"]
    assert 'Table.RemoveColumns(Budget, {"budget_id"})' in query
    assert 'Table.Pivot(Slim, Periods, "period", "amount_cents", List.Sum)' in query
    long_text = TEXT["BudgetLong"]
    assert (
        'Table.UnpivotOtherColumns(Wide, {"account_id"}, "period", "amount_cents")'
        in long_text
    )
    budget = grids["FactBudget"]
    assert len(budget.rows) > 0
    keep = [i for i, c in enumerate(budget.columns) if c != "budget_id"]
    slim = Grid(
        tuple(budget.columns[i] for i in keep),
        tuple(tuple(r[i] for i in keep) for r in budget.rows),
    )
    periods = tuple(sorted({str(r[0]) for r in slim.rows}))
    wide = pivot(slim, periods, "period", "amount_cents")
    assert wide.columns == ("account_id", *periods)
    back = unpivot_other(wide, ("account_id",), "period", "amount_cents")
    sums: Counter[tuple[str, str]] = Counter()
    for r in raw(source / "budget_lines.csv"):
        sums[(r["account_id"], r["period"])] += int(r["amount_cents"])
    want = sorted((a, p, v) for (a, p), v in sums.items())
    assert sorted(back.rows, key=repr) == sorted(want, key=repr)
    assert len(back.rows) == len(sums)
    assert len(periods) == MONTHS
