import re
import time

import pytest
from hypothesis import event, given
from hypothesis import strategies as st

from finkit.fieldparam import (
    MAX_LABEL,
    MAX_LINE,
    MAX_ROWS,
    FieldRow,
    parse_rows,
    row_text,
)

NOTE = ". The field parameter was not run on an engine"


def fails(message: str) -> pytest.RaisesExc:
    return pytest.raises(ValueError, match=f"^{re.escape(message + NOTE)}$")


def line(label: str, order: int | str, measure: str = "", comma: str = "") -> str:
    shown = measure or f"{label} m"
    return f"    (\"{label}\", NAMEOF('T'[{shown}]), {order}){comma}"


def block(*rows: str) -> str:
    return "\n".join(["{", *rows, "}"])


def test_rows_by_hand() -> None:
    text = block(
        "    (\"Actual\", NAMEOF('DimStatementLine'[Actual]), 0),",
        "    (\"Change 2\", NAMEOF('My Table'[Variance Percent]), 999)",
    )
    assert parse_rows(text) == (
        FieldRow("Actual", "DimStatementLine", "Actual", 0),
        FieldRow("Change 2", "My Table", "Variance Percent", 999),
    )


def test_the_row_text_is_the_line_without_indent_and_comma() -> None:
    row = FieldRow("Actual", "T", "Variance Percent", 7)
    assert row_text(row) == "(\"Actual\", NAMEOF('T'[Variance Percent]), 7)"


@pytest.mark.parametrize(
    "text",
    ["", "{", "}", "x", "{\n}\n", " {\n}", "{ }", "(\n" + line("A", 0) + "\n)"],
)
def test_the_braces_are_needed(text: str) -> None:
    with fails("field parameter rows must start with { and end with }"):
        parse_rows(text)


def test_no_rows() -> None:
    with fails("field parameter has no rows"):
        parse_rows("{\n}")


def test_the_row_cap() -> None:
    rows = [line(f"a{i}", i, comma=",") for i in range(MAX_ROWS)]
    rows[-1] = rows[-1][:-1]
    assert len(parse_rows(block(*rows))) == MAX_ROWS == 50
    rows[-1] += ","
    with fails("field parameter has more than 50 rows"):
        parse_rows(block(*rows, line("z", 900)))


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "    ",
        "// note",
        line("A", 0)[1:],
        " " + line("A", 0),
        "\t" + line("A", 0),
        line("A", 0) + " ",
        line("A", "00"),
        line("A", "01"),
        line("A", -1),
        line("A", 1000),
        line("A", "1.0"),
        line("A", "١"),
        line("", 0, "m"),
        line(" A", 0, "m"),
        line("A ", 0, "m"),
        line("A  B", 0, "m"),
        line("A-B", 0, "m"),
        line("1A", 0, "m"),
        line('A"', 0, "m"),
        line("Ét", 0, "m"),
        '    ("A", NAMEOF(T[m]), 0)',
        "    (\"A\", NAMEOF('T'[m]),0)",
        "    (\"A\", nameof('T'[m]), 0)",
        "    (\"A\", NAMEOF('T'[m]), 0, 1)",
        "    (\"A\", NAMEOF('T'[]), 0)",
        "    (\"A\", NAMEOF(''[m]), 0)",
        "    (\"A\", NAMEOF('T'[m]]), 0)",
        "    (\"A\", NAMEOF('T''s'[m]), 0)",
        '    ("A", "T[m]", 0)',
        line("A", 0) + ",,",
    ],
)
def test_a_row_outside_the_grammar(bad: str) -> None:
    with fails(
        f"field parameter row 1 is outside the grammar: {ascii(bad if len(bad) <= 80 else bad[:76] + ' ...')}"
    ):
        parse_rows(block(bad))


def test_the_row_number_counts_from_one() -> None:
    with fails("field parameter row 2 is outside the grammar: 'x'"):
        parse_rows(block(line("A", 0, comma=","), "x"))


