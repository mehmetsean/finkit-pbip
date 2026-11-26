"""Role filters."""

import re
from collections.abc import Mapping
from dataclasses import dataclass

NO_ROWS = "FALSE()"
TERM_RE = re.compile(r'\[([A-Za-z_][A-Za-z0-9_]*)\] = "([A-Za-z0-9_]+)"')
JOINERS = ("&&", "||")


def _cut(text: str, limit: int = 80) -> str:
    return text if len(text) <= limit else text[: limit - 4] + " ..."


@dataclass(frozen=True)
class Filter:
    joiner: str
    terms: tuple[tuple[str, str], ...]


def _terms(text: str, joiner: str) -> tuple[tuple[str, str], ...] | None:
    terms: list[tuple[str, str]] = []
    for part in text.split(f" {joiner} "):
        found = TERM_RE.fullmatch(part)
        if found is None:
            return None
        terms.append((found.group(1), found.group(2)))
    return tuple(terms)


def parse_filter(text: str) -> Filter:
    if text == NO_ROWS:
        return Filter("||", ())
    for joiner in JOINERS:
        terms = _terms(text, joiner)
        if terms is not None:
            return Filter(joiner, terms)
    raise ValueError(f"filter is outside the grammar: {ascii(_cut(text))}")


def matches(rule: Filter, row: Mapping[str, str]) -> bool:
    hits = [row[column] == value for column, value in rule.terms]
    return all(hits) if rule.joiner == "&&" else any(hits)
