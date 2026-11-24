"""Layer 1 checks: file rules for a PBIP model folder."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

BINARY_SUFFIXES = (".pbix", ".pbit")
BOM = b"\xef\xbb\xbf"
MAX_BYTES = 5_000_000


@dataclass(frozen=True)
class Problem:
    path: str
    message: str


def check_folder(root: Path) -> list[Problem]:
    problems: list[Problem] = []
    if root.exists() and not root.is_dir():
        return [Problem(str(root), "not a folder")]
    if not root.is_dir():
        return [Problem(str(root), "folder does not exist")]
    definition = root / "definition"
    if not _is_plain_file(definition / "database.tmdl"):
        problems.append(Problem("definition/database.tmdl", "file is missing"))
    if not _is_plain_file(definition / "model.tmdl"):
        problems.append(Problem("definition/model.tmdl", "file is missing"))
    paths: list[Path] = []

    def on_error(error: OSError) -> None:
        folder = Path(str(error.filename)).relative_to(root).as_posix()
        problems.append(Problem(folder, "folder cannot be read"))

    for folder_name, folders, files in os.walk(root, onerror=on_error):
        paths.extend(Path(folder_name) / entry for entry in folders + files)
    for path in sorted(paths):
        name = path.relative_to(root).as_posix()
        if path.is_symlink():
            problems.append(Problem(name, "symbolic link is not allowed"))
            continue
        if not path.is_file():
            continue
        if path.suffix.lower() in BINARY_SUFFIXES:
            problems.append(Problem(name, "binary Power BI file is not allowed"))
            continue
        if path.suffix.lower() != ".tmdl":
            continue
        try:
            if path.stat().st_size > MAX_BYTES:
                problems.append(Problem(name, "file is larger than 5 MB"))
                continue
            data = path.read_bytes()
        except OSError:
            problems.append(Problem(name, "file cannot be read"))
            continue
        if data.startswith(BOM):
            problems.append(Problem(name, "file starts with a BOM"))
            data = data[len(BOM) :]
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            problems.append(Problem(name, "file is not valid UTF-8"))
    return problems


def _is_plain_file(path: Path) -> bool:
    return path.is_file() and not path.is_symlink()
