import csv
import io
import json
import re
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st
from synthbiz.generate import Params, generate
from synthbiz.io import write_dataset

from finkit import cli, compare
from finkit.cli import main
from finkit.compare import (
    FILES,
    compare_values,
    expected_values,
    fiscal_year,
    load_expected,
    parse_expected,
    parse_results,
    statement_values,
)
from finkit.contract import MAX_SHOWN
from finkit.daxspec import BUCKETS, COLUMNS, QUERIES

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "tests" / "golden" / "seed-42.json"
HEADER = ",".join(COLUMNS)
TOTAL_BUCKETS = (
    "current_cents",
    "d1_30_cents",
    "d31_60_cents",
    "d61_90_cents",
    "over_90_cents",
)


def fails(message: str) -> pytest.RaisesExc:
    return pytest.raises(ValueError, match="^" + re.escape(message) + "$")


def golden() -> dict[str, dict[str, list[list[str]]]]:
    data = json.loads(GOLDEN.read_text(encoding="utf-8"))
    return data["files"]  # type: ignore[no-any-return]


def rows_of(files: dict[str, dict[str, list[list[str]]]], name: str) -> list[list[str]]:
    return files[name]["rows"]


def results_from(files: dict[str, dict[str, list[list[str]]]]) -> list[list[str]]:
    out: list[list[str]] = []
    running: dict[str, int] = {}
    for statement, line, _, period, amount in rows_of(files, "statements.csv"):
        out.append(["Statement Amount", line, period, amount])
        running[line] = running.get(line, 0) + int(amount)
        out.append(
            ["YTD", line, period, str(running[line] if statement == "PL" else amount)]
        )
        out.append(["Prior Year", line, period, "0"])
    for period, line, _, actual, budget, variance, basis in rows_of(
        files, "budget_vs_actual.csv"
    ):
        out.append(["Actual", line, period, actual])
        out.append(["Budget", line, period, budget])
        out.append(["Variance", line, period, variance])
        out.append(["Variance Percent", line, period, basis])
    for period, *_, net in rows_of(files, "cash_flow.csv"):
        out.append(["Cash Flow Net Change", "", period, net])
        out.append(["Balance Check", "", period, "0"])
        out.append(["Cash Tie Check", "", period, "0"])
    for table, prefix in (("aging_ar.csv", "AR"), ("aging_ap.csv", "AP")):
        for scope, party, *cells, _ in rows_of(files, table):
            for label, cell in zip(BUCKETS, cells, strict=True):
                out.append(
                    [f"{prefix} {label}", party if scope == "PARTY" else "", "", cell]
                )
    return out


def csv_text(rows: list[list[str]], header: str = HEADER) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerows(rows)
    return header + "\n" + out.getvalue()


def without(rows: list[list[str]], *measures: str) -> list[list[str]]:
    return [r for r in rows if r[0] not in measures]


@pytest.fixture
def paths(tmp_path: Path) -> tuple[Path, Path]:
    results = tmp_path / "dax-results.csv"
    results.write_text(csv_text(results_from(golden()), HEADER), encoding="utf-8")
    return GOLDEN, results


def run(capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, list[str], str]:
    code = main(["compare", *args])
    captured = capsys.readouterr()
    return code, captured.out.splitlines(), captured.err


