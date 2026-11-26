import csv
import re
import tempfile
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from finkit.io import load_bridge, load_layout, load_statement_map
from finkit.layout import Edge, LayoutLine, build_layout

ROOT = Path(__file__).resolve().parent.parent
LAYOUT = ROOT / "mapping" / "layout.csv"
BRIDGE = ROOT / "mapping" / "bridge.csv"
MAP = ROOT / "mapping" / "statement_map.csv"

LAYOUT_TEXT = "line_id,statement,label,order\nA,PL,Alpha,10\nB,BS,Beta,-5\n"
BRIDGE_TEXT = "parent_id,child_id,sign\nA,B,1\nA,C,-1\n"


def write(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8", newline="")
    return path


def fail_layout(tmp_path: Path, text: str, message: str) -> None:
    with pytest.raises(ValueError, match="^" + re.escape(message) + "$"):
        load_layout(write(tmp_path, "layout.csv", text))


def fail_bridge(tmp_path: Path, text: str, message: str) -> None:
    with pytest.raises(ValueError, match="^" + re.escape(message) + "$"):
        load_bridge(write(tmp_path, "bridge.csv", text))


def test_layout_rows(tmp_path: Path) -> None:
    rows = load_layout(write(tmp_path, "layout.csv", LAYOUT_TEXT))
    assert rows == (
        LayoutLine("A", "PL", "Alpha", 10),
        LayoutLine("B", "BS", "Beta", -5),
    )


def test_bridge_rows(tmp_path: Path) -> None:
    rows = load_bridge(write(tmp_path, "bridge.csv", BRIDGE_TEXT))
    assert rows == (Edge("A", "B", 1), Edge("A", "C", -1))


def test_layout_unknown_statement(tmp_path: Path) -> None:
    text = LAYOUT_TEXT.replace("A,PL", "A,IS")
    message = "layout.csv: line 2: column statement: not an allowed value: 'IS'"
    fail_layout(tmp_path, text, message)


def test_layout_bad_order(tmp_path: Path) -> None:
    text = LAYOUT_TEXT.replace("10", "ten")
    fail_layout(
        tmp_path, text, "layout.csv: line 2: column order: not an integer: 'ten'"
    )


def test_layout_empty_id(tmp_path: Path) -> None:
    text = LAYOUT_TEXT.replace("B,BS", ",BS")
    fail_layout(tmp_path, text, "layout.csv: line 3: column line_id: empty id")


def test_layout_missing_column(tmp_path: Path) -> None:
    text = LAYOUT_TEXT.replace("label", "name")
    fail_layout(tmp_path, text, "layout.csv: missing required column 'label'")


def test_layout_empty_file(tmp_path: Path) -> None:
    fail_layout(tmp_path, "", "layout.csv: file is empty")


def test_bridge_bad_sign_text(tmp_path: Path) -> None:
    text = BRIDGE_TEXT.replace("A,B,1", "A,B,plus")
    fail_bridge(
        tmp_path, text, "bridge.csv: line 2: column sign: not an integer: 'plus'"
    )


def test_bridge_empty_child(tmp_path: Path) -> None:
    text = BRIDGE_TEXT.replace("A,C,-1", "A,,-1")
    fail_bridge(tmp_path, text, "bridge.csv: line 3: column child_id: empty id")


def test_bridge_missing_column(tmp_path: Path) -> None:
    text = BRIDGE_TEXT.replace("sign", "factor")
    fail_bridge(tmp_path, text, "bridge.csv: missing required column 'sign'")


def test_bridge_wrong_field_count(tmp_path: Path) -> None:
    text = BRIDGE_TEXT + "A,D\n"
    fail_bridge(tmp_path, text, "bridge.csv: line 4: has 2 fields, expected 3")


def test_missing_files(tmp_path: Path) -> None:
    with pytest.raises(
        ValueError, match="^" + re.escape("layout.csv: required file not found") + "$"
    ):
        load_layout(tmp_path / "layout.csv")
    with pytest.raises(
        ValueError, match="^" + re.escape("bridge.csv: required file not found") + "$"
    ):
        load_bridge(tmp_path / "bridge.csv")


def test_symlink_is_not_read(tmp_path: Path) -> None:
    real = write(tmp_path, "real.csv", LAYOUT_TEXT)
    link = tmp_path / "layout.csv"
    link.symlink_to(real)
    with pytest.raises(
        ValueError,
        match="^" + re.escape("layout.csv: is a symbolic link, not read") + "$",
    ):
        load_layout(link)
    with pytest.raises(
        ValueError,
        match="^" + re.escape("layout.csv: is a symbolic link, not read") + "$",
    ):
        load_bridge(link)


def test_shipped_layout_fits_shipped_map() -> None:
    lines = load_layout(LAYOUT)
    edges = load_bridge(BRIDGE)
    layout = build_layout(lines, edges, load_statement_map(MAP))
    assert len(lines) == 21
    assert len(edges) == 19
    assert layout.order.index("NET_INCOME") > layout.order.index("GROSS_PROFIT")
    assert layout.order[-1] == "TOTAL_LIABILITIES_AND_EQUITY"


names = st.text(alphabet="ABCDEFGH_", min_size=1, max_size=8)


@given(
    st.lists(
        st.tuples(
            names, st.sampled_from(["PL", "BS"]), names, st.integers(-(10**9), 10**9)
        ),
        max_size=10,
    ),
    st.lists(st.tuples(names, names, st.sampled_from([1, -1])), max_size=10),
)
def test_round_trip(
    lines: list[tuple[str, str, str, int]], edges: list[tuple[str, str, int]]
) -> None:
    with tempfile.TemporaryDirectory() as folder:
        one = Path(folder) / "layout.csv"
        with one.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(["line_id", "statement", "label", "order"])
            w.writerows(lines)
        two = Path(folder) / "bridge.csv"
        with two.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(["parent_id", "child_id", "sign"])
            w.writerows(edges)
        assert load_layout(one) == tuple(LayoutLine(*x) for x in lines)
        assert load_bridge(two) == tuple(Edge(*x) for x in edges)


def test_layout_label_with_newline_is_kept(tmp_path: Path) -> None:
    text = 'line_id,statement,label,order\nA,PL,"Al\npha",10\n'
    rows = load_layout(write(tmp_path, "layout.csv", text))
    assert rows == (LayoutLine("A", "PL", "Al\npha", 10),)


def test_layout_error_after_a_multi_line_label_names_the_right_line(
    tmp_path: Path,
) -> None:
    text = 'line_id,statement,label,order\nA,PL,"Al\npha",10\nB,IS,Beta,5\n'
    fail_layout(
        tmp_path,
        text,
        "layout.csv: line 4: column statement: not an allowed value: 'IS'",
    )


def test_layout_error_inside_a_multi_line_row_names_its_first_line(
    tmp_path: Path,
) -> None:
    text = 'line_id,statement,label,order\nA,PL,ok,1\nB,IS,"Be\nta\nx",5\n'
    fail_layout(
        tmp_path,
        text,
        "layout.csv: line 3: column statement: not an allowed value: 'IS'",
    )


def test_line_numbers_count_blank_lines(tmp_path: Path) -> None:
    text = "line_id,statement,label,order\nA,PL,ok,1\n\n\nB,PL,x,two\n"
    fail_layout(
        tmp_path, text, "layout.csv: line 5: column order: not an integer: 'two'"
    )


def test_bridge_error_after_a_multi_line_id_names_the_right_line(
    tmp_path: Path,
) -> None:
    text = 'parent_id,child_id,sign\n"A\nB",C,1\nA,C,2x\n'
    fail_bridge(tmp_path, text, "bridge.csv: line 4: column sign: not an integer: '2x'")


def layout_rows(count: int) -> str:
    rows = "".join(f"L{n},PL,Label,{n}\n" for n in range(count))
    return "line_id,statement,label,order\n" + rows


def bridge_rows(count: int) -> str:
    rows = "".join(f"P{n},C{n},1\n" for n in range(count))
    return "parent_id,child_id,sign\n" + rows


def test_layout_and_bridge_cap_is_10000_rows(tmp_path: Path) -> None:
    assert len(load_layout(write(tmp_path, "layout.csv", layout_rows(10000)))) == 10000
    assert len(load_bridge(write(tmp_path, "bridge.csv", bridge_rows(10000)))) == 10000
    fail_layout(tmp_path, layout_rows(10001), "layout.csv: more than 10000 lines")
    fail_bridge(tmp_path, bridge_rows(10001), "bridge.csv: more than 10000 lines")
