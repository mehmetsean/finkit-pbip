import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "src" / "finkit"
CORE = [
    "model",
    "layout",
    "statements",
    "cashflow",
    "aging",
    "budget",
    "identities",
    "reference",
]
BANNED_LIBRARY = ("io", "csv", "pathlib", "os", "sys", "duckdb")
BANNED_FINKIT = (
    "readfile",
    "files",
    "colmap",
    "tables",
    "io",
    "build",
    "cli",
    "refout",
    "sqlref",
    "sqlcheck",
    "tmdlread",
    "daxspec",
    "jsonread",
    "contract",
    "compare",
    "localcheck",
    "site",
    "sitedata",
    "siteentries",
    "sitefmt",
    "sitelocal",
    "sitepages",
    "sitesvg",
)
SQL = ["sqlref", "sqlcheck"]
PYTHON_LOGIC = ("statements", "cashflow", "aging", "budget", "identities", "reference")
BANNED_IN_SQL = {
    *(x for x in BANNED_LIBRARY if x != "duckdb"),
    *(f"finkit.{x}" for x in (*BANNED_FINKIT, *PYTHON_LOGIC) if x not in SQL),
}
BANNED = {*BANNED_LIBRARY, *(f"finkit.{x}" for x in BANNED_FINKIT)}


def imported(source: str) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found.update(a.name for a in node.names)
        if isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level > 0:
                base = "finkit." + base if base else "finkit"
            found.add(base)
            found.update(f"{base}.{a.name}" for a in node.names)
    return found


def banned_in(source: str, banned: set[str] = BANNED) -> list[str]:
    return sorted(
        name
        for name in imported(source)
        if any(name == b or name.startswith(b + ".") for b in banned)
    )


@pytest.mark.parametrize("name", CORE)
def test_core_module_imports_no_io(name: str) -> None:
    source = (SRC / f"{name}.py").read_text(encoding="utf-8")
    assert banned_in(source) == []
    assert len(imported(source)) > 0


@pytest.mark.parametrize("name", SQL)
def test_sql_module_has_no_file_io_and_no_python_reference_logic(name: str) -> None:
    source = (SRC / f"{name}.py").read_text(encoding="utf-8")
    assert banned_in(source, BANNED_IN_SQL) == []
    assert "duckdb" in imported(source)


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("import duckdb", []),
        ("from finkit.aging import BUCKETS", ["finkit.aging", "finkit.aging.BUCKETS"]),
        ("from finkit import statements", ["finkit.statements"]),
        ("import finkit.cashflow", ["finkit.cashflow"]),
        ("from finkit import refout", ["finkit.refout"]),
        ("from finkit.sqlcheck import identity_rows", []),
        ("from finkit.layout import Layout", []),
        ("import csv", ["csv"]),
    ],
)
def test_the_sql_checker_finds_python_logic(source: str, expected: list[str]) -> None:
    assert banned_in(source, BANNED_IN_SQL) == expected


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("import io", ["io"]),
        ("import csv", ["csv"]),
        ("import os.path", ["os.path"]),
        ("import os.path as p", ["os.path"]),
        ("from os import path", ["os", "os.path"]),
        ("from pathlib import Path", ["pathlib", "pathlib.Path"]),
        ("from io import StringIO", ["io", "io.StringIO"]),
        ("from finkit import io", ["finkit.io"]),
        ("from finkit import layout, cli", ["finkit.cli"]),
        ("from finkit.io import load_inputs", ["finkit.io", "finkit.io.load_inputs"]),
        ("import finkit.colmap as c", ["finkit.colmap"]),
        ("from . import readfile", ["finkit.readfile"]),
        (
            "from .files import check_folder",
            ["finkit.files", "finkit.files.check_folder"],
        ),
        ("from finkit import tables", ["finkit.tables"]),
        (
            "from finkit.build import write_tables",
            ["finkit.build", "finkit.build.write_tables"],
        ),
        ("from finkit import refout", ["finkit.refout"]),
        ("import sys", ["sys"]),
        ("import duckdb", ["duckdb"]),
        ("from finkit import sqlref", ["finkit.sqlref"]),
        (
            "from finkit.sqlcheck import identity_rows",
            ["finkit.sqlcheck", "finkit.sqlcheck.identity_rows"],
        ),
    ],
)
def test_the_checker_finds_banned_imports(source: str, expected: list[str]) -> None:
    assert banned_in(source) == expected


@pytest.mark.parametrize(
    "source",
    [
        "import heapq",
        "from dataclasses import dataclass",
        "from datetime import date",
        "from finkit.model import Inputs",
        "from finkit import layout",
        "from . import statements",
        "import finkit.aging",
        "from finkit.identitiesx import y",
    ],
)
def test_the_checker_allows_core_imports(source: str) -> None:
    assert banned_in(source) == []


def test_every_banned_finkit_module_exists() -> None:
    names = {p.stem for p in SRC.glob("*.py")}
    assert set(BANNED_FINKIT) <= names
    assert names.isdisjoint(set(CORE) & set(BANNED_FINKIT))
