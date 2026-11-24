"""Layer 1 checks: file rules for a PBIP model folder."""

from __future__ import annotations

import os
import stat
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
    kind = kind_of(root, follow=True)
    if kind == "missing":
        return [Problem(str(root), "folder does not exist")]
    if kind == "error":
        return [Problem(str(root), "folder cannot be read")]
    if kind != "folder":
        return [Problem(str(root), "not a folder")]
    if not _can_list(root):
        return [Problem(str(root), "folder cannot be read")]
    problems: list[Problem] = []
    for required in ("database.tmdl", "model.tmdl"):
        name = "definition/" + required
        kind = kind_of(root / "definition" / required)
        if kind == "error":
            problems.append(Problem(name, "file cannot be read"))
        elif kind not in ("file", "link", "other"):
            problems.append(Problem(name, "file is missing"))
    paths: list[Path] = []
    found: list[Problem] = []

    def on_error(error: OSError) -> None:
        folder = Path(str(error.filename)).relative_to(root).as_posix()
        found.append(Problem(folder, "folder cannot be read"))

    for folder_name, folders, files in os.walk(root, onerror=on_error):
        paths.extend(Path(folder_name) / entry for entry in folders + files)
    for path in paths:
        found.extend(_check_path(path, path.relative_to(root).as_posix()))
    problems.extend(sorted(found, key=lambda problem: problem.path))
    return problems


def _check_path(path: Path, name: str) -> list[Problem]:
    kind = kind_of(path)
    if kind == "link":
        return [Problem(name, "symbolic link is not allowed")]
    if kind == "error":
        return [Problem(name, "file cannot be read")]
    if kind == "other":
        return [Problem(name, "not a regular file")]
    if kind != "file":
        return []
    if path.suffix.lower() in BINARY_SUFFIXES:
        return [Problem(name, "binary Power BI file is not allowed")]
    if path.suffix.lower() != ".tmdl":
        return []
    try:
        if path.lstat().st_size > MAX_BYTES:
            return [Problem(name, "file is larger than 5 MB")]
        data = path.read_bytes()
    except (OSError, ValueError):
        return [Problem(name, "file cannot be read")]
    problems: list[Problem] = []
    if data.startswith(BOM):
        problems.append(Problem(name, "file starts with a BOM"))
        data = data[len(BOM) :]
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        problems.append(Problem(name, "file is not valid UTF-8"))
    return problems


def kind_of(path: Path, follow: bool = False) -> str:
    try:
        mode = path.stat().st_mode if follow else path.lstat().st_mode
    except (FileNotFoundError, NotADirectoryError):
        return "missing"
    except (OSError, ValueError):
        return "error"
    if stat.S_ISLNK(mode):
        return "link"
    if stat.S_ISDIR(mode):
        return "folder"
    if stat.S_ISREG(mode):
        return "file"
    return "other"


def _can_list(path: Path) -> bool:
    try:
        os.listdir(path)
    except (OSError, ValueError):
        return False
    return True
