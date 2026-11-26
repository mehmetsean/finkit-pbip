import re
import time

import pytest
from hypothesis import event, given
from hypothesis import strategies as st

from finkit.calcgroup import (
    FORMAT_STRINGS,
    MAX_EXPRESSION,
    Calc,
    Term,
    check_format_string,
    columns_of,
    parse_calculation,
)

S = "SELECTEDMEASURE()"
COL = ("DimDate", "date")
YTD = f"CALCULATE({S}, DATESYTD(DimDate[date]))"
PY = f"CALCULATE({S}, SAMEPERIODLASTYEAR(DimDate[date]))"


def fails(message: str) -> pytest.RaisesExc:
    return pytest.raises(ValueError, match=f"^{re.escape(message)}$")


def outside(position: int, rest: str) -> pytest.RaisesExc:
    return fails(
        f"calculation expression is outside the grammar at position {position}: {rest}"
    )


def test_the_forms_by_hand() -> None:
    assert parse_calculation(S) == Calc(Term("current"))
    assert parse_calculation(YTD) == Calc(Term("ytd", 0, COL))
    assert parse_calculation(PY) == Calc(Term("shift", -12, COL))
    assert parse_calculation(f"DIVIDE({S} - {PY}, {PY})") == Calc(
        Term("current"), Term("shift", -12, COL), Term("shift", -12, COL)
    )
    assert parse_calculation(f"DIVIDE({YTD}, {S})") == Calc(
        Term("ytd", 0, COL), None, Term("current")
    )


@pytest.mark.parametrize(
    ("amount", "unit", "months"),
    [
        ("-1", "MONTH", -1),
        ("2", "MONTH", 2),
        ("-1", "QUARTER", -3),
        ("-2", "YEAR", -24),
        ("999", "MONTH", 999),
    ],
)
def test_dateadd_forms(amount: str, unit: str, months: int) -> None:
    text = f"CALCULATE({S}, DATEADD(DimDate[date], {amount}, {unit}))"
    assert parse_calculation(text) == Calc(Term("shift", months, COL))


@pytest.mark.parametrize(
    "inner",
    [
        "DATEADD(DimDate[date], 0, MONTH)",
        "DATEADD(DimDate[date], -01, MONTH)",
        "DATEADD(DimDate[date], 1000, MONTH)",
        "DATEADD(DimDate[date], +1, MONTH)",
        "DATEADD(DimDate[date], -1, DAY)",
        "DATEADD(DimDate[date], -1, month)",
        "DATEADD(DimDate[date],-1, MONTH)",
        'DATESYTD(DimDate[date], "06-30")',
        "DATESMTD(DimDate[date])",
        "DATESYTD('DimDate'[date])",
        "DATESYTD([date])",
        "datesytd(DimDate[date])",
        "REMOVEFILTERS(DimDate)",
        "DATESYTD(DimDate[date]), ALL()",
    ],
)
def test_other_time_filters_are_refused(inner: str) -> None:
    with outside(30, ascii(f"{inner})")):
        parse_calculation(f"CALCULATE({S}, {inner})")


def test_positions_and_rest_in_the_error() -> None:
    with outside(1, "''"):
        parse_calculation("")
    with outside(1, "'[Actual]'"):
        parse_calculation("[Actual]")
    with outside(18, "' '"):
        parse_calculation(S + " ")
    with outside(18, "' - SELECTEDMEASURE()'"):
        parse_calculation(f"{S} - {S}")
    with outside(30, "'DATESMTD(DimDate[date]))'"):
        parse_calculation(f"CALCULATE({S}, DATESMTD(DimDate[date]))")
    with outside(1, "'CALCULATE(SUM(FactGL[amount_cents]), ...'"):
        parse_calculation(
            "CALCULATE(SUM(FactGL[amount_cents]), DATESYTD(DimDate[date]))"
        )


@pytest.mark.parametrize(
    ("text", "position", "rest"),
    [
        (f"DIVIDE({S}, {S}, 0)", 44, ", 0)"),
        (f"DIVIDE({S})", 25, ")"),
        (f"DIVIDE({S},{S})", 25, f",{S})"),
        (f"DIVIDE({S}, {S} - {S})", 44, f" - {S})"),
        (f"DIVIDE({S} - {S} - {S}, {S})", 45, f" - {S}, {S})"),
        (f"DIVIDE({S} + {S}, {S})", 25, f" + {S}, {S})"),
        (f"DIVIDE({S}-{S}, {S})", 25, f"-{S}, {S})"),
        (
            f"DIVIDE(DIVIDE({S}, {S}), {S})",
            8,
            "DIVIDE(SELECTEDMEASURE(), SELECTEDME ...",
        ),
        (f"DIVIDE({S}, {S}))", 45, ")"),
        (f"DIVIDE({S}, {S}", 44, ""),
        (f"{S}\n", 18, "\n"),
        (f"  {S}", 1, f"  {S}"),
        ("BLANK()", 1, "BLANK()"),
    ],
)
def test_other_expressions_are_refused(text: str, position: int, rest: str) -> None:
    with outside(position, ascii(rest)):
        parse_calculation(text)


def test_the_size_limit_is_exact() -> None:
    with outside(1, ascii("x" * 36 + " ...")):
        parse_calculation("x" * MAX_EXPRESSION)
    with fails(f"calculation expression is longer than {MAX_EXPRESSION} characters"):
        parse_calculation("x" * (MAX_EXPRESSION + 1))


