"""Cardinality counts."""

from finkit.build import Table
from finkit.tmdlread import Model, Relationship, is_field

Tables = dict[str, Table]


def _values(tables: Tables, end: str) -> list[str]:
    name, column = end.split(".", 1)
    header, rows = tables[f"{name}.csv"]
    index = header.index(column)
    return [r[index] for r in rows]


def column_counts(table: Table) -> list[tuple[str, int]]:
    header, rows = table
    return [(name, len({r[i] for r in rows})) for i, name in enumerate(header)]


def relationship_counts(
    link: Relationship, tables: Tables
) -> tuple[int, int, int, int, int]:
    many = _values(tables, link.from_column)
    one = _values(tables, link.to_column)
    used = set(many)
    return len(many), len(used), len(one), len(set(one)), len(used - set(one))


def add_computed(tables: Tables) -> Tables:
    result = dict(tables)
    header, rows = tables["DimDate.csv"]
    year, month = header.index("year"), header.index("month")
    result["DimDate.csv"] = (
        (*header, "fiscal_year", "fiscal_month"),
        [(*r, r[year], r[month]) for r in rows],
    )
    header, rows = tables["FactBudget.csv"]
    period = header.index("period")
    result["FactBudget.csv"] = (
        (*header, "period_start"),
        [(*r, f"{r[period]}-01") for r in rows],
    )
    return result


def column_table(model: Model, tables: Tables) -> str:
    lines = ["| Table | Rows | Distinct values per column |", "| --- | --- | --- |"]
    for t in model.tables:
        if t.group is not None or is_field(t):
            continue
        data = tables[f"{t.name}.csv"]
        counts = ", ".join(f"{name} {n}" for name, n in column_counts(data))
        lines.append(f"| {t.name} | {len(data[1])} | {counts} |")
    return "\n".join(lines) + "\n"


def relationship_table(model: Model, tables: Tables) -> str:
    lines = [
        "| Many side | One side | Many rows | Keys used | One rows "
        "| One distinct | Keys with no match |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for link in model.relationships:
        counts = " | ".join(str(x) for x in relationship_counts(link, tables))
        lines.append(f"| {link.from_column} | {link.to_column} | {counts} |")
    return "\n".join(lines) + "\n"
