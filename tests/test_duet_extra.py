import runpy
import sys
import warnings
from pathlib import Path

import pytest

from finkit.notice import DISCLAIMER

ROOT = Path(__file__).resolve().parent.parent


def run_as_script(
    module: str, args: list[str], monkeypatch: pytest.MonkeyPatch
) -> int | str | None:
    monkeypatch.chdir(ROOT)
    monkeypatch.setattr(sys, "argv", [module, *args])
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        with pytest.raises(SystemExit) as done:
            runpy.run_module(module, run_name="__main__")
    return done.value.code


def test_cli_runs_as_a_script(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    args = ["check", "model/FinKit.SemanticModel", "--contract", "contract"]
    assert run_as_script("finkit.cli", args, monkeypatch) == 0
    out = capsys.readouterr().out
    assert "files: PASS" in out
    assert "contract: PASS" in out


def test_cli_script_exit_code_on_a_bad_folder(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    missing = tmp_path / "none"
    assert run_as_script("finkit.cli", ["check", str(missing)], monkeypatch) == 1
    assert capsys.readouterr().out == f"{missing}: folder does not exist\n"


def test_reportview_runs_as_a_script(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    args = ["tests/golden/seed-42.json"]
    assert run_as_script("finkit.reportview", args, monkeypatch) == 0
    out = capsys.readouterr().out
    assert "visual statements.amounts (tableEx): Statement amounts in cents" in out
    assert out.endswith(DISCLAIMER + "\n")


def test_reportview_script_refuses_a_model_without_the_suffix(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    model = tmp_path / "Plain"
    model.mkdir()
    args = ["tests/golden/seed-42.json", "--model", str(model)]
    assert run_as_script("finkit.reportview", args, monkeypatch) == 1
    err = capsys.readouterr().err
    assert "the model folder name must end in .SemanticModel" in err
