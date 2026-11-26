import re
import time

import pytest
from hypothesis import event, given
from hypothesis import strategies as st

from finkit.mquery import (
    FUNCTIONS,
    MAX_QUERIES,
    MAX_STEPS,
    MAX_TEXT,
    Query,
    check_queries,
    check_query,
    tokens,
)

SHARED = frozenset({"DataFolder", "ReportDate", "LoadCsv", "Other"})
GOOD = (
    'let Source = LoadCsv("a.csv", {{"k", type text}}), '
    'Added = Table.AddColumn(Source, "d", each Duration.Days(ReportDate - [k]), '
    "Int64.Type) in Added"
)


def fails(message: str) -> pytest.RaisesExc:
    return pytest.raises(ValueError, match=f"\\A{re.escape(message)}\\Z")


def check(text: str, shared: frozenset[str] = SHARED) -> frozenset[str]:
    return check_query(Query("Q", text), shared)


def test_a_good_query_returns_the_shared_names_it_uses() -> None:
    assert check(GOOD) == {"LoadCsv", "ReportDate"}


def test_lines_and_tabs_are_the_same_as_single_spaces() -> None:
    text = GOOD.replace(" ", "\n\t ")
    assert check(text) == {"LoadCsv", "ReportDate"}


def test_a_function_with_parameters_may_use_them() -> None:
    text = (
        "(fileName as text, columnTypes as list) as table => let "
        'Source = Csv.Document(File.Contents(DataFolder & "\\" & fileName), '
        '[Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]), '
        "Typed = Table.TransformColumnTypes(Source, columnTypes, "
        '"en-US") in Typed'
    )
    assert check(text) == {"DataFolder"}


def test_a_function_without_a_return_type_is_accepted() -> None:
    assert check("(x as number) => let A = x in A") == frozenset()


def test_text_with_a_comma_a_bracket_or_a_keyword_inside_is_data() -> None:
    text = 'let A = "let in , ] Ghost.Fn", B = A in B'
    assert check(text) == frozenset()


def test_a_doubled_quote_stays_inside_the_text() -> None:
    assert check('let A = "a""b Ghost" in A') == frozenset()


def test_a_field_name_in_a_record_and_a_field_of_a_row_are_not_names() -> None:
    text = "let A = Table.PromoteHeaders(B, [PromoteAllScalars = true]), B = 1 in B"
    with fails("query 'Q': step 'A': 'B' is used before it is defined"):
        check(text)
    ok = (
        "let B = 1, A = Table.PromoteHeaders(B, [PromoteAllScalars = true, "
        "Other = B]) in A"
    )
    assert check(ok) == frozenset()
    assert check("let A = each [year] + [month] in A") == frozenset()


def test_a_name_in_a_record_value_is_checked() -> None:
    with fails("query 'Q': step 'A': 'Ghost' is not defined"):
        check("let A = [x = 1, y = Ghost] in A")


def test_a_name_after_a_comma_outside_a_record_is_checked() -> None:
    with fails("query 'Q': step 'A': 'Ghost' is not defined"):
        check("let A = Table.Combine({1, Ghost = 2}) in A")


def test_a_record_inside_a_call_inside_a_record_is_read() -> None:
    text = "let A = [x = Table.Combine({[y = 1, z = 2]}), w = 3] in A"
    assert check(text) == frozenset()


def test_the_date_marker_is_accepted_and_type_words_after_type() -> None:
    text = "let A = #date(2025, 1, 1), B = {{1, type text}, {2, type date}} in B"
    assert check(text) == frozenset()


