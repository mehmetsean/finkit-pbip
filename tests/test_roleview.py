import csv
import re
import time
from dataclasses import replace
from pathlib import Path

import pytest
from hypothesis import event, given
from hypothesis import strategies as st
from synthbiz.generate import Params, generate
from synthbiz.io import write_dataset

from finkit.build import build_tables, extra_tables
from finkit.io import load_bridge, load_inputs, load_layout, load_statement_map
from finkit.layout import Layout
from finkit.model import Inputs, MapRow
from finkit.roleview import Row, Tables, named, reach, visible
from finkit.tmdlread import (
    Column,
    Model,
    Permission,
    Relationship,
    Role,
    Table,
    is_field,
    read_model,
)
from helpers import LAYOUT_EDGES, LAYOUT_LINES

Small = tuple[Inputs, tuple[MapRow, ...], Layout]
ROOT = Path(__file__).resolve().parent.parent
MODEL = read_model(ROOT / "model" / "FinKit.SemanticModel" / "definition")
MAPPING = ROOT / "mapping"
ALL_ROLES = ("Payables", "ProfitAndLoss", "Receivables")
KEYS = {
    "DimAccount": "account_id",
    "FactGL": "line_id",
    "FactBudget": "budget_id",
    "DimCustomer": "customer_id",
    "DimVendor": "vendor_id",
    "FactAROpen": "invoice_id",
    "FactAPOpen": "invoice_id",
    "DimStatementLine": "line_id",
}


def fails(message: str) -> pytest.RaisesExc:
    return pytest.raises(ValueError, match="^" + re.escape(message) + "$")


def small_tables(small: Small) -> Tables:
    inputs, rows, _ = small
    files = build_tables(inputs, rows)
    files.update(extra_tables(inputs, rows, LAYOUT_LINES, LAYOUT_EDGES))
    return named(files)


def ids(tables: Tables, seen: dict[str, list[Row]], table: str) -> set[str]:
    at = tables[table][0].index(KEYS[table])
    return {row[at] for row in seen[table]}


def all_ids(tables: Tables, seen: dict[str, list[Row]]) -> dict[str, set[str]]:
    return {table: ids(tables, seen, table) for table in KEYS}


LINES = {x.line_id for x in LAYOUT_LINES}


def test_the_fixture_has_the_eleven_model_tables(small: Small) -> None:
    tables = small_tables(small)
    data = [t for t in MODEL.tables if t.group is None and not is_field(t)]
    assert sorted(tables) == sorted(t.name for t in data)
    assert len(data) == 11
    assert len(tables["FactGL"][1]) == 12
    assert len(tables["DimAccount"][1]) == 5
    assert [r.name for r in MODEL.roles] == list(ALL_ROLES)


def test_the_calculation_group_is_not_a_data_table(small: Small) -> None:
    assert "TimeCalc" in [t.name for t in MODEL.tables]
    assert "TimeCalc" not in reach(MODEL, "Payables")
    seen = visible(MODEL, small_tables(small), ("Payables",))
    assert "TimeCalc" not in seen and "FactGL" in seen


def test_the_field_parameter_is_not_a_data_table(small: Small) -> None:
    assert "MetricSelector" in [t.name for t in MODEL.tables]
    assert "MetricSelector" not in reach(MODEL, "Payables")
    seen = visible(MODEL, small_tables(small), ("Payables",))
    assert "MetricSelector" not in seen and "FactGL" in seen


def test_both_entry_points_run_the_field_parameter_checks(small: Small) -> None:
    link = Relationship(
        "MetricSelector.MetricSelector",
        "DimDate.date",
        "many",
        "one",
        "oneDirection",
        True,
    )
    model = replace(MODEL, relationships=(*MODEL.relationships, link))
    message = (
        "relationship 'MetricSelector.MetricSelector -> DimDate.date': a field "
        "parameter table cannot have a relationship. The field parameter was not "
        "run on an engine"
    )
    with fails(message):
        visible(model, small_tables(small), ("Payables",))
    with fails(message):
        reach(model, "Payables")