def test_a_blank_line_between_rows_is_refused() -> None:
    with fails("field parameter row 2 is outside the grammar: ''"):
        parse_rows(block(line("A", 0, comma=","), "", line("B", 1)))


def test_a_missing_comma() -> None:
    with fails("field parameter row 1 needs a comma at the end"):
        parse_rows(block(line("A", 0), line("B", 1)))


def test_a_comma_after_the_last_row() -> None:
    with fails("field parameter row 2 is the last row and cannot end with a comma"):
        parse_rows(block(line("A", 0, comma=","), line("B", 1, comma=",")))


def test_the_label_cap() -> None:
    good = "a" * MAX_LABEL
    assert MAX_LABEL == 60
    assert parse_rows(block(line(good, 0, "m")))[0].label == good
    with fails("field parameter row 1: label longer than 60 characters"):
        parse_rows(block(line(good + "a", 0, "m")))


def test_the_line_cap() -> None:
    room = MAX_LINE - len(line("A", 0, "m")) + 1
    longest = line("A", 0, "m" * room)
    assert len(longest) == MAX_LINE == 400
    assert parse_rows(block(longest))[0].measure == "m" * room
    text = line("A", 0, "m" * (room + 1))
    with fails(f"field parameter row 1 is longer than {MAX_LINE} characters"):
        parse_rows(block(text))


@pytest.mark.parametrize(
    ("second", "message"),
    [
        (line("A", 1, "n"), "field parameter label 'A' appears twice"),
        (line("a", 1, "n"), "field parameter label 'a' appears twice"),
        (line("B", 0, "n"), "field parameter order 0 appears twice"),
        (line("B", 1, "A m"), "field parameter measure \"'T'[A m]\" appears twice"),
        (line("B", 1, "a M"), "field parameter measure \"'T'[a M]\" appears twice"),
    ],
)
def test_a_repeated_value(second: str, message: str) -> None:
    with fails(message):
        parse_rows(block(line("A", 0, comma=","), second))


@given(
    st.lists(
        st.tuples(
            st.from_regex(
                r"[A-Za-z][A-Za-z0-9]{0,8}( [A-Za-z0-9]{1,8}){0,2}", fullmatch=True
            ),
            st.integers(0, 999),
        ),
        min_size=1,
        max_size=8,
        unique_by=(lambda p: p[0].casefold(), lambda p: p[1]),
    )
)
def test_written_rows_are_read_back(pairs: list[tuple[str, int]]) -> None:
    wanted = tuple(FieldRow(a, "T", f"{a} m", b) for a, b in pairs)
    text = block(",\n".join("    " + row_text(r) for r in wanted))
    assert parse_rows(text) == wanted


@given(st.text(alphabet="{}()\",' []0a1NAMEOF\n \t", max_size=200))
def test_any_text_gives_rows_or_a_clean_error(text: str) -> None:
    for candidate in (text, "{\n" + text + "\n}"):
        try:
            parse_rows(candidate)
            event("rows")
        except ValueError as e:
            event(str(e).split(":")[0][:40])
            assert str(e).endswith(NOTE)


@pytest.mark.parametrize(
    "bad",
    [
        '    ("' + "a " * 200,
        '    ("a", NAMEOF(\'' + "a" * 390,
        '    ("a' + " a" * 150 + "!",
    ],
)
def test_long_hostile_rows_end_quickly(bad: str) -> None:
    row = bad[:MAX_LINE]
    shown = f"field parameter row 1 is outside the grammar: {ascii(row if len(row) <= 80 else row[:76] + ' ...')}"
    pattern = "^" + re.escape(shown + NOTE) + "$"
    start = time.process_time()
    for _ in range(200):
        with pytest.raises(ValueError, match=pattern):
            parse_rows(block(row))
    assert time.process_time() - start < 5