BAD = [
    ("", "query 'Q': the text must have 1 to 20000 characters"),
    ("   \n", "query 'Q': the text must have 1 to 20000 characters"),
    ("A", "query 'Q': the text must start with let"),
    ("let", "query 'Q': the text has no in"),
    ("let A = 1", "query 'Q': the text has no in"),
    ("let A = 1 in", "query 'Q': after in there must be one step name"),
    ("let A = 1 in A B", "query 'Q': after in there must be one step name"),
    ("let A = 1 in 1", "query 'Q': after in there must be one step name"),
    ("let A = 1 in Z", "query 'Q': in names 'Z', which is not a step"),
    ("let A = 1, B = 2 in A", "query 'Q': in names 'A', not the last step"),
    ("let in A", "query 'Q': step 1: expected name = expression"),
    ("let A in A", "query 'Q': step 1: expected name = expression"),
    ("let A = in A", "query 'Q': step 1: expected name = expression"),
    ("let 1 = 2 in A", "query 'Q': step 1: expected name = expression"),
    ("let each = 1 in each", "query 'Q': step 1: expected name = expression"),
    ("let A = 1, , B = 2 in B", "query 'Q': step 2: expected name = expression"),
    ("let A = 1, A = 2 in A", "query 'Q': step 'A' appears twice"),
    ("let Other = 1 in Other", "query 'Q': step 'Other' has the name of a shared name"),
    ("let A = Ghost in A", "query 'Q': step 'A': 'Ghost' is not defined"),
    ("let A = A in A", "query 'Q': step 'A': 'A' is used before it is defined"),
    (
        "let A = B, B = 1 in B",
        "query 'Q': step 'A': 'B' is used before it is defined",
    ),
    (
        "let A = Table.Foo(1) in A",
        "query 'Q': step 'A': 'Table.Foo' is not an accepted function",
    ),
    (
        "let A = Web.Contents(1) in A",
        "query 'Q': step 'A': 'Web.Contents' is not an accepted function",
    ),
    ("let A = text in A", "query 'Q': step 'A': 'text' is not defined"),
    ("let A = type Ghost in A", "query 'Q': step 'A': 'Ghost' is not defined"),
    (
        "let A = let B = 1 in B in A",
        "query 'Q': a nested let (a let inside a step) is not accepted",
    ),
    (
        "let A = (let B = 1 in B) in A",
        "query 'Q': a nested let (a let inside a step) is not accepted",
    ),
    (
        "let A = Table.Combine(1 in 2) in A",
        "query 'Q': in inside brackets is not accepted",
    ),
    ("let A = (1 in A", "query 'Q': brackets do not match"),
    ("let A = 1) in A", "query 'Q': brackets do not match"),
    ("let A = (1] in A", "query 'Q': brackets do not match"),
    ("let A = {1 in A", "query 'Q': brackets do not match"),
    ('let A = "abc in A', "query 'Q': text in double quotes is not closed"),
    ('let A = "abc"" in A', "query 'Q': text in double quotes is not closed"),
    ('let A = #"x y" in A', "query 'Q': '#\"x y\" in A' is not accepted"),
    ("let A = #table in A", "query 'Q': '#table in A' is not accepted"),
    ("let A = # in A", "query 'Q': '# in A' is not accepted"),
    ("let A = 1; in A", "query 'Q': character ';' is not accepted"),
]


@pytest.mark.parametrize(("text", "message"), BAD)
def test_bad_text_is_refused_with_the_exact_message(text: str, message: str) -> None:
    with fails(message):
        check(text)


def test_a_comment_start_is_two_slashes_and_is_read_as_a_division() -> None:
    with fails("query 'Q': step 'A': 'note' is not defined"):
        check("let A = 1 // note in A")


HEADS = [
    (
        "(x as text let A = 1 in A",
        "query 'Q': the function head is not (name as type, ...) => ",
    ),
    (
        "(x text) => let A = 1 in A",
        "query 'Q': parameter 'x text' is not name as type",
    ),
    (
        "(x as foo) => let A = 1 in A",
        "query 'Q': parameter 'x as foo' is not name as type",
    ),
    (
        "(x as text, x as text) => let A = x in A",
        "query 'Q': parameter 'x' appears twice",
    ),
    (
        "() => let A = 1 in A",
        "query 'Q': a function with no parameters is not accepted",
    ),
    (
        "(x as text) as foo => let A = 1 in A",
        "query 'Q': return type 'foo' is not accepted",
    ),
    (
        "(Other as text) => let A = 1 in A",
        "query 'Q': parameter 'Other' has the name of a step",
    ),
    (
        "(A as text) => let A = 1 in A",
        "query 'Q': parameter 'A' has the name of a step",
    ),
]


@pytest.mark.parametrize(("text", "message"), HEADS)
def test_bad_function_heads(text: str, message: str) -> None:
    with fails(message):
        check(text)


def test_a_function_parameter_is_not_known_outside_the_function() -> None:
    with fails("query 'Q': step 'A': 'x' is not defined"):
        check("let A = x in A")


