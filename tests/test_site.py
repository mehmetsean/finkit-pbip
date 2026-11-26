import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from decimal import Decimal
from html import unescape
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from hypothesis import given
from hypothesis import strategies as st

from finkit.cli import main
from finkit.notice import DISCLAIMER, LICENSE_LINE, SCOPE
from finkit.sitedata import SEEDS
from finkit.sitefmt import money
from finkit.sitelocal import MODULES, PYODIDE_SRI, PYODIDE_URL, PYODIDE_VERSION
from finkit.tables import TABLES
from site_helpers import ROOT, Page, data_rows, golden, parse

SRC = ROOT / "src" / "finkit"
PAGES = (
    "index.html",
    "pl.html",
    "balance-sheet.html",
    "cash-flow.html",
    "aging.html",
    "budget.html",
    "measures.html",
    "model.html",
    "local.html",
)


@pytest.fixture(scope="module", params=SEEDS)
def case(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> tuple[int, Path]:
    seed: int = request.param
    out = tmp_path_factory.mktemp("site") / "out"
    assert main(["site", "--out", str(out), "--seed", str(seed)]) == 0
    return seed, out


@pytest.fixture(scope="module")
def site(case: tuple[int, Path]) -> Path:
    return case[1]


@pytest.fixture(scope="module")
def seed(case: tuple[int, Path]) -> int:
    return case[0]


@pytest.fixture(scope="module")
def pages(site: Path) -> dict[str, Page]:
    return {n: parse((site / n).read_text(encoding="utf-8")) for n in PAGES}


def shown(cents: str) -> str:
    return f"{Decimal(cents) / 100:,.2f}"


def cells(page: Page, caption: str) -> list[list[dict[str, object]]]:
    found = [t for t in page.tables if t["caption"] == caption]
    assert len(found) == 1
    return data_rows(found[0])


def number_cells(page: Page) -> list[dict[str, object]]:
    return [c for t in page.tables for r in data_rows(t) for c in r if c["links"]]


def test_money_has_hand_derived_values() -> None:
    assert money("0") == "0.00"
    assert money("5") == "0.05"
    assert money("-5") == "-0.05"
    assert money("100") == "1.00"
    assert money("123456789") == "1,234,567.89"
    assert money("-100000") == "-1,000.00"
    assert money("99999999999999999") == "999,999,999,999,999.99"


def test_money_rejects_text_that_is_not_cents() -> None:
    with pytest.raises(
        ValueError, match="^" + re.escape("not a whole number of cents: 'x'") + "$"
    ):
        money("x")


@given(st.integers(min_value=-(10**17), max_value=10**17))
def test_money_agrees_with_decimal_formatting(value: int) -> None:
    assert money(str(value)) == shown(str(value))


def test_the_profit_and_loss_equals_the_golden_file(
    pages: dict[str, Page], seed: int
) -> None:
    rows = cells(pages["pl.html"], "Profit and loss by period")
    expected = [r for r in golden(seed)["statements.csv"] if r[0] == "PL"]
    periods = sorted({r[3] for r in expected})
    assert len(rows) == 7
    assert len(expected) == 7 * len(periods)
    seen = 0
    for row in rows:
        line = [r for r in expected if r[2] == row[0]["text"]]
        assert [r[3] for r in line] == periods
        for cell, want in zip(row[1:], line, strict=True):
            assert cell["links"][0]["data-cents"] == want[4]  # type: ignore[index]
            assert cell["text"] == shown(want[4])
            seen += 1
    assert seen == len(expected)
    assert rows[0][0]["text"] == "Revenue"
    if seed == 42:
        assert rows[0][1]["text"] == "125,095.56"


def test_the_balance_sheet_equals_the_golden_file(
    pages: dict[str, Page], seed: int
) -> None:
    rows = cells(pages["balance-sheet.html"], "Balance sheet by period")
    expected = [r for r in golden(seed)["statements.csv"] if r[0] == "BS"]
    flat = [c for row in rows for c in row[1:]]
    assert len(flat) == len(expected) > 100
    assert [c["links"][0]["data-cents"] for c in flat] == [r[4] for r in expected]  # type: ignore[index]
    assert [c["text"] for c in flat] == [shown(r[4]) for r in expected]


def test_the_cash_flow_equals_the_golden_file(
    pages: dict[str, Page], seed: int
) -> None:
    rows = cells(pages["cash-flow.html"], "Cash flow by period")
    expected = golden(seed)["cash_flow.csv"]
    assert len(rows) == len(expected) > 6
    for row, want in zip(rows, expected, strict=True):
        assert row[0]["text"] == want[0]
        assert [c["text"] for c in row[1:]] == [shown(x) for x in want[1:]]
        links = [c["links"][0]["href"] for c in row[1:]]  # type: ignore[index]
        assert links == ["measures.html#e-cash-part"] * 5 + ["measures.html#e-cash-net"]
    if seed == 42:
        assert rows[0][6]["text"] == "760,000.00"


def test_the_aging_equals_the_golden_file(pages: dict[str, Page], seed: int) -> None:
    for caption, name, scope in (
        ("Open receivables by customer", "aging_ar.csv", "ar"),
        ("Open payables by vendor", "aging_ap.csv", "ap"),
    ):
        rows = cells(pages["aging.html"], caption)
        expected = golden(seed)[name]
        assert len(rows) == len(expected) > 1
        for row, want in zip(rows, expected, strict=True):
            who = "Total" if want[0] == "TOTAL" else want[1]
            assert row[0]["text"] == who
            assert [c["text"] for c in row[1:]] == [shown(x) for x in want[2:]]
            hrefs = [c["links"][0]["href"] for c in row[1:]]  # type: ignore[index]
            keys = [f"{scope}-{i}" for i in range(5)] + [f"{scope}-total"]
            assert hrefs == [f"measures.html#e-{k}" for k in keys]
    first = cells(pages["aging.html"], "Open receivables by customer")[0]
    if seed == 42:
        assert first[0]["text"] == "C-0001"
        assert first[1]["text"] == "24,982.24"


def test_the_budget_equals_the_golden_file(pages: dict[str, Page], seed: int) -> None:
    rows = cells(pages["budget.html"], "Budget against actual")
    expected = golden(seed)["budget_vs_actual.csv"]
    assert len(rows) == len(expected) == 84
    blanks = 0
    for row, want in zip(rows, expected, strict=True):
        assert row[0]["text"] == f"{want[0]} {want[2]}"
        assert [c["text"] for c in row[1:4]] == [shown(x) for x in want[3:6]]
        if want[6] == "":
            assert row[4]["text"] == "none"
            blanks += 1
        else:
            assert row[4]["links"][0]["data-bp"] == want[6]  # type: ignore[index]
            assert row[4]["text"] == str(int(want[6]))
    assert blanks == sum(1 for r in expected if r[6] == "")
    if seed == 42:
        assert rows[0][4]["text"] == "-2308"


def test_every_number_on_every_page_was_checked_against_the_golden_file(
    pages: dict[str, Page], seed: int
) -> None:
    counts = {n: len(number_cells(p)) for n, p in pages.items()}
    assert counts["pl.html"] == 84
    assert counts["balance-sheet.html"] == 168
    assert counts["cash-flow.html"] == 72
    want = golden(seed)
    assert counts["aging.html"] == 6 * (
        len(want["aging_ar.csv"]) + len(want["aging_ap.csv"])
    )
    budget = want["budget_vs_actual.csv"]
    assert counts["budget.html"] == 3 * len(budget) + sum(
        1 for r in budget if r[6] != ""
    )
    for name in ("index.html", "measures.html", "model.html", "local.html"):
        assert counts[name] == 0


def test_every_link_resolves(site: Path, pages: dict[str, Page]) -> None:
    checked = 0
    for name, page in pages.items():
        for tag, attrs in page.tags:
            for key in ("href", "src"):
                if tag in ("a", "link", "script") and key in attrs:
                    parts = urlsplit(attrs[key])
                    assert parts.scheme == "" and parts.netloc == "", (name, attrs)
                    target = parts.path or name
                    assert (site / target).is_file(), (name, attrs[key])
                    if parts.fragment:
                        other = pages.get(target)
                        assert other is not None, (name, attrs[key])
                        assert parts.fragment in other.ids, (name, attrs[key])
                    checked += 1
    assert checked > 700


def sections(site: Path) -> dict[str, str]:
    html = (site / "measures.html").read_text(encoding="utf-8")
    found = re.findall(r'<section id="([a-z0-9-]+)">(.*?)</section>', html, re.S)
    return dict(found)


def test_a_measure_section_has_the_name_dax_python_and_checks(site: Path) -> None:
    found = sections(site)
    pl = found["e-pl"]
    assert "<strong>Statement Amount</strong>" in pl
    assert "SUMX(" in pl
    assert "BridgeLeaf[factor]" in pl
    assert 'href="#py-statements"' in pl
    for name in (
        "journal entries balance",
        "layout totals equal the account type totals",
    ):
        assert name in pl
    assert pl.count("PASS") == 2
    assert "Measure: none" in found["e-cash-part"]
    assert "<strong>Cash Flow Net Change</strong>" in found["e-cash-net"]
    assert "<strong>AP Over 90</strong>" in found["e-ap-4"]
    assert "<strong>Variance Percent</strong>" in found["e-budget-bp"]
    assert "py-statements" in found and "py-budget" in found


def test_the_dax_on_the_page_is_text_from_the_model_files(site: Path) -> None:
    tmdl = "\n".join(
        p.read_text(encoding="utf-8")
        for p in (ROOT / "model" / "FinKit.SemanticModel").rglob("*.tmdl")
    )
    checked = 0
    for key, body in sections(site).items():
        match = re.search(r"<pre tabindex=\"0\"><code>(.*?)</code></pre>", body, re.S)
        if key.startswith("e-") and match:
            for line in unescape(match.group(1)).splitlines():
                assert line.strip() in tmdl, (key, line)
                checked += 1
    assert checked > 100


def test_every_identity_in_the_reference_output_is_linked_somewhere(
    site: Path, seed: int
) -> None:
    html = (site / "measures.html").read_text(encoding="utf-8")
    names = [r[0] for r in golden(seed)["identities.csv"]]
    assert len(names) == 8
    for name in names:
        assert name in html


def test_the_identity_status_on_the_page_comes_from_the_reference_output(
    site: Path, seed: int
) -> None:
    found = sections(site)["e-ar-2"]
    want = {r[0]: r for r in golden(seed)["identities.csv"]}
    for name in (
        "aging buckets equal open receivables",
        "open receivables equal the control account",
    ):
        status, detail = want[name][1], want[name][2]
        assert f"<td>{status}</td><td>{detail}</td>" in found
    assert "open payables" not in found


def test_the_model_page_lists_the_tables_and_relationships(
    site: Path, pages: dict[str, Page]
) -> None:
    contract = json.loads((ROOT / "contract" / "model.json").read_text("utf-8"))
    page = pages["model.html"]
    rows = cells(page, "Model tables")
    note = (
        "TimeCalc is a calculation group and MetricSelector is a field parameter "
        "table. Neither has a relationship, and neither was run on an engine."
    )
    assert note in (site / "model.html").read_text(encoding="utf-8")
    assert [r[0]["text"] for r in rows] == sorted(contract["tables"])
    rels = cells(page, "Relationships")
    assert len(rels) == len(contract["relationships"]) == 11
    pairs = sorted((r[0]["text"], r[1]["text"]) for r in rels)
    want = sorted(
        tuple(x.split(" | ")[0].split(" -> ")) for x in contract["relationships"]
    )
    assert pairs == want
    html = (site / "model.html").read_text(encoding="utf-8")
    assert html.count('<g class="rel" ') == 11
    assert html.count('<g class="box ') == 13
    for table in contract["tables"]:
        assert f'data-table="{table}"' in html
    for want in contract["relationships"]:
        left, right = want.split(" | ")[0].split(" -> ")
        assert f'data-from="{left}" data-to="{right}"' in html
    assert "<svg" in html and "<title" in html
    assert "<img" not in html


def test_the_mutation_table_equals_the_stored_results(pages: dict[str, Page]) -> None:
    stored = json.loads(
        (ROOT / "benchmarks" / "results" / "mutations.json").read_text("utf-8")
    )
    rows = cells(pages["model.html"], "Planted defects caught")
    assert len(rows) == len(stored["classes"]) + 1 == 10
    for row, (label, want) in zip(rows, stored["classes"].items(), strict=False):
        assert row[0]["text"] == label
        assert [c["text"] for c in row[1:4]] == [
            str(want["total"]),
            str(want["baseline"]),
            str(want["pipeline"]),
        ]
    last = rows[-1]
    assert [c["text"] for c in last[:4]] == [
        "all",
        str(stored["mutants"]),
        str(stored["baseline"]),
        str(stored["pipeline"]),
    ]
    assert (stored["mutants"], stored["baseline"], stored["pipeline"]) == (45, 10, 45)


def test_the_banner_says_synthetic_data_on_every_page(site: Path, seed: int) -> None:
    for name in PAGES:
        html = (site / name).read_text(encoding="utf-8")
        assert "Synthetic data." in html
        assert f"seed {seed}" in html


def test_no_file_has_a_dash_or_a_non_ascii_character(site: Path) -> None:
    files = sorted(site.iterdir())
    assert len(files) == 13
    for path in files:
        text = path.read_text(encoding="utf-8")
        for char in text:
            assert char.isascii(), (path.name, char)
            assert char == "-" or unicodedata.category(char) != "Pd"
        assert "co-authored" not in text.lower()


def test_the_site_has_only_text_files(site: Path) -> None:
    assert {p.suffix for p in site.iterdir()} == {".html", ".css", ".js", ".json", ""}
    for path in site.iterdir():
        assert path.is_file() and not path.is_symlink()


def test_the_site_is_deterministic(tmp_path: Path) -> None:
    first, second = tmp_path / "a", tmp_path / "b"
    assert main(["site", "--out", str(first)]) == 0
    assert main(["site", "--out", str(second)]) == 0
    assert main(["site", "--out", str(first)]) == 0
    names = sorted(p.name for p in first.iterdir())
    assert names == sorted(p.name for p in second.iterdir())
    assert len(names) == 13
    for name in names:
        assert (first / name).read_bytes() == (second / name).read_bytes()


def test_another_seed_builds_a_different_site(tmp_path: Path) -> None:
    assert main(["site", "--out", str(tmp_path / "s"), "--seed", "101"]) == 0
    html = (tmp_path / "s" / "pl.html").read_text(encoding="utf-8")
    assert "seed 101" in html
    first = golden(101)["statements.csv"][0]
    assert f'data-cents="{first[4]}"' in html


def test_a_seed_that_is_not_listed_is_refused(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="^2$"):
        main(["site", "--out", str(tmp_path / "s"), "--seed", "7"])


def test_a_folder_with_other_files_is_left_alone(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (out / ".DS_Store").write_text("x", encoding="utf-8")
    assert main(["site", "--out", str(out)]) == 1
    assert [p.name for p in out.iterdir()] == [".DS_Store"]


def test_an_output_path_that_is_a_file_or_a_link_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    plain = tmp_path / "file"
    plain.write_text("x", encoding="utf-8")
    assert main(["site", "--out", str(plain)]) == 1
    assert "file: the output path is not a folder" in capsys.readouterr().err
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real)
    assert main(["site", "--out", str(link)]) == 1
    assert "link: the output folder is a link" in capsys.readouterr().err
    assert list(real.iterdir()) == []


def test_a_link_inside_the_folder_is_refused(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    target = tmp_path / "target.txt"
    target.write_text("keep", encoding="utf-8")
    (out / "style.css").symlink_to(target)
    assert main(["site", "--out", str(out)]) == 1
    assert target.read_text(encoding="utf-8") == "keep"


def test_a_folder_inside_the_site_folder_is_refused(tmp_path: Path) -> None:
    out = tmp_path / "out"
    (out / "style.css").mkdir(parents=True)
    assert main(["site", "--out", str(out)]) == 1


def test_the_default_output_folder_is_site(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    assert main(["site"]) == 0
    assert (tmp_path / "site" / "index.html").is_file()
    assert "site: wrote 13 files to site" in capsys.readouterr().out


def test_only_the_local_page_has_a_script_or_a_remote_host(
    site: Path, pages: dict[str, Page]
) -> None:
    for name, page in pages.items():
        scripts = [a for t, a in page.tags if t == "script"]
        html = (site / name).read_text(encoding="utf-8")
        csp = re.search(r'Content-Security-Policy" content="([^"]*)"', html)
        assert csp is not None
        if name == "local.html":
            assert [s["src"] for s in scripts] == ["local.js"]
            assert "https://cdn.jsdelivr.net" in csp.group(1)
        else:
            assert scripts == []
            assert "http" not in csp.group(1)
            assert "script-src" not in csp.group(1)
            assert "http://" not in html and "https://" not in html.replace(
                "https://www.linkedin.com/in/mstuzunkan", ""
            )


def test_the_script_never_sends_the_files_anywhere(site: Path) -> None:
    js = (site / "local.js").read_text(encoding="utf-8")
    for banned in ("XMLHttpRequest", "sendBeacon", "WebSocket", "EventSource"):
        assert banned not in js
    assert "import(" not in js and "eval(" not in js and "innerHTML" not in js
    assert re.findall(r"fetch\(([^,)]*)", js) == ['"finkit_bundle.json"']
    assert js.count("https://") == 0
    assert 'method: "POST"' not in js and "FormData" not in js


def test_the_page_pins_the_runtime(site: Path) -> None:
    html = (site / "local.html").read_text(encoding="utf-8")
    assert f"v{PYODIDE_VERSION}/full/pyodide.js" in PYODIDE_URL
    assert PYODIDE_URL.startswith("https://cdn.jsdelivr.net/pyodide/v")
    assert re.fullmatch(r"sha384-[A-Za-z0-9+/]{64}", PYODIDE_SRI)
    assert f'data-pyodide-url="{PYODIDE_URL}"' in html
    assert f'data-pyodide-sri="{PYODIDE_SRI}"' in html
    assert "stay in this browser tab" in html
    assert "Nothing is\nuploaded" in html


def test_the_bundle_is_the_source_and_runs_alone(site: Path, tmp_path: Path) -> None:
    bundle = json.loads((site / "finkit_bundle.json").read_text(encoding="utf-8"))
    assert sorted(bundle["modules"]) == sorted(f"finkit/{m}.py" for m in MODULES)
    for path, text in bundle["modules"].items():
        assert text == (SRC / Path(path).name).read_text(encoding="utf-8")
    assert sorted(bundle["tables"]) == sorted(TABLES)
    assert bundle["tables"]["journal_lines"]["required"] is True
    assert bundle["tables"]["customers"]["required"] is False
    assert bundle["defaults"]["map"] == (
        ROOT / "mapping" / "statement_map.csv"
    ).read_text(encoding="utf-8")
    for name in ("layout", "bridge"):
        text = (ROOT / "mapping" / f"{name}.csv").read_text(encoding="utf-8")
        assert bundle["defaults"][name] == text
    fresh = tmp_path / "fresh"
    for path, text in bundle["modules"].items():
        target = fresh / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    from helpers import FILES, MAP

    payload = json.dumps(
        {
            "files": {k.removesuffix(".csv"): v for k, v in FILES.items()},
            "column_map": "",
            "map": MAP,
            "layout": SMALL_LAYOUT,
            "bridge": SMALL_BRIDGE,
        }
    )
    code = (
        "import sys, json\n"
        "sys.modules['duckdb'] = None\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "from finkit.localcheck import run_json\n"
        "print(run_json(sys.stdin.read()))\n"
    )
    done = subprocess.run(
        [sys.executable, "-I", "-c", code, str(fresh)],
        input=payload,
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    )
    result = json.loads(done.stdout)
    assert result["ok"] is True
    rows = {(r[1], r[3]): r[4] for r in result["statements"]}
    assert rows[("REVENUE", "2025-01")] == "12500"
    assert len(rows) == 9 * 2


SMALL_LAYOUT = """line_id,statement,label,order
REVENUE,PL,Revenue,10
RENT,PL,Rent,20
NET_INCOME,PL,Net income,30
CASH,BS,Cash,10
AR,BS,Receivables,20
TOTAL_ASSETS,BS,Total assets,30
AP,BS,Payables,40
CURRENT_EARNINGS,BS,Current earnings,50
TOTAL_LE,BS,Total liabilities and equity,60
"""

SMALL_BRIDGE = """parent_id,child_id,sign
NET_INCOME,REVENUE,1
NET_INCOME,RENT,-1
TOTAL_ASSETS,CASH,1
TOTAL_ASSETS,AR,1
CURRENT_EARNINGS,NET_INCOME,1
TOTAL_LE,AP,1
TOTAL_LE,CURRENT_EARNINGS,1
"""


def test_the_bundle_modules_import_only_each_other_and_the_standard_library() -> None:
    from test_core_imports import imported

    allowed = {f"finkit.{m}" for m in MODULES}
    for name in MODULES:
        source = (SRC / f"{name}.py").read_text(encoding="utf-8")
        for module in imported(source):
            top = module.split(".")[0]
            if top == "finkit":
                assert any(
                    module == a
                    or a.startswith(module + ".")
                    or module.startswith(a + ".")
                    for a in allowed | {"finkit"}
                ), (name, module)
            else:
                assert top in sys.stdlib_module_names, (name, module)


def test_every_page_is_built_for_keyboard_and_screen_reader_use(
    site: Path, pages: dict[str, Page]
) -> None:
    for name, page in pages.items():
        html = (site / name).read_text(encoding="utf-8")
        assert '<html lang="en">' in html
        assert 'name="viewport"' in html
        assert [t for t, _ in page.tags].count("h1") == 1
        assert 'class="skip" href="#main"' in html
        assert "main" in page.ids
        assert any(t == "nav" and a.get("aria-label") == "Pages" for t, a in page.tags)
        for _, attrs in page.tags:
            assert attrs.get("tabindex", "0") in ("0", "-1")
        for table in page.tables:
            assert table["caption"]
            head = table["rows"][0]  # type: ignore[index]
            assert all(c["tag"] == "th" and c["attrs"]["scope"] == "col" for c in head)
        label_for = {a["for"] for t, a in page.tags if t == "label" and "for" in a}
        for tag, attrs in page.tags:
            if tag in ("input", "select") and attrs.get("type") != "hidden":
                assert attrs["id"] in label_for or name == "local.html", (name, attrs)
    local = pages["local.html"]
    controls = [a for t, a in local.tags if t in ("input", "button", "select")]
    assert len(controls) >= 13
    text = (site / "local.html").read_text(encoding="utf-8")
    wrapped = re.findall(r'<label><input type="checkbox" id="use-default"', text)
    for attrs in controls:
        if attrs.get("type") == "file":
            assert attrs["id"] in {
                a["for"] for t, a in local.tags if t == "label" and "for" in a
            }
        if "tabindex" in attrs:
            assert attrs["tabindex"] != "-1"
    assert len(wrapped) == 1


def test_the_site_shows_the_disclaimer_and_the_license_line(site: Path) -> None:
    for name in PAGES:
        html = (site / name).read_text(encoding="utf-8")
        footer = html.split("<footer>", 1)[1]
        assert f"<p>{DISCLAIMER}</p>" in footer
        assert f"<p>{LICENSE_LINE}</p>" in footer
        assert f"<p>{SCOPE}</p>" in footer
        assert LICENSE_LINE.startswith("All rights reserved by Mehmet Tuzunkan.")
        assert LICENSE_LINE.endswith("https://www.linkedin.com/in/mstuzunkan")


def test_every_copy_of_the_disclaimer_is_the_full_text(site: Path) -> None:
    start = "Decision support only."
    assert DISCLAIMER.startswith(start + " Not legal, tax, accounting or assurance")
    docs = [ROOT / "README.md", ROOT / "DATA.md", ROOT / "CHANGELOG.md"]
    docs += sorted(ROOT.glob("docs/**/*.md"))
    built = [site / name for name in PAGES] + [site / "local.js"]
    counts = {}
    for path in [*docs, *built, SRC / "site_assets" / "local.js"]:
        text = path.read_text(encoding="utf-8")
        assert text.count(start) == text.count(DISCLAIMER), path.name
        counts[path.name] = text.count(DISCLAIMER)
    for name in ("README.md", "limits.md", "benchmark.md", "mapping.md", "spec.md"):
        assert counts[name] == 1, name
    for path in built:
        assert counts[path.name] == 1, path.name
    sources = [p for p in SRC.glob("*.py") if p.name != "notice.py"]
    assert len(sources) > 20
    for path in sources:
        assert start not in path.read_text(encoding="utf-8"), path.name


def test_a_clean_error_when_the_repo_files_are_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("finkit.sitedata.__file__", str(tmp_path / "a" / "b" / "c.py"))
    assert main(["site", "--out", str(tmp_path / "out")]) == 1
    assert "Error: the site needs a checkout of the repo (model/ is missing)" in (
        capsys.readouterr().err
    )
    assert not (tmp_path / "out").exists()


def test_each_page_links_its_numbers_to_the_right_measure_section(
    pages: dict[str, Page],
) -> None:
    expect = {
        "pl.html": {"measures.html#e-pl"},
        "balance-sheet.html": {"measures.html#e-bs"},
        "budget.html": {
            "measures.html#e-budget-actual",
            "measures.html#e-budget-budget",
            "measures.html#e-budget-variance",
            "measures.html#e-budget-bp",
        },
    }
    for name, hrefs in expect.items():
        found = {c["links"][0]["href"] for c in number_cells(pages[name])}  # type: ignore[index]
        assert found == hrefs


def test_the_file_size_limit_in_the_script_matches_the_page_and_the_readme(
    site: Path,
) -> None:
    js = (site / "local.js").read_text(encoding="utf-8")
    assert "const MAX_FILE_BYTES = 20 * 1000 * 1000;" in js
    assert "Files over 20 MB are refused" in (site / "local.html").read_text("utf-8")
    assert "refuses a file over 20 MB" in (ROOT / "README.md").read_text("utf-8")
    assert "const LOAD_TIMEOUT_MS = 180000;" in js
    assert "controller.abort()" in js and "did not load" in js


def test_the_docs_name_the_pinned_runtime_version() -> None:
    for name in ("README.md", "THIRD_PARTY_NOTICES.md"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert f"Pyodide {PYODIDE_VERSION}" in text


def test_a_measure_or_check_name_the_model_lacks_is_a_build_error() -> None:
    from finkit.sitedata import load_site_data
    from finkit.sitepages import _identity_rows, _measure_text

    data = load_site_data(ROOT, 42)
    with pytest.raises(ValueError) as caught:
        _measure_text(data, "Leaf Activity")
    assert str(caught.value) == (
        "measure 'Leaf Activity' is not a public measure of the model"
    )
    with pytest.raises(ValueError) as caught:
        _measure_text(data, "No Such Measure")
    assert str(caught.value) == (
        "measure 'No Such Measure' is not a public measure of the model"
    )
    with pytest.raises(ValueError) as caught:
        _identity_rows(data, ("no such check",), "x")
    assert (
        str(caught.value) == "identity 'no such check' is not in the reference output"
    )


def test_a_table_without_a_place_in_the_drawing_is_a_build_error() -> None:
    from finkit.sitesvg import relationship_svg

    with pytest.raises(ValueError) as caught:
        relationship_svg((), ["FactGL", "NewTable"])
    assert str(caught.value) == "the diagram has no place for table 'NewTable'"


def test_each_kind_of_number_links_to_the_expected_measure(
    site: Path, pages: dict[str, Page]
) -> None:
    found = sections(site)

    def measure_of(href: str) -> str:
        key = href.split("#")[1]
        match = re.search(r"<strong>([^<]*)</strong>", found[key])
        return match.group(1) if match else "none"

    def first_link(row: list[dict[str, object]], col: int) -> str:
        return str(row[col]["links"][0]["href"])  # type: ignore[index]

    pl = cells(pages["pl.html"], "Profit and loss by period")
    by_label = {str(r[0]["text"]): r for r in pl}
    assert measure_of(first_link(by_label["Revenue"], 1)) == "Statement Amount"
    assert measure_of(first_link(by_label["Net income"], 12)) == "Statement Amount"
    assert first_link(by_label["Net income"], 12) == "measures.html#e-pl"
    bs = {
        str(r[0]["text"]): r
        for r in cells(pages["balance-sheet.html"], "Balance sheet by period")
    }
    assert first_link(bs["Cash"], 3) == "measures.html#e-bs"
    assert measure_of(first_link(bs["Cash"], 3)) == "Statement Amount"
    cash = cells(pages["cash-flow.html"], "Cash flow by period")[0]
    assert measure_of(first_link(cash, 6)) == "Cash Flow Net Change"
    assert measure_of(first_link(cash, 1)) == "none"
    ar = cells(pages["aging.html"], "Open receivables by customer")[0]
    assert [measure_of(first_link(ar, i)) for i in range(1, 7)] == [
        "AR Current",
        "AR 1 to 30",
        "AR 31 to 60",
        "AR 61 to 90",
        "AR Over 90",
        "none",
    ]
    ap = cells(pages["aging.html"], "Open payables by vendor")[0]
    assert measure_of(first_link(ap, 5)) == "AP Over 90"
    budget = cells(pages["budget.html"], "Budget against actual")[0]
    assert [measure_of(first_link(budget, i)) for i in range(1, 5)] == [
        "Actual",
        "Budget",
        "Variance",
        "Variance Percent",
    ]


def test_a_failed_write_leaves_the_old_site_and_no_temp_folder(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    out = tmp_path / "out"
    assert main(["site", "--out", str(out)]) == 0
    before = {p.name: p.read_bytes() for p in out.iterdir()}
    real = Path.write_text

    def failing(self: Path, *args: object, **kwargs: object) -> int:
        if self.name == "pl.html":
            raise OSError(28, "No space left on device")
        return real(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "write_text", failing)
    assert main(["site", "--out", str(out), "--seed", "101"]) == 1
    err = capsys.readouterr().err
    assert err == "Error: out: could not write the site (No space left on device)\n"
    assert {p.name: p.read_bytes() for p in out.iterdir()} == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ["out"]
    fresh = tmp_path / "fresh"
    assert main(["site", "--out", str(fresh)]) == 1
    assert not fresh.exists()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["out"]


def test_an_output_folder_under_a_file_is_a_clean_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    plain = tmp_path / "plain"
    plain.write_text("x", encoding="utf-8")
    assert main(["site", "--out", str(plain / "out")]) == 1
    err = capsys.readouterr().err
    assert err.startswith("Error: out: could not write the site (")
    assert "Traceback" not in err


def test_a_folder_that_cannot_be_written_is_a_clean_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0o500)
    try:
        if os.access(locked, os.W_OK):
            pytest.skip("the folder stays writable for this user")
        assert main(["site", "--out", str(locked / "out")]) == 1
        err = capsys.readouterr().err
        assert err == "Error: out: could not write the site (Permission denied)\n"
    finally:
        locked.chmod(0o700)


@pytest.mark.parametrize("name", ["style.css", "index.html", "local.js"])
def test_a_folder_with_a_site_file_name_but_no_marker_is_left_alone(
    name: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    holder = tmp_path / "holder"
    holder.mkdir()
    (holder / name).write_text("mine", encoding="utf-8")
    monkeypatch.chdir(holder)
    assert main(["site", "--out", "."]) == 1
    assert capsys.readouterr().err == (
        "Error: holder: the folder has no .finkit-site file from finkit site, "
        "so it is not replaced\n"
    )
    assert [p.name for p in holder.iterdir()] == [name]
    assert (holder / name).read_text(encoding="utf-8") == "mine"


def test_a_marker_with_other_content_does_not_count(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (out / ".finkit-site").write_text("mine", encoding="utf-8")
    (out / "style.css").write_text("mine", encoding="utf-8")
    assert main(["site", "--out", str(out)]) == 1
    assert (out / "style.css").read_text(encoding="utf-8") == "mine"


def test_an_empty_existing_folder_is_filled_and_then_replaced(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    assert main(["site", "--out", str(out)]) == 0
    assert (out / ".finkit-site").read_text(
        encoding="utf-8"
    ) == "written by finkit site\n"
    assert main(["site", "--out", str(out), "--seed", "102"]) == 0
    assert "seed 102" in (out / "index.html").read_text(encoding="utf-8")


def test_the_marker_is_written_and_moved_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    written: list[str] = []
    moved: list[str] = []
    real_write = Path.write_text
    real_replace = os.replace

    def spy_write(self: Path, *args: object, **kwargs: object) -> int:
        written.append(self.name)
        return real_write(self, *args, **kwargs)  # type: ignore[arg-type]

    def spy_replace(src: Path, dst: Path) -> None:
        moved.append(Path(dst).name)
        real_replace(src, dst)

    monkeypatch.setattr(Path, "write_text", spy_write)
    monkeypatch.setattr(os, "replace", spy_replace)
    assert main(["site", "--out", str(tmp_path / "out")]) == 0
    assert len(written) > 5
    assert written[0] == ".finkit-site"
    assert moved[0] == ".finkit-site"
    assert sorted(moved) == sorted(written)


def test_a_crash_after_the_first_move_leaves_a_folder_that_a_rerun_replaces(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "out"
    real_replace = os.replace
    count = {"n": 0}

    def crashing(src: Path, dst: Path) -> None:
        count["n"] += 1
        if count["n"] == 3:
            raise OSError(5, "Input/output error")
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", crashing)
    assert main(["site", "--out", str(out)]) == 1
    assert (out / ".finkit-site").is_file()
    assert len(list(out.iterdir())) == 2
    monkeypatch.setattr(os, "replace", real_replace)
    assert main(["site", "--out", str(out), "--seed", "101"]) == 0
    assert "seed 101" in (out / "index.html").read_text(encoding="utf-8")


def test_an_oserror_without_a_message_is_a_clean_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def failing(self: Path, *args: object, **kwargs: object) -> int:
        raise OSError("no code")

    assert OSError("no code").strerror is None
    monkeypatch.setattr(Path, "write_text", failing)
    assert main(["site", "--out", str(tmp_path / "out")]) == 1
    err = capsys.readouterr().err
    assert err == "Error: out: could not write the site (unknown error)\n"


def test_the_limits_page_says_that_no_browser_test_runs() -> None:
    limits = (ROOT / "docs" / "limits.md").read_text(encoding="utf-8")
    section = limits.split("## No browser test runs in this repo", 1)[1]
    section = section.split("\n## ", 1)[0]
    assert "No browser test is in this repo or in the workflow" in section
    assert "`grep -ci playwright .github/workflows/ci.yml` prints 0" in section
    assert '`git ls-files | grep -c "\\.mjs$"` prints 0' in section
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "playwright" not in ci.lower()
    design = (ROOT / "docs" / "design.md").read_text(encoding="utf-8")
    assert "check.mjs" not in design and "pages passed" not in design
    if not (ROOT / ".git").exists() or shutil.which("git") is None:
        pytest.skip("not a git checkout")
    tracked = subprocess.run(
        ["git", "ls-files"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    ).stdout.splitlines()
    assert len(tracked) > 100
    assert [x for x in tracked if x.endswith(".mjs")] == []


def test_the_diagram_boxes_do_not_overlap() -> None:
    from finkit.sitesvg import BOX_H, BOX_W, BOXES, HEIGHT, WIDTH

    spots = sorted(BOXES.items())
    assert len(spots) == 13
    for i, (name, (x, y)) in enumerate(spots):
        assert 0 <= x <= WIDTH - BOX_W and 0 <= y <= HEIGHT - BOX_H, name
        for other, (a, b) in spots[i + 1 :]:
            assert abs(x - a) >= BOX_W or abs(y - b) >= BOX_H, (name, other)