def test_extra_data_entries_are_left_out(small: Small) -> None:
    tables = small_tables(small)
    wanted = sorted(tables)
    tables["TimeCalc"] = (("Name",), [("Current",)])
    tables["Other"] = (("x",), [])
    assert sorted(visible(MODEL, tables, ("Payables",))) == wanted


def test_both_entry_points_run_the_calculation_group_checks(small: Small) -> None:
    model = replace(MODEL, settings=())
    message = "model: a calculation group needs discourageImplicitMeasures"
    with fails(message):
        visible(model, small_tables(small), ("Payables",))
    with fails(message):
        reach(model, "Payables")


def test_receivables_rows_by_hand(small: Small) -> None:
    tables = small_tables(small)
    seen = visible(MODEL, tables, ("Receivables",))
    assert all_ids(tables, seen) == {
        "DimAccount": {"1100"},
        "FactGL": {"JL-1", "JL-4", "JL-6", "JL-7"},
        "FactBudget": set(),
        "DimCustomer": {"C-1", "C-2"},
        "DimVendor": set(),
        "FactAROpen": {"INV-1", "INV-2"},
        "FactAPOpen": set(),
        "DimStatementLine": LINES,
    }


def test_payables_rows_by_hand(small: Small) -> None:
    tables = small_tables(small)
    seen = visible(MODEL, tables, ("Payables",))
    assert all_ids(tables, seen) == {
        "DimAccount": {"2000"},
        "FactGL": {"JL-10", "JL-11"},
        "FactBudget": set(),
        "DimCustomer": set(),
        "DimVendor": {"V-1"},
        "FactAROpen": set(),
        "FactAPOpen": {"BILL-1"},
        "DimStatementLine": LINES,
    }


def test_profit_and_loss_rows_by_hand(small: Small) -> None:
    tables = small_tables(small)
    seen = visible(MODEL, tables, ("ProfitAndLoss",))
    assert all_ids(tables, seen) == {
        "DimAccount": {"4000", "5000"},
        "FactGL": {"JL-2", "JL-8", "JL-9"},
        "FactBudget": {"B-1", "B-2"},
        "DimCustomer": set(),
        "DimVendor": set(),
        "FactAROpen": set(),
        "FactAPOpen": set(),
        "DimStatementLine": LINES,
    }


def test_tables_that_no_filter_reaches_are_returned_whole(small: Small) -> None:
    tables = small_tables(small)
    for name in ALL_ROLES:
        seen = visible(MODEL, tables, (name,))
        for table in (
            "DimDate",
            "DimStatementLine",
            "BridgeStatementLine",
            "BridgeLeaf",
        ):
            assert seen[table] == tables[table][1]
            assert len(seen[table]) > 0
    assert sorted(seen) == sorted(tables)


def test_two_roles_see_the_union_by_hand(small: Small) -> None:
    tables = small_tables(small)
    seen = visible(MODEL, tables, ("Payables", "Receivables"))
    assert all_ids(tables, seen) == {
        "DimAccount": {"1100", "2000"},
        "FactGL": {"JL-1", "JL-4", "JL-6", "JL-7", "JL-10", "JL-11"},
        "FactBudget": set(),
        "DimCustomer": {"C-1", "C-2"},
        "DimVendor": {"V-1"},
        "FactAROpen": {"INV-1", "INV-2"},
        "FactAPOpen": {"BILL-1"},
        "DimStatementLine": LINES,
    }
    assert seen == visible(MODEL, tables, ("Receivables", "Payables"))
    assert seen == visible(MODEL, tables, ("Receivables", "Payables", "Payables"))


def test_three_roles_still_hide_the_cash_account(small: Small) -> None:
    tables = small_tables(small)
    seen = visible(MODEL, tables, ALL_ROLES)
    found = all_ids(tables, seen)
    assert found["DimAccount"] == {"1100", "2000", "4000", "5000"}
    hidden = {"JL-3", "JL-5", "JL-12"}
    assert found["FactGL"] == {f"JL-{n}" for n in range(1, 13)} - hidden
    assert found["FactBudget"] == {"B-1", "B-2"}


