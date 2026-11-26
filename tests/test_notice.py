import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from finkit.cli import main
from finkit.files import check_folder
from finkit.notice import DISCLAIMER as FULL
from finkit.notice import NAME, SAMPLE_TEXT, TEXT
from finkit.refout import REFERENCE_FILES
from test_cli_reference import setup
from test_files import make_model

ROOT = Path(__file__).resolve().parent.parent
PLAIN = (
    "model/FinKit.Report",
    "model/FinKit.SemanticModel",
    "contract",
    "queries",
)
SAMPLE = ("mapping", "tests/golden", "benchmarks/results")
LICENSE = (
    "All rights reserved by Mehmet Tuzunkan. You may view the code and run it "
    "to evaluate it. Commercial use needs a paid license from Mehmet Tuzunkan: "
    "https://www.linkedin.com/in/mstuzunkan\n"
    "This notice covers finkit-pbip, its file layout and its sample data. "
    "Data you supply stays yours.\n"
)
DISCLAIMER = (
    "Decision support only. Not legal, tax, accounting or assurance advice. "
    "No guarantee of compliance or that the statements are correct for your "
    "business. Statements are an analysis of your ledger, not audited, reviewed "
    "or compiled financial statements.\n"
)


def test_text_is_the_license_then_the_disclaimer() -> None:
    assert TEXT == LICENSE + "\n" + DISCLAIMER
    assert SAMPLE_TEXT == LICENSE + "\n" + DISCLAIMER + "Synthetic data.\n"
    assert FULL + "\n" == DISCLAIMER


@pytest.mark.parametrize("folder", PLAIN)
def test_shipped_folders_carry_the_notice(folder: str) -> None:
    path = ROOT / folder / NAME
    assert path.read_bytes() == (LICENSE + "\n" + DISCLAIMER).encode("utf-8")


@pytest.mark.parametrize("folder", SAMPLE)
def test_sample_data_folders_also_say_synthetic_data(folder: str) -> None:
    text = (ROOT / folder / NAME).read_text(encoding="utf-8")
    assert text == LICENSE + "\n" + DISCLAIMER + "Synthetic data.\n"


def test_the_notice_script_writes_the_shipped_files() -> None:
    spec = importlib.util.spec_from_file_location(
        "make_notices", ROOT / "scripts" / "make_notices.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert sorted(module.FOLDERS) == sorted((*PLAIN, *SAMPLE))
    for folder, text in module.FOLDERS.items():
        assert (ROOT / folder / NAME).read_text(encoding="utf-8") == text


def test_shipped_notice_files_are_tracked() -> None:
    if not (ROOT / ".git").exists():
        pytest.skip("not a git checkout")
    tracked = subprocess.run(
        ["git", "ls-files", "--", "*NOTICE.txt"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    ).stdout.split()
    assert len(tracked) == 7
    assert sorted(tracked) == sorted(f"{f}/{NAME}" for f in (*PLAIN, *SAMPLE))


@pytest.mark.parametrize("engine", ["python", "sql"])
def test_reference_writes_the_notice(tmp_path: Path, engine: str) -> None:
    args = setup(tmp_path)
    out = tmp_path / "out"
    assert main([*args, "--out", str(out), "--engine", engine]) == 0
    assert sorted(p.name for p in out.iterdir()) == sorted([*REFERENCE_FILES, NAME])
    assert (out / NAME).read_bytes() == (LICENSE + "\n" + DISCLAIMER).encode("utf-8")


@pytest.mark.parametrize("engine", ["python", "sql"])
@pytest.mark.parametrize("kind", ["foreign", "link", "dangling"])
def test_reference_with_force_keeps_a_notice_it_did_not_write(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], engine: str, kind: str
) -> None:
    args = setup(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    target = tmp_path / "target.txt"
    if kind == "foreign":
        (out / NAME).write_text("mine", encoding="utf-8")
        error = (
            f"Error: NOTICE.txt in {out} was not written by this tool "
            "(--force does not replace it, move or delete it first)\n"
        )
    else:
        if kind == "link":
            target.write_text("mine", encoding="utf-8")
        os.symlink(target, out / NAME)
        error = "Error: output file is not a regular file: NOTICE.txt\n"
    code = main([*args, "--out", str(out), "--engine", engine, "--force"])
    assert code == 1
    assert capsys.readouterr().err == error
    assert [p.name for p in out.iterdir()] == [NAME]
    if kind == "foreign":
        assert (out / NAME).read_text(encoding="utf-8") == "mine"
    else:
        assert (out / NAME).is_symlink()
        assert target.exists() == (kind == "link")
    if kind == "link":
        assert target.read_text(encoding="utf-8") == "mine"
    assert sorted(p.name for p in tmp_path.iterdir() if p.name.startswith(".")) == []


def test_cli_prints_the_disclaimer_once(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = setup(tmp_path)
    assert main([*args, "--out", str(tmp_path / "out")]) == 0
    shown = capsys.readouterr().out
    assert shown.count(DISCLAIMER.strip()) == 1
    assert shown.endswith(DISCLAIMER)


def test_a_failing_identity_still_prints_the_disclaimer(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = setup(tmp_path)
    journal = tmp_path / "src" / "journal_lines.csv"
    text = journal.read_text(encoding="utf-8")
    journal.write_text(text.replace(",1000,4000,0", ",1000,4400,0"), encoding="utf-8")
    assert main([*args, "--out", str(tmp_path / "out")]) == 1
    shown = capsys.readouterr().out
    assert re.search(r"^FAIL: ", shown, re.MULTILINE)
    assert shown.endswith(DISCLAIMER)


def test_the_file_check_accepts_the_notice(tmp_path: Path) -> None:
    root = make_model(tmp_path / "model")
    (root / NAME).write_text(TEXT, encoding="utf-8")
    assert check_folder(root) == []


def test_the_file_check_still_refuses_a_linked_notice(tmp_path: Path) -> None:
    root = make_model(tmp_path / "model")
    target = tmp_path / "elsewhere.txt"
    target.write_text(TEXT, encoding="utf-8")
    os.symlink(target, root / NAME)
    problems = check_folder(root)
    assert [(p.path, p.message) for p in problems] == [
        (NAME, "symbolic link is not allowed")
    ]


def test_the_check_command_with_contract_accepts_the_notice(
    capsys: pytest.CaptureFixture[str],
) -> None:
    model = ROOT / "model" / "FinKit.SemanticModel"
    assert (model / NAME).exists()
    assert main(["check", str(model), "--contract", str(ROOT / "contract")]) == 0
    assert "FAIL" not in capsys.readouterr().out


def test_the_notice_script_rejects_arguments() -> None:
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "make_notices.py"), "x"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode != 0
    assert "takes no arguments" in result.stderr
