from collections.abc import Callable

import pytest
from hypothesis import given
from hypothesis import strategies as st

from finkit import calcgroup, fieldparam, rolefilter
from finkit.readfile import cut, cut_sentence

LOCAL = [calcgroup._cut, fieldparam._cut, rolefilter._cut]


@pytest.mark.parametrize(
    ("text", "limit", "shown"),
    [
        ("", 8, ""),
        ("abcdefgh", 8, "abcdefgh"),
        ("abcdefghi", 8, "abcd ..."),
        ("x" * 80, 80, "x" * 80),
        ("x" * 81, 80, "x" * 76 + " ..."),
    ],
)
def test_a_cut_text_is_marked_and_fits_the_limit(
    text: str, limit: int, shown: str
) -> None:
    assert cut(text, limit) == shown


def test_the_default_limit_is_80() -> None:
    assert cut("y" * 100) == "y" * 76 + " ..."


@pytest.mark.parametrize("local", LOCAL)
@given(text=st.text(max_size=200), limit=st.integers(min_value=4, max_value=120))
def test_the_grammar_modules_cut_the_same_way(
    local: Callable[[str, int], str], text: str, limit: int
) -> None:
    assert local(text, limit) == cut(text, limit)
    assert len(cut(text, limit)) <= limit


@pytest.mark.parametrize(
    ("text", "end", "shown"),
    [
        ("abcdefgh", ". Note", "abcdefgh. Note"),
        ("abcdefghi", ". Note", "abcd ... Note"),
        ("abcdefghi", "", "abcd ..."),
        ("abcdefghi", "!", "abcd ...!"),
    ],
)
def test_a_cut_sentence_has_no_full_stop_after_the_mark(
    text: str, end: str, shown: str
) -> None:
    assert cut_sentence(text, 8, end) == shown