def with_roles(*roles: Role) -> Model:
    return replace(MODEL, roles=roles)


def test_a_filter_two_relationships_away_is_followed(small: Small) -> None:
    tables = small_tables(small)
    role = Role("Lines", (Permission("DimStatementLine", '[statement] = "PL"'),))
    seen = visible(with_roles(role), tables, ("Lines",))
    found = all_ids(tables, seen)
    assert found["DimStatementLine"] == {"REVENUE", "RENT", "NET_INCOME"}
    assert found["DimAccount"] == {"4000", "5000"}
    assert found["FactGL"] == {"JL-2", "JL-8", "JL-9"}
    assert found["FactBudget"] == {"B-1", "B-2"}
    assert seen["BridgeStatementLine"] == [
        ("NET_INCOME", "RENT", "-1"),
        ("NET_INCOME", "REVENUE", "1"),
    ]
    assert seen["BridgeLeaf"] == [
        ("NET_INCOME", "RENT", "-1"),
        ("NET_INCOME", "REVENUE", "1"),
        ("RENT", "RENT", "1"),
        ("REVENUE", "REVENUE", "1"),
    ]
    assert found["FactAROpen"] == {"INV-1", "INV-2"}


def test_and_or_and_false_on_real_columns(small: Small) -> None:
    tables = small_tables(small)
    both = Role(
        "R",
        (Permission("DimAccount", '[statement] = "BS" && [normal_balance] = "DEBIT"'),),
    )
    seen = visible(with_roles(both), tables, ("R",))
    assert ids(tables, seen, "DimAccount") == {"1000", "1100"}
    either = Role(
        "R",
        (Permission("DimAccount", '[role] = "CASH" || [account_type] = "EXPENSE"'),),
    )
    seen = visible(with_roles(either), tables, ("R",))
    assert ids(tables, seen, "DimAccount") == {"1000", "5000"}
    assert ids(tables, seen, "FactGL") == {"JL-3", "JL-5", "JL-12", "JL-9"}
    nothing = Role("R", (Permission("DimAccount", "FALSE()"),))
    seen = visible(with_roles(nothing), tables, ("R",))
    assert (
        seen["DimAccount"] == [] and seen["FactGL"] == [] and seen["FactBudget"] == []
    )
    assert len(seen["FactAROpen"]) == 2


def test_a_role_without_filters_sees_every_row(small: Small) -> None:
    tables = small_tables(small)
    seen = visible(with_roles(Role("Open", ())), tables, ("Open",))
    assert seen == {name: table[1] for name, table in tables.items()}
    wide = visible(
        with_roles(Role("Open", ()), *MODEL.roles), tables, ("Open", "Payables")
    )
    assert wide == seen


def test_the_text_compare_is_exact(small: Small) -> None:
    tables = small_tables(small)
    role = Role("R", (Permission("DimAccount", '[statement] = "pl"'),))
    seen = visible(with_roles(role), tables, ("R",))
    assert seen["DimAccount"] == []
    assert len(tables["DimAccount"][1]) == 5


A = Table("A", (Column("k", "string", ""), Column("g", "string", "")), ())
B = Table(
    "B",
    (Column("id", "string", ""), Column("k", "string", ""), Column("f", "string", "")),
    (),
)
LINK = Relationship("B.k", "A.k", "many", "one", "oneDirection", True)
A_ROWS: list[Row] = [("x", "1"), ("y", "2")]
B_ROWS: list[Row] = [
    ("b1", "x", "1"),
    ("b2", "x", "2"),
    ("b3", "y", "1"),
    ("b4", "y", "2"),
]
TWO: Tables = {"A": (("k", "g"), A_ROWS), "B": (("id", "k", "f"), B_ROWS)}


