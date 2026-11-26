"""Calculation items."""

import re
from dataclasses import dataclass

MAX_EXPRESSION = 1000
MAX_FORMAT = 100
SELECTED = "SELECTEDMEASURE()"
CALCULATE = f"CALCULATE({SELECTED}, "
DIVIDE = "DIVIDE("
MINUS = " - "
CURRENT = "current"
YTD = "ytd"
SHIFT = "shift"
UNIT_MONTHS = {"MONTH": 1, "QUARTER": 3, "YEAR": 12}
FORMAT_STRINGS = (
    '"0%"',
    '"0.0%"',
    '"0.00%"',
    '"#,0"',
    '"#,0.00"',
    "SELECTEDMEASUREFORMATSTRING()",
)
COLUMN = r"([A-Za-z_][A-Za-z0-9_]*)\[([A-Za-z_][A-Za-z0-9_]*)\]"
WINDOW_RE = re.compile(rf"(DATESYTD|SAMEPERIODLASTYEAR)\({COLUMN}\)\)")
DATEADD_RE = re.compile(
    rf"DATEADD\({COLUMN}, (-?[1-9][0-9]{{0,2}}), (MONTH|QUARTER|YEAR)\)\)"
)


def _cut(text: str, limit: int = 80) -> str:
    return text if len(text) <= limit else text[: limit - 4] + " ..."


@dataclass(frozen=True)
class Term:
    window: str
    months: int = 0
    column: tuple[str, str] | None = None


@dataclass(frozen=True)
class Calc:
    first: Term
    minus: Term | None = None
    over: Term | None = None


class _Reader:
    def __init__(self, text: str) -> None:
        self.text = text
        self.at = 0

    def fail(self) -> ValueError:
        rest = ascii(_cut(self.text[self.at :], 40))
        return ValueError(
            f"calculation expression is outside the grammar at position "
            f"{self.at + 1}: {rest}"
        )

    def take(self, word: str) -> bool:
        if not self.text.startswith(word, self.at):
            return False
        self.at += len(word)
        return True

    def need(self, word: str) -> None:
        if not self.take(word):
            raise self.fail()

    def match(self, pattern: re.Pattern[str]) -> re.Match[str] | None:
        found = pattern.match(self.text, self.at)
        if found is not None:
            self.at = found.end()
        return found

    def term(self) -> Term:
        if self.take(SELECTED):
            return Term(CURRENT)
        self.need(CALCULATE)
        window = self.match(WINDOW_RE)
        if window is not None:
            column = (window.group(2), window.group(3))
            if window.group(1) == "DATESYTD":
                return Term(YTD, 0, column)
            return Term(SHIFT, -12, column)
        added = self.match(DATEADD_RE)
        if added is None:
            raise self.fail()
        months = int(added.group(3)) * UNIT_MONTHS[added.group(4)]
        return Term(SHIFT, months, (added.group(1), added.group(2)))

    def calc(self) -> Calc:
        if not self.take(DIVIDE):
            return Calc(self.term())
        first = self.term()
        minus = self.term() if self.take(MINUS) else None
        self.need(", ")
        over = self.term()
        self.need(")")
        return Calc(first, minus, over)


def parse_calculation(text: str) -> Calc:
    if len(text) > MAX_EXPRESSION:
        raise ValueError(
            f"calculation expression is longer than {MAX_EXPRESSION} characters"
        )
    reader = _Reader(text)
    found = reader.calc()
    if reader.at != len(text):
        raise reader.fail()
    return found


def columns_of(calc: Calc) -> tuple[tuple[str, str], ...]:
    terms = (calc.first, calc.minus, calc.over)
    return tuple(t.column for t in terms if t is not None and t.column is not None)


def check_format_string(text: str) -> None:
    if len(text) > MAX_FORMAT:
        raise ValueError(f"format string is longer than {MAX_FORMAT} characters")
    if text not in FORMAT_STRINGS:
        raise ValueError(f"format string is outside the grammar: {ascii(_cut(text))}")
