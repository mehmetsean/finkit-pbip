"""Layer 1 checks: file rules for a PBIP model folder."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

BINARY_SUFFIXES = (".pbix", ".pbit")
BOM = b"\xef\xbb\xbf"


@dataclass(frozen=True)
class Problem:
    path: str
    message: str


def check_folder(root: Path) -> list[Problem]:
    problems: list[Problem] = []
    if not root.is_dir():
        return [Problem(str(root), "folder does not exist")]
    definition = root / "definition"
    if not (definition / "database.tmdl").is_file():
        problems.append(Problem("definition/database.tmdl", "file is missing"))
    if not (definition / "model.tmdl").is_file():
        problems.append(Problem("definition/model.tmdl", "file is missing"))
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        name = path.relative_to(root).as_posix()
        if path.suffix.lower() in BINARY_SUFFIXES:
            problems.append(Problem(name, "binary Power BI file is not allowed"))
            continue
        if path.suffix != ".tmdl":
            continue
        data = path.read_bytes()
        if data.startswith(BOM):
            problems.append(Problem(name, "file starts with a BOM"))
            data = data[len(BOM) :]
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            problems.append(Problem(name, "file is not valid UTF-8"))
    return problems