def two(*roles: Role, links: tuple[Relationship, ...] = (LINK,)) -> Model:
    return Model((A, B), links, roles=roles)


def test_two_roles_are_joined_table_by_table_which_is_wider_than_the_row_union() -> (
    None
):
    first = Role("F", (Permission("A", '[k] = "x"'), Permission("B", '[f] = "1"')))
    second = Role("S", (Permission("A", '[k] = "y"'), Permission("B", '[f] = "2"')))
    model = two(first, second)
    assert visible(model, TWO, ("F",))["B"] == [("b1", "x", "1")]
    assert visible(model, TWO, ("S",))["B"] == [("b4", "y", "2")]
    assert visible(model, TWO, ("F", "S"))["B"] == B_ROWS
    assert visible(model, TWO, ("F", "S"))["A"] == A_ROWS


def test_reach_of_the_shipped_roles_by_hand() -> None:
    structure = {
        "DimDate": "open",
        "DimStatementLine": "open",
        "BridgeStatementLine": "open",
        "BridgeLeaf": "open",
    }
    ledger = {
        "DimAccount": "filter",
        "FactGL": "relationship",
        "FactBudget": "relationship",
    }
    assert reach(MODEL, "Payables") == {
        **structure,
        **ledger,
        "DimCustomer": "filter",
        "FactAROpen": "filter",
        "DimVendor": "open",
        "FactAPOpen": "open",
    }
    assert reach(MODEL, "Receivables") == {
        **structure,
        **ledger,
        "DimVendor": "filter",
        "FactAPOpen": "filter",
        "DimCustomer": "open",
        "FactAROpen": "open",
    }
    assert reach(MODEL, "ProfitAndLoss") == {
        **structure,
        **ledger,
        "DimCustomer": "filter",
        "FactAROpen": "filter",
        "DimVendor": "filter",
        "FactAPOpen": "filter",
    }


def test_a_filter_on_the_account_table_alone_leaves_the_party_tables_open() -> None:
    role = Role("OnlyAccounts", (Permission("DimAccount", '[statement] = "PL"'),))
    state = reach(with_roles(role), "OnlyAccounts")
    for table in ("FactAROpen", "FactAPOpen", "DimCustomer", "DimVendor"):
        assert state[table] == "open"
    assert state["FactGL"] == "relationship"


def test_a_filter_on_the_fact_side_does_not_reach_the_dimension() -> None:
    role = Role("R", (Permission("B", '[f] = "1"'),))
    model = two(role)
    assert reach(model, "R") == {"A": "open", "B": "filter"}
    assert visible(model, TWO, ("R",)) == {
        "A": A_ROWS,
        "B": [("b1", "x", "1"), ("b3", "y", "1")],
    }


def test_reach_follows_a_chain() -> None:
    role = Role("Lines", (Permission("DimStatementLine", "FALSE()"),))
    state = reach(with_roles(role), "Lines")
    assert state["DimStatementLine"] == "filter"
    for table in (
        "DimAccount",
        "FactGL",
        "FactBudget",
        "BridgeLeaf",
        "BridgeStatementLine",
    ):
        assert state[table] == "relationship"
    assert state["FactAROpen"] == "open" and state["DimDate"] == "open"


def test_role_name_errors(small: Small) -> None:
    tables = small_tables(small)
    with fails("give at least one role"):
        visible(MODEL, tables, ())
    with fails("role 'payables' is not in the model"):
        visible(MODEL, tables, ("Payables", "payables"))
    with fails("role 'None' is not in the model"):
        reach(MODEL, "None")
    with fails("role '\\x1b" + "n" * 75 + " ...' is not in the model"):
        reach(MODEL, "\x1b" + "n" * 200)
    with fails("filter is outside the grammar: 'TRUE()'"):
        visible(two(Role("R", (Permission("A", "TRUE()"),))), TWO, ("R",))