def test_good_results_pass(
    paths: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    code, out, err = run(capsys, str(paths[0]), str(paths[1]))
    files = golden()
    lines = len(rows_of(files, "statements.csv"))
    budget = len(rows_of(files, "budget_vs_actual.csv"))
    cash = len(rows_of(files, "cash_flow.csv"))
    aging = sum(len(rows_of(files, t)) for t in ("aging_ar.csv", "aging_ap.csv"))
    wanted = lines * 3 + budget * 4 + cash * 3 + aging * 5
    assert lines > 0 and budget > 0 and cash > 0 and aging > 0
    assert (code, err) == (0, "")
    assert out == [f"compare: PASS: {wanted} values equal"]


def test_a_measure_without_rows_fails_unless_partial_is_allowed(
    paths: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    rows = without(results_from(golden()), "YTD", "Prior Year")
    paths[1].write_text(csv_text(rows), encoding="utf-8")
    code, out, err = run(capsys, str(paths[0]), str(paths[1]))
    assert (code, err) == (1, "")
    assert out == [
        "compare: no rows in the results for: Prior Year, YTD",
        "compare: FAIL: measures without rows (use --allow-partial to skip them)",
    ]
    code, out, _ = run(capsys, str(paths[0]), str(paths[1]), "--allow-partial")
    assert code == 0
    assert out[0] == "compare: no rows in the results for: Prior Year, YTD"
    assert out[1].startswith("compare: PASS")


def test_one_cent_off_is_one_line(
    paths: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    rows = results_from(golden())
    first = rows[0]
    wanted = int(first[3])
    first[3] = str(wanted + 1)
    paths[1].write_text(csv_text(rows), encoding="utf-8")
    code, out, err = run(capsys, str(paths[0]), str(paths[1]))
    assert code == 1
    assert err == ""
    assert out[:-1] == [
        f"mismatch: Statement Amount | {first[1]} | {first[2]}: "
        f"expected {wanted}, got {wanted + 1}"
    ]
    assert re.fullmatch(r"compare: FAIL: 1 differences, \d+ values expected", out[-1])


def test_missing_extra_and_blank_rows(
    paths: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    rows = results_from(golden())
    dropped = rows.pop(0)
    rows.append(["Actual", "NO_SUCH_LINE", "2025-01", "5"])
    target = next(r for r in rows if r[0] == "Budget")
    old = target[3]
    target[3] = ""
    paths[1].write_text(csv_text(rows), encoding="utf-8")
    code, out, _ = run(capsys, str(paths[0]), str(paths[1]))
    assert code == 1
    assert (
        f"missing: Statement Amount | {dropped[1]} | {dropped[2]}: expected {dropped[3]}"
        in out
    )
    assert "unexpected: Actual | NO_SUCH_LINE | 2025-01: got 5" in out
    assert (
        f"mismatch: Budget | {target[1]} | {target[2]}: expected {old}, got blank"
        in out
    )
    assert len(out) == 4


def test_a_blank_that_the_reference_also_has_is_equal() -> None:
    files = golden()
    blanks = [r for r in rows_of(files, "budget_vs_actual.csv") if r[6] == ""]
    assert len(blanks) > 0
    wanted = expected_values(parse_files(files), 1)
    key = ("Variance Percent", blanks[0][1], blanks[0][0])
    assert wanted["Variance Percent"][key] is None
    got = dict(wanted["Variance Percent"])
    assert compare_values(wanted, got)[0] == []
    got[key] = 0
    assert len(compare_values(wanted, got)[0]) == 1


def parse_files(files: dict[str, dict[str, list[list[str]]]]) -> compare.Files:
    return parse_expected(json.dumps({"files": files}), "x.json")


def test_results_file_errors(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    good = results_from(golden())[:2]
    cases = {
        "": "dax.csv: the file is empty",
        HEADER + "\n": "dax.csv: no data rows",
        "a,b,c,d\nx,y,z,1\n": "dax.csv: the header must be measure,key,period,value",
        csv_text(
            [["Actual", "A", "2025-01"]]
        ): "dax.csv: line 2: expected 4 columns, found 3",
        csv_text(
            [["Nope", "A", "2025-01", "1"]]
        ): "dax.csv: line 2: unknown measure Nope",
        csv_text(
            [["Actual", "A", "2025-01", "12.5"]]
        ): "dax.csv: line 2: not a whole number of cents: 12.5",
        csv_text(
            [["Actual", "A", "2025-01", "1e3"]]
        ): "dax.csv: line 2: not a whole number of cents: 1e3",
        csv_text(
            [["Actual", "A", "2025-01", "+5"]]
        ): "dax.csv: line 2: not a whole number of cents: +5",
        csv_text(
            [["Actual", "A", "2025-01", "1" * 19]]
        ): "dax.csv: line 2: not a whole number of cents: " + "1" * 19,
        csv_text(
            [["Actual", "A", "2025-01", "1"]] * 2
        ): "dax.csv: line 3: the row appears twice",
        HEADER + '\nActual,"A,2025-01,1\n': "dax.csv: line 2: bad CSV",
    }
    for text, message in cases.items():
        path = tmp_path / "dax.csv"
        path.write_text(text, encoding="utf-8")
        code, out, err = run(capsys, str(GOLDEN), str(path))
        assert (code, out) == (1, []), text
        assert err.startswith(f"Error: {message}"), (text, err)
    assert len(good) == 2


def test_results_bytes_and_files(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "dax.csv"
    path.write_bytes(b"\xff\xfe")
    assert run(capsys, str(GOLDEN), str(path))[2] == "Error: dax.csv: not valid UTF-8\n"
    assert (
        run(capsys, str(GOLDEN), str(tmp_path / "none.csv"))[2]
        == "Error: none.csv: required file not found\n"
    )
    assert (
        run(capsys, str(GOLDEN), str(tmp_path))[2]
        == "Error: " + tmp_path.name + ": not a regular file\n"
    )


def test_a_utf8_bom_is_accepted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rows = results_from(golden())
    path = tmp_path / "dax.csv"
    path.write_bytes(
        b"\xef\xbb\xbf" + csv_text(rows).replace("\n", "\r\n").encode("utf-8")
    )
    assert run(capsys, str(GOLDEN), str(path))[0] == 0


def test_blank_lines_are_skipped() -> None:
    text = HEADER + "\n\nActual,A,2025-01,1\n\n"
    assert parse_results(text, "x") == {("Actual", "A", "2025-01"): 1}


def test_a_long_key_is_cut_in_the_message() -> None:
    text = csv_text([["Nope" + "x" * 200, "A", "2025-01", "1"]])
    cut = "Nope" + "x" * 72 + " ..."
    with pytest.raises(
        ValueError, match="^" + re.escape(f"x: line 2: unknown measure {cut}") + "$"
    ):
        parse_results(text, "x")


def test_eighteen_digits_are_the_largest_whole_number() -> None:
    top = "9" * 18
    rows = [["Actual", "A", "2025-01", top], ["Actual", "B", "2025-01", "-" + top]]
    found = parse_results(csv_text(rows), "x")
    assert found[("Actual", "A", "2025-01")] == 10**18 - 1
    assert found[("Actual", "B", "2025-01")] == -(10**18 - 1)
    with fails("x: line 2: not a whole number of cents: " + "9" * 19):
        parse_results(csv_text([["Actual", "A", "2025-01", "9" * 19]]), "x")


def test_size_and_row_caps(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    path = tmp_path / "dax.csv"
    path.write_text(csv_text([["Actual", "A", "2025-01", "1"]]), encoding="utf-8")
    monkeypatch.setattr(compare, "MAX_BYTES", 10)
    with fails("dax.csv: file is larger than 10 bytes"):
        compare.read_text(path)
    monkeypatch.setattr(compare, "MAX_ROWS", 1)
    with fails("x: more than 1 rows"):
        parse_results(csv_text([["Actual", "A", "2025-01", "1"]] * 2), "x")


def test_unreadable_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    path = tmp_path / "dax.csv"
    path.write_text("x", encoding="utf-8")

    def broken(path: Path, limit: int) -> bytes:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(compare, "read_limited", broken)
    with fails("dax.csv: could not read the file (Permission denied)"):
        compare.read_text(path)


def good_json() -> dict[str, object]:
    return {"files": golden()}


def entry() -> dict[str, list[object]]:
    return {"header": ["a"], "rows": [["1"]]}


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ([], "x.json: top level must be an object"),
        ({}, "x.json: files must be an object"),
        ({"files": []}, "x.json: files must be an object"),
        ({"files": {}}, "x.json: files has no object for statements.csv"),
        (
            {"files": {"statements.csv": {"rows": []}}},
            "x.json: statements.csv header must be a list",
        ),
        (
            {"files": {"statements.csv": {"header": [1], "rows": []}}},
            "x.json: statements.csv header must be text",
        ),
        (
            {"files": {"statements.csv": {"header": ["a"]}}},
            "x.json: statements.csv rows must be a list",
        ),
        (
            {"files": {"statements.csv": {"header": ["a"], "rows": ["a"]}}},
            "x.json: statements.csv row must be a list",
        ),
        (
            {"files": {"statements.csv": {"header": ["a"], "rows": [[1]]}}},
            "x.json: statements.csv row cell must be text",
        ),
        (
            {"files": {"statements.csv": {"header": ["a"], "rows": [["1", "2"]]}}},
            "x.json: statements.csv: a row has 2 cells, the header has 1",
        ),
    ],
)
def test_expected_shape_errors(data: object, message: str) -> None:
    with fails(message):
        parse_expected(json.dumps(data), "x.json")


def test_expected_json_errors(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "e.json"
    path.write_text("{", encoding="utf-8")
    results = tmp_path / "r.csv"
    results.write_text(csv_text([["Actual", "A", "2025-01", "1"]]), encoding="utf-8")
    code, _, err = run(capsys, str(path), str(results))
    assert code == 1
    assert err.startswith("Error: e.json: not valid JSON")
    path.write_text('{"files": {}, "files": {}}', encoding="utf-8")
    assert "duplicate key 'files'" in run(capsys, str(path), str(results))[2]


def edit_golden(change: object) -> compare.Files:
    files = golden()
    assert callable(change)
    change(files)
    return parse_files(files)


def test_expected_content_errors() -> None:
    def no_column(f: dict[str, dict[str, list[list[str]]]]) -> None:
        f["cash_flow.csv"]["header"] = ["period"]
        f["cash_flow.csv"]["rows"] = [[r[0]] for r in f["cash_flow.csv"]["rows"]]

    with fails("cash_flow.csv: needs exactly one column net_change_cents"):
        expected_values(edit_golden(no_column), 1)

    def twice(f: dict[str, dict[str, list[list[str]]]]) -> None:
        f["cash_flow.csv"]["header"] = [*f["cash_flow.csv"]["header"], "period"]
        f["cash_flow.csv"]["rows"] = [[*r, "x"] for r in f["cash_flow.csv"]["rows"]]

    with fails("cash_flow.csv: needs exactly one column period"):
        expected_values(edit_golden(twice), 1)

    def scope(f: dict[str, dict[str, list[list[str]]]]) -> None:
        f["aging_ar.csv"]["rows"][0][0] = "WHOLE"

    with fails("aging_ar.csv: scope must be PARTY or TOTAL: WHOLE"):
        expected_values(edit_golden(scope), 1)

    def period(f: dict[str, dict[str, list[list[str]]]]) -> None:
        f["statements.csv"]["rows"][0][3] = "2025-13"

    with fails("statements.csv: not a period in the form YYYY-MM: 2025-13"):
        expected_values(edit_golden(period), 1)

    def cents(f: dict[str, dict[str, list[list[str]]]]) -> None:
        f["cash_flow.csv"]["rows"][0][6] = "1.5"

    with fails("cash_flow.csv: not a whole number of cents: 1.5"):
        expected_values(edit_golden(cents), 1)

    def budget_period(f: dict[str, dict[str, list[list[str]]]]) -> None:
        f["budget_vs_actual.csv"]["rows"][0][0] = "x"

    with fails("budget_vs_actual.csv: not a period in the form YYYY-MM: x"):
        expected_values(edit_golden(budget_period), 1)

    def cash_period(f: dict[str, dict[str, list[list[str]]]]) -> None:
        f["cash_flow.csv"]["rows"][0][0] = "x"

    with fails("cash_flow.csv: not a period in the form YYYY-MM: x"):
        expected_values(edit_golden(cash_period), 1)


def with_rows(name: str, table: str, rows: list[list[str]]) -> compare.Files:
    files = golden()
    files[name] = {"header": files[name]["header"], "rows": rows}
    assert table == name
    return parse_files(files)


def test_a_failed_identity_cannot_give_expected_values() -> None:
    files = golden()
    rows = files["identities.csv"]["rows"]
    for name in (compare.BALANCE_IDENTITY, compare.CASH_IDENTITY):
        changed = [[r[0], "FAIL" if r[0] == name else r[1], r[2]] for r in rows]
        with fails(
            f"identities.csv: the identity {name} failed in the reference, "
            "so no expected value can be derived"
        ):
            expected_values(with_rows("identities.csv", "identities.csv", changed), 1)


def test_a_skipped_identity_gives_no_expected_check_values() -> None:
    rows = golden()["identities.csv"]["rows"]
    changed = [[r[0], "SKIP", r[2]] for r in rows]
    found = expected_values(with_rows("identities.csv", "identities.csv", changed), 1)
    assert found["Balance Check"] == {} and found["Cash Tie Check"] == {}
    assert len(found["Cash Flow Net Change"]) > 0


def test_a_passed_identity_expects_zero_for_every_period() -> None:
    found = expected_values(parse_files(golden()), 1)
    periods = {r[0] for r in golden()["cash_flow.csv"]["rows"]}
    assert len(periods) == 12
    assert {k[2] for k in found["Balance Check"]} == periods
    assert set(found["Balance Check"].values()) == {0}
    assert set(found["Cash Tie Check"].values()) == {0}


def test_identity_rows_must_be_there_once_with_a_known_status() -> None:
    rows = golden()["identities.csv"]["rows"]
    name = compare.CASH_IDENTITY
    with fails(f"identities.csv: needs exactly one row for {name}"):
        expected_values(
            with_rows(
                "identities.csv", "identities.csv", [r for r in rows if r[0] != name]
            ),
            1,
        )
    with fails(f"identities.csv: needs exactly one row for {name}"):
        expected_values(
            with_rows("identities.csv", "identities.csv", [*rows, rows[3]]), 1
        )
    odd = [[r[0], "MAYBE" if r[0] == name else r[1], r[2]] for r in rows]
    with fails("identities.csv: unknown status MAYBE"):
        expected_values(with_rows("identities.csv", "identities.csv", odd), 1)


def test_the_as_of_date_must_be_the_last_posting_date() -> None:
    assert golden()["as_of.csv"]["rows"][0][0] == golden()["as_of.csv"]["rows"][0][1]
    expected_values(parse_files(golden()), 1)
    with fails(
        "as_of.csv: the reference used the as-of date 2025-06-30 but the DAX measures use the last posting date 2025-12-31, run the reference without --as-of"
    ):
        expected_values(
            with_rows("as_of.csv", "as_of.csv", [["2025-06-30", "2025-12-31"]]), 1
        )
    with fails("as_of.csv: the reference had no journal lines"):
        expected_values(with_rows("as_of.csv", "as_of.csv", [["2025-06-30", ""]]), 1)
    with fails("as_of.csv: needs exactly one row"):
        expected_values(with_rows("as_of.csv", "as_of.csv", []), 1)


def test_a_real_run_with_an_earlier_as_of_is_refused(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    write_dataset(
        generate(Params(seed=42, months=12, budget_and_cash_flow=True)), source
    )
    mapping = ROOT / "mapping"
    args = ["reference", str(source), "--map", str(mapping / "statement_map.csv")]
    args += [
        "--layout",
        str(mapping / "layout.csv"),
        "--bridge",
        str(mapping / "bridge.csv"),
    ]
    for engine in ("python", "sql"):
        out = tmp_path / f"out-{engine}"
        assert (
            main(
                [*args, "--out", str(out), "--as-of", "2025-06-30", "--engine", engine]
            )
            == 0
        )
        files = load_expected(out)
        assert files["as_of.csv"][1] == [["2025-06-30", "2025-12-31"]]
        with fails(
            "as_of.csv: the reference used the as-of date 2025-06-30 but the DAX "
            "measures use the last posting date 2025-12-31, run the reference "
            "without --as-of"
        ):
            expected_values(files, 1)


def write_folder(folder: Path) -> None:
    folder.mkdir()
    for name, table in golden().items():
        if name in FILES:
            (folder / name).write_text(
                csv_text(table["rows"], ",".join(table["header"])), encoding="utf-8"
            )


def test_a_reference_folder_works_like_the_json(
    tmp_path: Path, paths: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "ref"
    write_folder(folder)
    assert load_expected(folder) == load_expected(GOLDEN)
    assert run(capsys, str(folder), str(paths[1]))[0] == 0


def test_a_reference_folder_errors(tmp_path: Path) -> None:
    folder = tmp_path / "ref"
    write_folder(folder)
    (folder / "aging_ap.csv").write_text("a,b\n1\n", encoding="utf-8")
    with fails("aging_ap.csv: a row has 1 cells, the header has 2"):
        load_expected(folder)
    (folder / "aging_ap.csv").unlink()
    with fails("aging_ap.csv: required file not found"):
        load_expected(folder)


def test_fiscal_year_by_hand() -> None:
    assert fiscal_year((2025, 12), 1) == 2025
    assert fiscal_year((2025, 6), 7) == 2025
    assert fiscal_year((2025, 7), 7) == 2026
    assert fiscal_year((2025, 12), 7) == 2026
    assert fiscal_year((2025, 3), 4) == 2025
    assert fiscal_year((2025, 4), 4) == 2026


SMALL_PERIODS = ("2025-01", "2025-02", "2025-06", "2025-07", "2025-08", "2026-01")
SMALL_ACTIVITY = (10, 20, 40, 5, 6, 100)
SMALL_BALANCE = (10, 30, 70, 75, 81, 181)


def small_files() -> compare.Files:
    rows = []
    for p, a, b in zip(SMALL_PERIODS, SMALL_ACTIVITY, SMALL_BALANCE, strict=True):
        rows.append(["PL", "P", "Profit", p, str(a)])
        rows.append(["BS", "B", "Balance", p, str(b)])
    files = golden()
    files["statements.csv"] = {
        "header": ["statement", "line_id", "label", "period", "amount_cents"],
        "rows": rows,
    }
    return parse_files(files)


def series(
    values: dict[tuple[str, str, str], int | None], line: str
) -> list[int | None]:
    return [values[(next(iter(values))[0], line, p)] for p in SMALL_PERIODS]


def test_ytd_and_prior_year_by_hand_with_january_start() -> None:
    found = statement_values(small_files(), 1)
    assert series(found["Statement Amount"], "P") == list(SMALL_ACTIVITY)
    assert series(found["YTD"], "P") == [10, 30, 70, 75, 81, 100]
    assert series(found["YTD"], "B") == list(SMALL_BALANCE)
    assert series(found["Prior Year"], "P") == [0, 0, 0, 0, 0, 10]
    assert series(found["Prior Year"], "B") == [0, 0, 0, 0, 0, 10]


def test_ytd_and_prior_year_by_hand_with_july_start() -> None:
    found = statement_values(small_files(), 7)
    assert series(found["YTD"], "P") == [10, 30, 70, 5, 11, 111]
    assert series(found["YTD"], "B") == list(SMALL_BALANCE)
    assert series(found["Prior Year"], "P") == [0, 0, 0, 0, 0, 10]


def test_prior_year_of_a_balance_carries_over_a_month_without_postings() -> None:
    files = golden()
    rows = [
        ["BS", "B", "Balance", "2025-01", "10"],
        ["BS", "B", "Balance", "2025-02", "30"],
        ["BS", "B", "Balance", "2026-05", "99"],
        ["PL", "P", "Profit", "2025-01", "10"],
        ["PL", "P", "Profit", "2025-02", "20"],
        ["PL", "P", "Profit", "2026-05", "7"],
    ]
    files["statements.csv"] = {
        "header": ["statement", "line_id", "label", "period", "amount_cents"],
        "rows": rows,
    }
    found = statement_values(parse_files(files), 1)
    assert found["Prior Year"][("Prior Year", "B", "2026-05")] == 30
    assert found["Prior Year"][("Prior Year", "P", "2026-05")] == 0
    assert found["Prior Year"][("Prior Year", "B", "2025-01")] == 0


def test_the_fiscal_option_reaches_the_comparison(
    tmp_path: Path, paths: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    code, out, _ = run(
        capsys, str(paths[0]), str(paths[1]), "--fiscal-start-month", "7"
    )
    assert code == 1
    assert any(line.startswith("mismatch: YTD") for line in out)
    assert not any(line.startswith("mismatch: Statement") for line in out)


@pytest.mark.parametrize("value", ["0", "13", "x", "-1", "1.5", "٣", ""])
def test_the_fiscal_option_rejects_bad_months(
    value: str, paths: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit):
        main(["compare", str(paths[0]), str(paths[1]), "--fiscal-start-month", value])
    assert "not a month number from 1 to 12" in capsys.readouterr().err


def test_every_query_measure_has_expected_values() -> None:
    wanted = expected_values(load_expected(GOLDEN), 1)
    assert sorted(wanted) == sorted(q.measure for q in QUERIES)
    assert all(len(v) > 0 for v in wanted.values())


KEYS = st.tuples(
    st.sampled_from([q.measure for q in QUERIES]),
    st.text(max_size=4),
    st.text(max_size=4),
)
VALUES = st.dictionaries(
    KEYS, st.none() | st.integers(-(10**18) + 1, 10**18 - 1), min_size=1, max_size=8
)


def split(
    values: dict[tuple[str, str, str], int | None],
) -> dict[str, dict[tuple[str, str, str], int | None]]:
    out: dict[str, dict[tuple[str, str, str], int | None]] = {
        q.measure: {} for q in QUERIES
    }
    for key, value in values.items():
        out[key[0]][key] = value
    return out


@given(VALUES)
def test_results_text_round_trips(
    values: dict[tuple[str, str, str], int | None],
) -> None:
    rows = [[m, k, p, "" if v is None else str(v)] for (m, k, p), v in values.items()]
    assert parse_results(csv_text(rows), "x") == values


@given(VALUES, st.data())
def test_equal_values_pass_and_one_change_is_one_line(
    values: dict[tuple[str, str, str], int | None], data: st.DataObject
) -> None:
    expected = split(values)
    assert compare_values(expected, dict(values))[0] == []
    key = data.draw(st.sampled_from(sorted(values)))
    changed = dict(values)
    changed[key] = 1 if values[key] is None else values[key] + 1  # type: ignore[operator]
    assert len(compare_values(expected, changed)[0]) == 1
    removed = dict(values)
    del removed[key]
    problems, _, absent = compare_values(expected, removed)
    if any(k[0] == key[0] for k in removed):
        assert len(problems) == 1
        assert key[0] not in absent
    else:
        assert problems == []
        assert key[0] in absent
    added = dict(values)
    added[(key[0], key[1] + "x", key[2])] = 3
    assert len(compare_values(expected, added)[0]) == 1


@given(st.text(max_size=200))
def test_results_parser_never_raises_other_errors(text: str) -> None:
    try:
        parse_results(text, "x.csv")
    except ValueError:
        pass


@given(st.text(max_size=120))
def test_expected_parser_never_raises_other_errors(text: str) -> None:
    try:
        parse_expected(text, "x.json")
    except ValueError:
        pass


def test_the_other_golden_seeds_pass(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for seed in (101, 102):
        path = ROOT / "tests" / "golden" / f"seed-{seed}.json"
        files = json.loads(path.read_text(encoding="utf-8"))["files"]
        results = tmp_path / f"{seed}.csv"
        results.write_text(csv_text(results_from(files)), encoding="utf-8")
        assert run(capsys, str(path), str(results))[0] == 0


def test_a_real_reference_run_loads_like_the_golden_file(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    write_dataset(
        generate(Params(seed=42, months=12, budget_and_cash_flow=True)), source
    )
    out = tmp_path / "out"
    mapping = ROOT / "mapping"
    args = ["reference", str(source), "--map", str(mapping / "statement_map.csv")]
    args += [
        "--layout",
        str(mapping / "layout.csv"),
        "--bridge",
        str(mapping / "bridge.csv"),
    ]
    assert main([*args, "--out", str(out)]) == 0
    found = load_expected(out)
    assert found == load_expected(GOLDEN)
    assert len(found["statements.csv"][1]) > 0


def edit_rows(name: str, change: object) -> compare.Files:
    files = golden()
    assert callable(change)
    change(files[name]["rows"])
    return parse_files(files)


def test_duplicate_and_mixed_expected_rows_are_refused() -> None:
    def twice_statement(rows: list[list[str]]) -> None:
        rows.append(list(rows[0]))

    with fails("statements.csv: a second row for REVENUE 2025-01"):
        expected_values(edit_rows("statements.csv", twice_statement), 1)

    def mixed(rows: list[list[str]]) -> None:
        rows[0][0] = "BS"

    with fails("statements.csv: line REVENUE is both PL and BS"):
        expected_values(edit_rows("statements.csv", mixed), 1)

    def odd(rows: list[list[str]]) -> None:
        rows[0][0] = "XX"

    with fails("statements.csv: statement must be PL or BS: XX"):
        expected_values(edit_rows("statements.csv", odd), 1)

    def twice_budget(rows: list[list[str]]) -> None:
        rows.append(list(rows[0]))

    with fails("budget_vs_actual.csv: a second row for Actual REVENUE 2025-01"):
        expected_values(edit_rows("budget_vs_actual.csv", twice_budget), 1)

    def twice_cash(rows: list[list[str]]) -> None:
        rows.append(list(rows[0]))

    with fails("cash_flow.csv: a second row for Cash Flow Net Change - 2025-01"):
        expected_values(edit_rows("cash_flow.csv", twice_cash), 1)

    def twice_party(rows: list[list[str]]) -> None:
        rows.append(list(rows[0]))

    with fails("aging_ar.csv: a second row for AR Current C-0001 -"):
        expected_values(edit_rows("aging_ar.csv", twice_party), 1)

    def twice_total(rows: list[list[str]]) -> None:
        total = next(r for r in rows if r[0] == "TOTAL")
        rows.append(list(total))

    with fails("aging_ap.csv: a second row for AP Current - -"):
        expected_values(edit_rows("aging_ap.csv", twice_total), 1)

    def empty_party(rows: list[list[str]]) -> None:
        rows[0][1] = ""

    with fails("aging_ar.csv: a second row for AR Current - -"):
        expected_values(edit_rows("aging_ar.csv", empty_party), 1)


@pytest.mark.parametrize("extra", [0, 1, 40])
def test_the_command_prints_a_capped_list_of_differences(
    extra: int, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    found = [f"d{n}" for n in range(MAX_SHOWN + extra)]
    monkeypatch.setattr(cli, "run_compare", lambda *a: (found, 7, []))
    assert main(["compare", "x", "y"]) == 1
    out = capsys.readouterr().out.splitlines()
    tail = [f"compare: {extra} more differences not shown"] if extra else []
    assert out == [
        *found[:MAX_SHOWN],
        *tail,
        f"compare: FAIL: {MAX_SHOWN + extra} differences, 7 values expected",
    ]