def test_long_hostile_text_is_fast() -> None:
    texts = [
        "DIVIDE(" * 140,
        "CALCULATE(SELECTEDMEASURE(), " * 34,
        "CALCULATE(SELECTEDMEASURE(), DATEADD(" + "a" * 900,
        "CALCULATE(SELECTEDMEASURE(), DATESYTD(a[" + "a" * 900,
    ]
    places = [8, 30, 30, 30]
    start = time.process_time()
    for _ in range(200):
        for text, at in zip(texts, places, strict=True):
            with outside(at, ascii(text[at - 1 : at + 35] + " ...")):
                parse_calculation(text)
    assert time.process_time() - start < 5


def test_columns_of_lists_every_time_column() -> None:
    assert columns_of(parse_calculation(S)) == ()
    assert columns_of(parse_calculation(f"DIVIDE({YTD} - {S}, {PY})")) == (COL, COL)


@pytest.mark.parametrize("text", FORMAT_STRINGS)
def test_accepted_format_strings(text: str) -> None:
    check_format_string(text)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "0.0%",
        '"0.000%"',
        '"0.0%" ',
        'SELECTEDMEASUREFORMATSTRING() & "%"',
        'IF(TRUE(), "0%", "#,0")',
    ],
)
def test_other_format_strings_are_refused(text: str) -> None:
    with fails(f"format string is outside the grammar: {ascii(text)}"):
        check_format_string(text)


def test_the_format_size_limit() -> None:
    with fails("format string is longer than 100 characters"):
        check_format_string("x" * 101)
    with fails(f"format string is outside the grammar: {ascii('x' * 76 + ' ...')}"):
        check_format_string("x" * 100)


names = st.from_regex(r"[A-Za-z_][A-Za-z0-9_]{0,8}", fullmatch=True)


@st.composite
def terms(draw: st.DrawFn) -> tuple[str, Term]:
    kind = draw(st.sampled_from(["current", "ytd", "prior", "add"]))
    if kind == "current":
        return S, Term("current")
    table, column = draw(names), draw(names)
    ref = f"{table}[{column}]"
    if kind == "ytd":
        return f"CALCULATE({S}, DATESYTD({ref}))", Term("ytd", 0, (table, column))
    if kind == "prior":
        text = f"CALCULATE({S}, SAMEPERIODLASTYEAR({ref}))"
        return text, Term("shift", -12, (table, column))
    amount = draw(st.integers(-999, 999).filter(bool))
    unit, size = draw(st.sampled_from([("MONTH", 1), ("QUARTER", 3), ("YEAR", 12)]))
    text = f"CALCULATE({S}, DATEADD({ref}, {amount}, {unit}))"
    return text, Term("shift", amount * size, (table, column))


@given(terms(), st.one_of(st.none(), terms()), st.one_of(st.none(), terms()))
def test_built_expressions_are_read_back(
    first: tuple[str, Term],
    minus: tuple[str, Term] | None,
    over: tuple[str, Term] | None,
) -> None:
    if over is None:
        event("plain")
        assert parse_calculation(first[0]) == Calc(first[1])
        return
    event("divide")
    top = first[0] if minus is None else f"{first[0]} - {minus[0]}"
    wanted = Calc(first[1], None if minus is None else minus[1], over[1])
    assert parse_calculation(f"DIVIDE({top}, {over[0]})") == wanted


@given(terms(), st.data())
def test_any_cut_of_a_valid_expression_is_refused(
    term: tuple[str, Term], data: st.DataObject
) -> None:
    text = term[0]
    cut = data.draw(st.integers(0, len(text) - 1))
    short = text[:cut]
    with pytest.raises(ValueError) as caught:
        parse_calculation(short)
    shown = str(caught.value)
    head = "calculation expression is outside the grammar at position "
    assert shown.startswith(head)
    at = int(shown.removeprefix(head).split(":")[0])
    assert shown == f"{head}{at}: {ascii(short[at - 1 : at + 39])}"


TIME = r"[A-Za-z_][A-Za-z0-9_]*\[[A-Za-z_][A-Za-z0-9_]*\]"
NAIVE_FILTER = (
    rf"(?:(?:DATESYTD|SAMEPERIODLASTYEAR)\({TIME}\)"
    rf"|DATEADD\({TIME}, -?[1-9][0-9]?[0-9]?, (?:MONTH|QUARTER|YEAR)\))"
)
NAIVE_TERM = (
    r"(?:SELECTEDMEASURE\(\)"
    rf"|CALCULATE\(SELECTEDMEASURE\(\), {NAIVE_FILTER}\))"
)
NAIVE = re.compile(
    rf"{NAIVE_TERM}|DIVIDE\({NAIVE_TERM}(?: - {NAIVE_TERM})?, {NAIVE_TERM}\)"
)


def accepted(text: str) -> bool:
    try:
        parse_calculation(text)
    except ValueError as e:
        assert str(e).startswith("calculation expression is ")
        return False
    return True


@given(
    terms(),
    terms(),
    st.sampled_from(["{0}", "DIVIDE({0}, {1})", "DIVIDE({0} - {1}, {0})"]),
    st.data(),
)
def test_the_parser_agrees_with_a_naive_pattern_on_damaged_text(
    first: tuple[str, Term],
    second: tuple[str, Term],
    shape: str,
    data: st.DataObject,
) -> None:
    text = shape.format(first[0], second[0])
    at = data.draw(st.integers(0, len(text)))
    size = data.draw(st.integers(0, 2))
    extra = data.draw(st.text(alphabet=" ()-,0129[]_aAMY", max_size=2))
    damaged = text[:at] + extra + text[at + size :]
    wanted = NAIVE.fullmatch(damaged) is not None
    event(f"accepted {wanted}")
    assert accepted(damaged) == wanted


@given(st.text(max_size=200))
def test_any_text_is_read_or_refused_with_a_value_error(text: str) -> None:
    assert accepted(text) == (NAIVE.fullmatch(text) is not None)