def test_both_entry_points_refuse_a_model_the_checks_refuse() -> None:
    twice = Role("R", (Permission("A", '[g] = "1"'), Permission("A", '[g] = "2"')))
    wrong = Role("R", (Permission("A", '[nope] = "1"'),))
    for entry in (
        lambda m: visible(m, TWO, ("R",)),
        lambda m: reach(m, "R"),
    ):
        with fails("role 'R': table 'A' appears twice"):
            entry(two(twice))
        with fails("role 'R': column 'A.nope' is not in the model"):
            entry(two(wrong))
        with fails("model: table 'A' appears twice"):
            entry(Model((A, A, B), (LINK,), roles=(Role("R", ()),)))
        with fails("model: role 'R' appears twice"):
            entry(two(Role("R", ()), Role("R", ())))


def test_data_errors() -> None:
    role = Role("R", (Permission("A", '[g] = "1"'),))
    with fails("table 'B' has no data"):
        visible(two(role), {"A": TWO["A"]}, ("R",))
    short: Tables = {**TWO, "B": (("id", "k", "f"), [("b1", "x")])}
    with fails("table 'B': a row has 2 cells, expected 3"):
        visible(two(role), short, ("R",))
    with fails("column 'A.g' is not in the data"):
        visible(two(role), {**TWO, "A": (("k",), [("x",), ("y",)])}, ("R",))
    with fails("column 'B.k' is not in the data"):
        visible(two(role), {**TWO, "B": (("id", "f"), [("b1", "1")])}, ("R",))
    lost: Tables = {**TWO, "B": (("id", "k", "f"), [("b1", "z", "1")])}
    with fails("column 'B.k': value 'z' has no row in 'A'"):
        visible(two(role), lost, ("R",))
    twice: Tables = {**TWO, "A": (("k", "g"), [("x", "1"), ("x", "2")])}
    with fails("column 'A.k' has a repeated value"):
        visible(two(role), twice, ("R",))


def test_a_missing_column_is_reported_even_when_another_role_leaves_the_table_open() -> (
    None
):
    first = Role("R", (Permission("B", '[f] = "1"'),))
    second = Role("S", (Permission("A", '[g] = "1"'),))
    bad: Tables = {**TWO, "A": (("k",), [("x",), ("y",)])}
    with fails("column 'A.g' is not in the data"):
        visible(two(first, second), bad, ("R", "S"))


def test_a_key_with_no_dimension_row_is_not_checked_when_nothing_is_hidden() -> None:
    lost: Tables = {**TWO, "B": (("id", "k", "f"), [("b1", "z", "1")])}
    role = Role("R", (Permission("B", '[f] = "1"'),))
    assert visible(two(role), lost, ("R",))["B"] == [("b1", "z", "1")]


@pytest.mark.parametrize(
    "link",
    [
        replace(LINK, direction="bothDirections"),
        replace(LINK, from_cardinality="one"),
        replace(LINK, to_cardinality="many"),
    ],
)
def test_other_relationship_shapes_are_refused(link: Relationship) -> None:
    role = Role("R", (Permission("A", '[g] = "1"'),))
    message = (
        "relationship 'B.k -> A.k': only many to one, single direction "
        "relationships are followed"
    )
    with fails(message):
        visible(two(role, links=(link,)), TWO, ("R",))
    with fails(message):
        reach(two(role, links=(link,)), "R")


def test_an_inactive_relationship_is_not_followed() -> None:
    role = Role("R", (Permission("A", '[g] = "1"'),))
    model = two(role, links=(replace(LINK, active=False, direction="bothDirections"),))
    assert visible(model, TWO, ("R",)) == {"A": [("x", "1")], "B": B_ROWS}
    assert reach(model, "R") == {"A": "filter", "B": "open"}


def test_a_relationship_to_a_missing_table_is_refused() -> None:
    role = Role("R", (Permission("A", '[g] = "1"'),))
    link = replace(LINK, to_column="C.k")
    with fails("relationship 'B.k -> C.k': table is not in the model"):
        visible(two(role, links=(link,)), TWO, ("R",))
    with fails("relationship 'Z.k -> A.k': table is not in the model"):
        visible(two(role, links=(replace(LINK, from_column="Z.k"),)), TWO, ("R",))