def test_the_text_length_and_step_limits_sit_at_the_edge() -> None:
    base = "let A = 1 in A"
    exact = base.replace("A = 1", "A = 1" + "+1" * ((MAX_TEXT - len(base)) // 2))
    assert len(exact) == MAX_TEXT
    assert check(exact) == frozenset()
    with fails(f"query 'Q': the text must have 1 to {MAX_TEXT} characters"):
        check(exact.replace("A = 1", "A = 1+1", 1))
    steps = ", ".join(f"S{i} = 1" for i in range(MAX_STEPS))
    assert check(f"let {steps} in S{MAX_STEPS - 1}") == frozenset()
    more = ", ".join(f"S{i} = 1" for i in range(MAX_STEPS + 1))
    with fails(f"query 'Q': more than {MAX_STEPS} steps"):
        check(f"let {more} in S{MAX_STEPS}")


def test_a_hostile_name_in_an_error_is_cut_and_escaped() -> None:
    hostile = "a\u202e\x07" + "b" * 200
    shown = ascii(hostile[:76] + " ...")
    assert "\\u202e" in shown and "\\x07" in shown
    with fails(f"query {shown}: the name is not accepted"):
        check_queries((Query(hostile, GOOD),), ())


def test_a_hostile_word_in_the_text_is_cut_and_escaped() -> None:
    with fails(f"query 'Q': step 'A': {ascii('X' * 76 + ' ...')} is not defined"):
        check("let A = " + "X" * 300 + " in A")
    with fails("query 'Q': character '\\u202e' is not accepted"):
        check("let A = 1\u202e in A")
    with fails("query 'Q': character '\\x00' is not accepted"):
        check("let A = 1\x00 in A")


def test_every_listed_function_is_accepted_and_one_more_is_not() -> None:
    assert FUNCTIONS
    for word in sorted(FUNCTIONS):
        assert check(f"let A = {word}(1) in A") == frozenset()
    with fails("query 'Q': step 'A': 'Table.Select' is not an accepted function"):
        check("let A = Table.Select(1) in A")
    assert "Table.Pivot" in FUNCTIONS
    assert "Table.UnpivotOtherColumns" in FUNCTIONS
    assert "Table.Combine" in FUNCTIONS
    assert "Table.NestedJoin" in FUNCTIONS
    assert "Table.ExpandTableColumn" in FUNCTIONS


def test_tokens_of_a_small_text() -> None:
    kinds = [(t.kind, t.text) for t in tokens('F(a, "x", 1.5, #date)', "Q")]
    assert kinds == [
        ("word", "F"),
        ("mark", "("),
        ("word", "a"),
        ("mark", ","),
        ("text", '"x"'),
        ("mark", ","),
        ("number", "1.5"),
        ("mark", ","),
        ("hash", "#date"),
        ("mark", ")"),
    ]


def queries(**texts: str) -> tuple[Query, ...]:
    return tuple(Query(k, v) for k, v in texts.items())


def test_queries_may_use_each_other_in_any_order() -> None:
    found = check_queries(
        queries(A="let X = B in X", B="let Y = P in Y", C="let Z = 1 in Z"), ("P",)
    )
    assert found == {"A": {"B"}, "B": {"P"}, "C": frozenset()}


def test_a_circle_of_queries_is_refused() -> None:
    with fails("query 'A': queries refer to each other in a circle: 'A', 'B', 'A'"):
        check_queries(queries(A="let X = B in X", B="let Y = A in Y"), ())
    with fails("query 'A': queries refer to each other in a circle: 'A', 'A'"):
        check_queries(queries(A="let X = A in X"), ())
    with fails("query 'B': queries refer to each other in a circle: 'B', 'C', 'B'"):
        check_queries(
            queries(A="let X = B in X", B="let Y = C in Y", C="let Z = B in Z"), ()
        )


def test_a_shared_query_used_twice_is_not_a_circle() -> None:
    both = queries(
        A="let X = C in X",
        B="let Y = C in Y",
        C="let Z = 1 in Z",
        D="let W = A, V = B in V",
    )
    assert check_queries(both, ())["D"] == {"A", "B"}


def test_query_name_errors() -> None:
    with fails("query 'A': appears twice"):
        check_queries((Query("A", GOOD), Query("A", GOOD)), ("DataFolder",))
    with fails("query 'a': appears twice"):
        check_queries((Query("A", GOOD), Query("a", GOOD)), ("DataFolder",))
    with fails("query 'datafolder': has the name of a parameter"):
        check_queries((Query("datafolder", GOOD),), ("DataFolder",))
    with fails("query 'DataFolder': has the name of a parameter"):
        check_queries(queries(DataFolder="let A = 1 in A"), ("DataFolder",))
    for bad in ("each", "_", "type", "1x", "a b", ""):
        with fails(f"query {bad!r}: the name is not accepted"):
            check_queries((Query(bad, "let A = 1 in A"),), ())


@st.composite
def chains(draw: st.DrawFn) -> tuple[str, bool]:
    count = draw(st.integers(min_value=1, max_value=4))
    labels = ["A", "B", "C", "D"][:count]
    refs = [
        draw(st.lists(st.sampled_from(["A", "B", "C", "D", "P", "Ghost"]), max_size=2))
        for _ in labels
    ]
    steps = []
    good = True
    for number, (label, used) in enumerate(zip(labels, refs, strict=True)):
        for word in used:
            if word not in labels[:number] and word != "P":
                good = False
        body = "Table.Combine({" + ", ".join(used) + "})" if used else "1"
        steps.append(f"{label} = {body}")
    return "let " + ", ".join(steps) + f" in {labels[-1]}", good


@given(chains())
def test_check_agrees_with_a_naive_reference(case: tuple[str, bool]) -> None:
    text, good = case
    event("good" if good else "bad")
    try:
        check_query(Query("Q", text), frozenset({"P"}))
    except ValueError:
        assert not good
    else:
        assert good


@given(st.text(max_size=120))
def test_random_text_only_raises_value_error(text: str) -> None:
    try:
        check(text)
    except ValueError:
        event("refused")
    else:
        event("accepted")


PIECES = [
    "let", "in", "A", "B", "=", ",", "(", ")", "[", "]", "{", "}", '"x"', "1",
    "each", "type", "text", "Table.Combine", "#date", "Other", "as", "=>", "&",
]  # fmt: skip


@given(st.lists(st.sampled_from(PIECES), max_size=25))
def test_random_pieces_only_raise_value_error(parts: list[str]) -> None:
    try:
        check(" ".join(parts))
    except ValueError:
        event("refused")
    else:
        event("accepted")


def test_a_long_run_of_one_character_is_fast() -> None:
    cases = [
        ("let A = " + "(" * 5000, "query 'Q': brackets do not match"),
        ("let A = " + '"' * 5001, "query 'Q': text in double quotes is not closed"),
        ("let " + "A" * 5000, "query 'Q': the text has no in"),
    ]
    start = time.process_time()
    for text, message in cases:
        with fails(message):
            check(text)
    assert time.process_time() - start < 5


def test_the_number_of_queries_is_capped() -> None:
    many = tuple(Query(f"Q{i}", "let A = 1 in A") for i in range(MAX_QUERIES))
    assert len(check_queries(many, ())) == MAX_QUERIES
    with fails(f"model: more than {MAX_QUERIES} queries"):
        check_queries((*many, Query("Extra", "let A = 1 in A")), ())


def test_a_comma_in_a_record_is_a_field_and_a_comma_in_a_call_or_list_is_not() -> None:
    assert check("let A = [x = 1, y = 2] in A") == frozenset()
    assert check("let A = [x = Table.Combine(1), y = 2] in A") == frozenset()
    with fails("query 'Q': step 'A': 'y' is not defined"):
        check("let A = Table.Combine(1, y = 2) in A")
    with fails("query 'Q': step 'A': 'y' is not defined"):
        check("let A = [x = {1, y = 2}] in A")
    with fails("query 'Q': step 'A': 'y' is not defined"):
        check("let A = [x = [z = 1][z], y] in A")


def test_expression_syntax_is_not_checked() -> None:
    assert check("let a = 1 + + in a") == frozenset()
    assert check("let a = each each in a") == frozenset()
    assert check("let a = 1 2 3 in a") == frozenset()
    assert check("let a = if then in a") == frozenset()
    assert check("let a = Table.Pivot() in a") == frozenset()


def test_a_maximum_size_query_is_checked_fast() -> None:
    steps = ["S0 = 1"] + [f"S{i} = S{i - 1} + 1" for i in range(1, MAX_STEPS)]
    text = "let " + ", ".join(steps) + f" in S{MAX_STEPS - 1}"
    assert len(text) < MAX_TEXT
    start = time.process_time()
    assert check(text) == frozenset()
    assert time.process_time() - start < 5


def test_the_text_length_limit_is_exact() -> None:
    base = "let A = 1 in A"
    for size, ok in ((MAX_TEXT, True), (MAX_TEXT + 1, False)):
        text = base.replace("A = 1", "A = " + "1" * (size - len(base) + 1))
        assert len(text) == size
        if ok:
            assert check(text) == frozenset()
        else:
            with fails(f"query 'Q': the text must have 1 to {MAX_TEXT} characters"):
                check(text)


def test_the_circle_text_is_the_same_every_time() -> None:
    both = queries(
        A="let X = C, Y = B in Y",
        B="let Z = A in Z",
        C="let W = A in W",
    )
    with fails("query 'A': queries refer to each other in a circle: 'A', 'B', 'A'"):
        check_queries(both, ())


def test_a_record_field_cannot_use_an_earlier_field() -> None:
    with fails("query 'Q': step 'A': 'x' is not defined"):
        check("let A = [x = 1, y = x] in A")


def test_a_function_head_with_extra_white_space_is_read() -> None:
    with fails("query 'Q': a function with no parameters is not accepted"):
        check("   () => let A = 1 in A")
    assert check("\n\t  (x as text) => let A = x in A") == frozenset()
