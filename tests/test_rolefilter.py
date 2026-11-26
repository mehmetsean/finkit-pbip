import re

import pytest
from hypothesis import event, given
from hypothesis import strategies as st

from finkit.rolefilter import Filter, matches, parse_filter


def fails(message: str) -> pytest.RaisesExc:
    return pytest.raises(ValueError, match="^" + re.escape(message) + "$")


def test_one_term() -> None:
    assert parse_filter('[statement] = "PL"') == Filter("&&", (("statement", "PL"),))


def test_terms_joined_by_and() -> None:
    assert parse_filter('[a] = "1" && [b_2] = "x_Y"') == Filter(
        "&&", (("a", "1"), ("b_2", "x_Y"))
    )


def test_terms_joined_by_or() -> None:
    assert parse_filter('[a] = "1" || [a] = "2" || [b] = "3"') == Filter(
        "||", (("a", "1"), ("a", "2"), ("b", "3"))
    )


def test_false_is_a_filter_with_no_rows() -> None:
    rule = parse_filter("FALSE()")
    assert rule == Filter("||", ())
    assert matches(rule, {"a": "1"}) is False


@pytest.mark.parametrize(
    "text",
    [
        "",
        " ",
        "TRUE()",
        "FALSE( )",
        "false()",
        "FALSE() ",
        'FALSE() || [a] = "1"',
        '[a] = "1" && [b] = "2" || [c] = "3"',
        '[a] = "1" || [b] = "2" && [c] = "3"',
        '([a] = "1")',
        'NOT [a] = "1"',
        '[a] == "1"',
        '[a] <> "1"',
        '[a]  =  "1"',
        '[a]="1"',
        ' [a] = "1"',
        '[a] = "1" ',
        '[a] = "1"\n',
        '[a] = "1"\r',
        '[a] = ""',
        '[a] = "x y"',
        '[a] = "x""y"',
        "[a] = 1",
        "[a] = 'x'",
        '[a b] = "1"',
        '[] = "1"',
        '[1a] = "1"',
        "'T'[a] = \"1\"",
        'T[a] = "1"',
        '[a] = "1" &&',
        '[a] = "1" && ',
        '[a] = "1" &&  [b] = "2"',
        '[a] = "1" & [b] = "2"',
        '[a] = "1" | [b] = "2"',
        '[a] = "1", [b] = "2"',
        '[a] = "1" && [b] = USERNAME()',
        '[a] = "é"',
        '[é] = "1"',
        '[a] = "１"',
    ],
)
def test_text_outside_the_grammar_is_refused(text: str) -> None:
    with fails(
        f"filter is outside the grammar: {ascii(text if len(text) <= 80 else text[:76] + ' ...')}"
    ):
        parse_filter(text)


def test_a_long_or_hostile_text_is_cut_and_escaped_in_the_message() -> None:
    text = "\x1b\u202e" + "x" * 200
    with fails(
        f"filter is outside the grammar: {ascii(text if len(text) <= 80 else text[:76] + ' ...')}"
    ) as caught:
        parse_filter(text)
    message = str(caught.value)
    assert (
        message == "filter is outside the grammar: '\\x1b\\u202e" + "x" * 74 + " ...'"
    )
    assert message.isascii() and message.isprintable()


def test_matches_by_hand() -> None:
    row = {"a": "1", "b": "2"}
    assert matches(Filter("&&", (("a", "1"), ("b", "2"))), row) is True
    assert matches(Filter("&&", (("a", "1"), ("b", "3"))), row) is False
    assert matches(Filter("||", (("a", "9"), ("b", "2"))), row) is True
    assert matches(Filter("||", (("a", "9"), ("b", "9"))), row) is False


def test_matching_is_exact_text() -> None:
    rule = parse_filter('[a] = "PL"')
    assert matches(rule, {"a": "PL"}) is True
    assert matches(rule, {"a": "pl"}) is False
    assert matches(rule, {"a": "PL "}) is False
    assert matches(rule, {"a": ""}) is False


NAMES = st.sampled_from(["a", "b", "_c", "role", "A1"])
VALUES = st.sampled_from(["1", "2", "PL", "x_1"])
TERMS = st.lists(st.tuples(NAMES, VALUES), min_size=1, max_size=4)


@given(TERMS, st.sampled_from(["&&", "||"]))
def test_every_text_the_grammar_writes_is_read_back(
    terms: list[tuple[str, str]], joiner: str
) -> None:
    text = f" {joiner} ".join(f'[{c}] = "{v}"' for c, v in terms)
    rule = parse_filter(text)
    assert rule.terms == tuple(terms)
    assert rule.joiner == (joiner if len(terms) > 1 else "&&")


@given(TERMS, st.sampled_from(["&&", "||"]), st.dictionaries(NAMES, VALUES))
def test_matches_agrees_with_a_plain_loop(
    terms: list[tuple[str, str]], joiner: str, part: dict[str, str]
) -> None:
    row = {"a": "0", "b": "0", "_c": "0", "role": "0", "A1": "0", **part}
    rule = parse_filter(f" {joiner} ".join(f'[{c}] = "{v}"' for c, v in terms))
    count = 0
    for column, value in terms:
        if row[column] == value:
            count += 1
    expected = count == len(terms) if joiner == "&&" else count > 0
    assert matches(rule, row) is expected


PIECES = st.sampled_from(
    ['[a] = "1"', " && ", " || ", "FALSE()", "[", "]", '"', " ", "=", "a", "1", "\n"]
)


@given(st.lists(PIECES, max_size=8).map("".join) | st.text(max_size=60))
def test_parse_filter_returns_or_raises_value_error(text: str) -> None:
    try:
        rule = parse_filter(text)
    except ValueError:
        event("refused")
        return
    event(f"read {rule.joiner} {min(len(rule.terms), 2)}")
    assert all(c in text and v in text for c, v in rule.terms)