def test_a_cycle_of_relationships_ends() -> None:
    back = Relationship("A.k", "B.k", "many", "one", "oneDirection", True)
    role = Role("R", (Permission("A", '[g] = "1"'),))
    data: Tables = {
        "A": (("k", "g"), [("x", "1"), ("y", "2")]),
        "B": (("id", "k", "f"), [("b1", "x", "1"), ("b2", "y", "2")]),
    }
    seen = visible(two(role, links=(LINK, back)), data, ("R",))
    assert seen == {"A": [("x", "1")], "B": [("b1", "x", "1")]}
    assert reach(two(role, links=(LINK, back)), "R") == {
        "A": "filter",
        "B": "relationship",
    }


def test_a_long_chain_of_tables_listed_backwards_is_fast() -> None:
    count, size = 200, 50
    column = (Column("k", "string", ""),)
    tables = tuple(Table(f"T{n}", column, ()) for n in range(count))
    links = tuple(
        Relationship(f"T{n + 1}.k", f"T{n}.k", "many", "one", "oneDirection", True)
        for n in reversed(range(count - 1))
    )
    assert links[0].to_column == f"T{count - 2}.k"
    role = Role("R", (Permission("T0", '[k] = "k1"'),))
    model = Model(tables, links, roles=(role,))
    rows: list[Row] = [(f"k{i}",) for i in range(size)]
    data: Tables = {t.name: (("k",), rows) for t in tables}
    start = time.process_time()
    seen = visible(model, data, ("R",))
    state = reach(model, "R")
    assert time.process_time() - start < 5
    assert all(seen[t.name] == [("k1",)] for t in tables)
    assert state["T0"] == "filter" and state[f"T{count - 1}"] == "relationship"


VALUES = st.sampled_from(["1", "2", "3"])
KEY_LIST = st.lists(st.sampled_from(["x", "y", "z", "w"]), unique=True, max_size=4)
Rule = tuple[str, list[tuple[int, str]]] | None
RULES: st.SearchStrategy[Rule] = st.one_of(
    st.none(),
    st.just(("||", [])),
    st.tuples(
        st.sampled_from(["&&", "||"]),
        st.lists(st.tuples(st.integers(0, 1), VALUES), min_size=1, max_size=3),
    ),
)
A_NAMES = ("g", "h")
B_NAMES = ("f", "e")


def rule_text(rule: Rule, names: tuple[str, str]) -> str:
    assert rule is not None
    if not rule[1]:
        return "FALSE()"
    return f" {rule[0]} ".join(f'[{names[i]}] = "{v}"' for i, v in rule[1])


def passes(rule: Rule, cells: tuple[str, str]) -> bool:
    if rule is None:
        return True
    hits = 0
    for at, value in rule[1]:
        if cells[at] == value:
            hits += 1
    return hits == len(rule[1]) > 0 if rule[0] == "&&" else hits > 0


def make_role(name: str, a_rule: Rule, b_rule: Rule) -> Role:
    found = []
    if a_rule is not None:
        found.append(Permission("A", rule_text(a_rule, A_NAMES)))
    if b_rule is not None:
        found.append(Permission("B", rule_text(b_rule, B_NAMES)))
    return Role(name, tuple(found))


WIDE_A = Table("A", tuple(Column(c, "string", "") for c in ("k", "g", "h")), ())
WIDE_B = Table("B", tuple(Column(c, "string", "") for c in ("id", "k", "f", "e")), ())


