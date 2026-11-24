"""Command line entry point."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from finkit import __version__
from finkit.files import check_folder


def folder_argument(text: str) -> Path:
    if not text:
        raise argparse.ArgumentTypeError("the folder name is empty")
    return Path(text)


def printable(text: str) -> str:
    return "".join(
        char if char.isprintable() else char.encode("unicode_escape").decode("ascii")
        for char in text
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="finkit")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="check the files of a model folder")
    check.add_argument("model", type=folder_argument)
    args = parser.parse_args(argv)
    problems = check_folder(args.model)
    for problem in problems:
        line = f"{problem.path}: {problem.message}"
        print(printable(line))
    if problems:
        return 1
    print("files: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
