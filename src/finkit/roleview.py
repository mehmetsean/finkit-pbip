"""Role rows."""

from finkit.readfile import cut
from finkit.rolefilter import Filter, matches, parse_filter
from finkit.tmdlread import (
    Model,
    Role,
    check_calc_groups,
    check_field_parameters,
    check_roles,
    check_unique,
    is_field,
    split_end,
)

Row = tuple[str, ...]
Table = tuple[tuple[str, ...], list[Row]]
Tables = dict[str, Table]
Link = tuple[str, str, str, str]

OPEN = "open"
FILTER = "filter"
RELATIONSHIP = "relationship"


def _cut(text: str) -> str:
    return ascii(cut(text))


def _data_tables(model: Model) -> list[str]:
    return [t.name for t in model.tables if t.group is None and not is_field(t)]


def named(files: Tables) -> Tables:
    return {name.removesuffix(".csv"): table for name, table in files.items()}


def _pick(model: Model, names: tuple[str, ...]) -> list[Role]:
    check_unique(model)
    check_roles(model)
    check_calc_groups(model)
    check_field_parameters(model)
    if not names:
        raise ValueError("give at least one role")
    known = {role.name: role for role in model.roles}
    for name in names:
        if name not in known:
            raise ValueError(f"role {_cut(name)} is not in the model")
    return [known[name] for name in names]


def _links(model: Model) -> list[Link]:
    tables = {t.name for t in model.tables}
    links: list[Link] = []
    for r in model.relationships:
        shown = _cut(f"{r.from_column} -> {r.to_column}")
        if not r.active:
            continue
        shape = (r.from_cardinality, r.to_cardinality, r.direction)
        if shape != ("many", "one", "oneDirection"):
            raise ValueError(
                f"relationship {shown}: only many to one, single direction "
                "relationships are followed"
            )
        source, source_column = split_end(r.from_column)
        target, target_column = split_end(r.to_column)
        if source not in tables or target not in tables:
            raise ValueError(f"relationship {shown}: table is not in the model")
        links.append((source, source_column, target, target_column))
    return links


def _index(tables: Tables, table: str, column: str) -> int:
    header = tables[table][0]
    if column not in header:
        raise ValueError(f"column {_cut(table + '.' + column)} is not in the data")
    return header.index(column)


def _check_data(model: Model, tables: Tables) -> None:
    for name in _data_tables(model):
        if name not in tables:
            raise ValueError(f"table {_cut(name)} has no data")
        header, rows = tables[name]
        for row in rows:
            if len(row) != len(header):
                raise ValueError(
                    f"table {_cut(name)}: a row has {len(row)} cells, "
                    f"expected {len(header)}"
                )


def _direct(roles: list[Role], name: str, tables: Tables) -> list[Row]:
    header, rows = tables[name]
    rules: list[Filter] = []
    open_role = False
    for role in roles:
        filters = {p.table: p.filter for p in role.permissions}
        if name not in filters:
            open_role = True
        else:
            rules.append(parse_filter(filters[name]))
    for rule in rules:
        for column, _ in rule.terms:
            _index(tables, name, column)
    if open_role:
        return list(rows)
    kept: list[Row] = []
    for row in rows:
        cells = dict(zip(header, row, strict=True))
        if any(matches(rule, cells) for rule in rules):
            kept.append(row)
    return kept


def _through(link: Link, tables: Tables, seen: dict[str, list[Row]]) -> list[Row]:
    source, source_column, target, target_column = link
    i = _index(tables, source, source_column)
    j = _index(tables, target, target_column)
    every = {row[j] for row in tables[target][1]}
    if len(every) != len(tables[target][1]):
        raise ValueError(
            f"column {_cut(target + '.' + target_column)} has a repeated value"
        )
    for row in tables[source][1]:
        if row[i] not in every:
            raise ValueError(
                f"column {_cut(source + '.' + source_column)}: value "
                f"{_cut(row[i])} has no row in {_cut(target)}"
            )
    kept = {row[j] for row in seen[target]}
    return [row for row in seen[source] if row[i] in kept]


def visible(
    model: Model, tables: Tables, names: tuple[str, ...]
) -> dict[str, list[Row]]:
    roles = _pick(model, names)
    links = _links(model)
    _check_data(model, tables)
    seen = {name: _direct(roles, name, tables) for name in _data_tables(model)}
    changed = True
    while changed:
        changed = False
        for link in links:
            source, target = link[0], link[2]
            if len(seen[target]) == len(tables[target][1]):
                continue
            rows = _through(link, tables, seen)
            if len(rows) != len(seen[source]):
                seen[source] = rows
                changed = True
    return seen


def reach(model: Model, name: str) -> dict[str, str]:
    role = _pick(model, (name,))[0]
    links = _links(model)
    state = {name: OPEN for name in _data_tables(model)}
    for p in role.permissions:
        state[p.table] = FILTER
    changed = True
    while changed:
        changed = False
        for source, _, target, _ in links:
            if state[source] == OPEN and state[target] != OPEN:
                state[source] = RELATIONSHIP
                changed = True
    return state