@st.composite
def cases(draw: st.DrawFn) -> tuple[Tables, list[tuple[Rule, Rule]]]:
    keys = draw(KEY_LIST)
    a_rows: list[Row] = [(k, draw(VALUES), draw(VALUES)) for k in keys]
    b_rows: list[Row] = []
    if keys:
        picks = draw(
            st.lists(st.tuples(st.sampled_from(keys), VALUES, VALUES), max_size=8)
        )
        b_rows = [(f"b{n}", k, f, e) for n, (k, f, e) in enumerate(picks)]
    data: Tables = {
        "A": (("k", "g", "h"), a_rows),
        "B": (("id", "k", "f", "e"), b_rows),
    }
    rules = draw(st.lists(st.tuples(RULES, RULES), min_size=1, max_size=3))
    return data, rules


@given(cases())
def test_visible_agrees_with_a_naive_reference(
    case: tuple[Tables, list[tuple[Rule, Rule]]],
) -> None:
    data, rules = case
    roles = tuple(make_role(f"R{n}", a, b) for n, (a, b) in enumerate(rules))
    model = Model((WIDE_A, WIDE_B), (LINK,), roles=roles)
    seen = visible(model, data, tuple(r.name for r in roles))
    a_expected = [
        row
        for row in data["A"][1]
        if any(passes(a, (row[1], row[2])) for a, _ in rules)
    ]
    a_keys = {row[0] for row in a_expected}
    b_expected = [
        row
        for row in data["B"][1]
        if any(passes(b, (row[2], row[3])) for _, b in rules) and row[1] in a_keys
    ]
    assert seen == {"A": a_expected, "B": b_expected}
    event(f"A hidden {len(a_expected) < len(data['A'][1])}")
    event(f"B hidden {len(b_expected) < len(data['B'][1])}")
    for role in roles:
        alone = visible(model, data, (role.name,))
        for table in ("A", "B"):
            assert set(alone[table]) <= set(seen[table])
            assert set(seen[table]) <= set(data[table][1])


@given(cases())
def test_filters_on_one_table_give_the_exact_row_union(
    case: tuple[Tables, list[tuple[Rule, Rule]]],
) -> None:
    data, rules = case
    roles = tuple(make_role(f"R{n}", a, None) for n, (a, _) in enumerate(rules))
    model = Model((WIDE_A, WIDE_B), (LINK,), roles=roles)
    together = visible(model, data, tuple(r.name for r in roles))
    for table in ("A", "B"):
        union: set[Row] = set()
        for role in roles:
            union |= set(visible(model, data, (role.name,))[table])
        assert set(together[table]) == union
        assert together[table] == [row for row in data[table][1] if row in union]


@given(cases(), st.tuples(st.integers(0, 1), VALUES))
def test_a_longer_and_never_adds_rows_and_a_longer_or_never_removes_them(
    case: tuple[Tables, list[tuple[Rule, Rule]]], extra: tuple[int, str]
) -> None:
    data, rules = case
    rule = rules[0][0]
    if rule is None or not rule[1]:
        return
    longer: Rule = (rule[0], [*rule[1], extra])
    model = Model(
        (WIDE_A, WIDE_B),
        (LINK,),
        roles=(make_role("Short", rule, None), make_role("Long", longer, None)),
    )
    short = visible(model, data, ("Short",))
    long = visible(model, data, ("Long",))
    for table in ("A", "B"):
        if rule[0] == "&&":
            assert set(long[table]) <= set(short[table])
        else:
            assert set(short[table]) <= set(long[table])


@given(
    st.lists(st.lists(st.text(max_size=3), max_size=4).map(tuple), max_size=4),
    st.sampled_from(['[g] = "1"', "FALSE()", "TRUE()", '[k] = "x" || [zz] = "1"']),
)
def test_visible_on_random_rows_raises_only_value_error(
    rows: list[Row], rule: str
) -> None:
    model = two(Role("R", (Permission("A", rule),)))
    data: Tables = {"A": (("k", "g"), rows), "B": TWO["B"]}
    try:
        seen = visible(model, data, ("R",))
    except ValueError as e:
        event(str(e)[:20])
        return
    event("read")
    assert set(seen["A"]) <= set(rows)


