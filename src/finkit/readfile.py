"""Safe reads."""

import errno
import os
import stat
from pathlib import Path
from typing import BinaryIO


class FileTooLarge(ValueError):
    pass


def plain(text: str) -> str:
    keep = (
        c if 32 <= ord(c) < 127 else c.encode("unicode_escape").decode() for c in text
    )
    return "".join(keep)


def reason(error: Exception) -> str:
    return getattr(error, "strerror", None) or str(error)


def cut(text: str, limit: int = 80) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 4] + " ..."


def cut_sentence(text: str, limit: int, end: str) -> str:
    shown = cut(text, limit)
    if shown != text and end.startswith(". "):
        return shown + end[1:]
    return shown + end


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


def refuse_link(path: Path) -> None:
    if kind_of(path) == "link":
        raise ValueError(f"{plain(cut(path.name))}: is a symbolic link, not read")


def find_file(path: Path, required: bool, label: str = "") -> Path | None:
    shown = label or plain(path.name)
    kind = kind_of(path)
    if kind == "link":
        raise ValueError(f"{shown}: is a symbolic link, not read")
    if kind == "error":
        raise ValueError(f"{shown}: could not read the file")
    if kind == "missing":
        if required:
            raise ValueError(f"{shown}: required file not found")
        return None
    if kind != "file":
        raise ValueError(f"{shown}: not a regular file")
    return path


def open_regular(path: Path) -> BinaryIO:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(path, flags)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError(errno.EINVAL, "not a regular file")
        return os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise


def read_limited(path: Path, limit: int) -> bytes:
    with open_regular(path) as f:
        data = f.read(limit + 1)
    if len(data) > limit:
        raise FileTooLarge(f"larger than {limit} bytes")
    return data
