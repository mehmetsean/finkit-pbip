import os
import subprocess
import sys
from pathlib import Path

import pytest

from finkit.pipe import guarded

ROOT = Path(__file__).resolve().parent.parent
MODEL = str(ROOT / "model" / "FinKit.SemanticModel")
GOLDEN = str(ROOT / "tests" / "golden" / "seed-42.json")


def closed_pipe_run(command: list[str]) -> subprocess.CompletedProcess[str]:
    read_end, write_end = os.pipe()
    os.close(read_end)
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    try:
        return subprocess.run(
            [sys.executable, *command],
            stdout=write_end,
            stderr=subprocess.PIPE,
            text=True,
            timeout=120,
            env=env,
            cwd=ROOT,
        )
    finally:
        os.close(write_end)


@pytest.mark.parametrize(
    "command",
    [
        ["-m", "finkit.reportview", GOLDEN],
        ["-m", "finkit.cli", "check", MODEL, "--contract", str(ROOT / "contract")],
        ["-m", "finkit.cli", "--help"],
        ["-m", "finkit.cli", "--version"],
        ["-m", "finkit.reportview", "--help"],
    ],
)
def test_a_closed_pipe_ends_without_a_traceback(command: list[str]) -> None:
    result = closed_pipe_run(command)
    assert result.stderr == ""
    assert result.returncode == 1


def closed_both_run(command: list[str]) -> int:
    read_end, write_end = os.pipe()
    os.close(read_end)
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    try:
        return subprocess.run(
            [sys.executable, *command],
            stdout=write_end,
            stderr=write_end,
            timeout=120,
            env=env,
            cwd=ROOT,
        ).returncode
    finally:
        os.close(write_end)


@pytest.mark.parametrize(
    "command",
    [
        ["-m", "finkit.cli", "check", MODEL, "--contract", "nope"],
        ["-m", "finkit.cli", "check", MODEL],
        ["-m", "finkit.cli", "--no-such-option"],
        ["-m", "finkit.cli"],
        ["-m", "finkit.reportview", "nope.json"],
        ["-m", "finkit.reportview"],
    ],
)
def test_both_streams_on_a_closed_pipe_end_with_status_1(command: list[str]) -> None:
    assert closed_both_run(command) == 1


class ClosedOut:
    def __init__(self, fd: int) -> None:
        self.fd = fd

    def flush(self) -> None:
        raise BrokenPipeError(32, "Broken pipe")

    def fileno(self) -> int:
        return self.fd


def test_guarded_turns_a_closed_pipe_into_status_1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with (tmp_path / "out.txt").open("w", encoding="utf-8") as out:
        monkeypatch.setattr(sys, "stdout", ClosedOut(out.fileno()))
        assert guarded(lambda: 0) == 1


@pytest.mark.parametrize("code", [0, 2])
def test_guarded_turns_a_closed_error_pipe_into_status_1(
    code: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with (tmp_path / "err.txt").open("w", encoding="utf-8") as err:
        monkeypatch.setattr(sys, "stderr", ClosedOut(err.fileno()))
        assert guarded(lambda: code) == 1


def test_guarded_passes_the_status_through() -> None:
    assert guarded(lambda: 3) == 3


def test_guarded_works_with_no_standard_output(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "stdout", None)
    assert guarded(lambda: 0) == 0


def test_a_closed_pipe_with_no_standard_output_is_status_1(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken() -> int:
        raise BrokenPipeError(32, "Broken pipe")

    monkeypatch.setattr(sys, "stdout", None)
    assert guarded(broken) == 1


def test_the_null_device_is_closed_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[int] = []
    real = os.open

    def seen(path: str, flags: int) -> int:
        opened.append(real(path, flags))
        return opened[-1]

    with (tmp_path / "out.txt").open("w", encoding="utf-8") as out:
        monkeypatch.setattr(sys, "stdout", ClosedOut(out.fileno()))
        monkeypatch.setattr(os, "open", seen)
        assert guarded(lambda: 0) == 1
        monkeypatch.undo()
        assert opened and out.fileno() not in opened
        for number in opened:
            with pytest.raises(OSError):
                os.fstat(number)