@pytest.fixture(scope="module")
def sample(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Tables]:
    source = tmp_path_factory.mktemp("synthbiz-roles")
    write_dataset(
        generate(Params(seed=42, months=12, budget_and_cash_flow=True)), source
    )
    inputs = load_inputs(source)
    rows = load_statement_map(MAPPING / "statement_map.csv")
    files = build_tables(inputs, rows)
    lines = load_layout(MAPPING / "layout.csv")
    edges = load_bridge(MAPPING / "bridge.csv")
    files.update(extra_tables(inputs, rows, lines, edges))
    return source, named(files)


def raw(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


@pytest.mark.parametrize(
    ("name", "role"), [("Payables", "AP_CONTROL"), ("Receivables", "AR_CONTROL")]
)
def test_control_account_roles_on_a_generated_ledger(
    sample: tuple[Path, Tables], name: str, role: str
) -> None:
    source, tables = sample
    accounts = {
        x["account_id"]
        for x in raw(source / "chart_of_accounts.csv")
        if x["role"] == role
    }
    lines = {
        x["line_id"]
        for x in raw(source / "journal_lines.csv")
        if x["account_id"] in accounts
    }
    budget = {
        x["budget_id"]
        for x in raw(source / "budget_lines.csv")
        if x["account_id"] in accounts
    }
    seen = visible(MODEL, tables, (name,))
    assert ids(tables, seen, "DimAccount") == accounts
    assert ids(tables, seen, "FactGL") == lines
    assert ids(tables, seen, "FactBudget") == budget
    assert len(accounts) > 0 and len(lines) > 0
    assert len(seen["FactGL"]) == len(lines) < len(tables["FactGL"][1])
    hidden, shown = (
        ("FactAROpen", "FactAPOpen")
        if name == "Payables"
        else ("FactAPOpen", "FactAROpen")
    )
    assert seen[hidden] == [] and len(tables[hidden][1]) > 0
    assert seen[shown] == tables[shown][1] and len(seen[shown]) > 0


def test_profit_and_loss_role_on_a_generated_ledger(
    sample: tuple[Path, Tables],
) -> None:
    source, tables = sample
    accounts = {
        x["account_id"]
        for x in raw(source / "chart_of_accounts.csv")
        if x["account_type"] in ("REVENUE", "EXPENSE")
    }
    journal = raw(source / "journal_lines.csv")
    lines = {x["line_id"] for x in journal if x["account_id"] in accounts}
    seen = visible(MODEL, tables, ("ProfitAndLoss",))
    assert ids(tables, seen, "DimAccount") == accounts
    assert ids(tables, seen, "FactGL") == lines
    assert 0 < len(lines) < len(journal)
    budget = raw(source / "budget_lines.csv")
    assert len(seen["FactBudget"]) == len(
        [x for x in budget if x["account_id"] in accounts]
    )
    assert len(seen["FactBudget"]) > 0
    for table in ("FactAROpen", "FactAPOpen", "DimCustomer", "DimVendor"):
        assert seen[table] == [] and len(tables[table][1]) > 0
    at = tables["FactGL"][0].index("amount_cents")
    total = sum(int(row[at]) for row in seen["FactGL"])
    expected = sum(
        int(x["debit_cents"]) - int(x["credit_cents"])
        for x in journal
        if x["account_id"] in accounts
    )
    assert total == expected != 0


def test_all_three_roles_on_a_generated_ledger_hide_only_other_accounts(
    sample: tuple[Path, Tables],
) -> None:
    source, tables = sample
    chart = raw(source / "chart_of_accounts.csv")
    kept = {
        x["account_id"]
        for x in chart
        if x["role"] in ("AP_CONTROL", "AR_CONTROL")
        or x["account_type"] in ("REVENUE", "EXPENSE")
    }
    seen = visible(MODEL, tables, ALL_ROLES)
    assert ids(tables, seen, "DimAccount") == kept
    assert 0 < len(kept) < len(chart)
    for table in ("FactAROpen", "FactAPOpen", "DimCustomer", "DimVendor"):
        assert seen[table] == tables[table][1]
