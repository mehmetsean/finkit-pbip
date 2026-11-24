"""Command line entry point."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from finkit import __version__
from finkit.files import check_folder


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="finkit")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="check the files of a model folder")
    check.add_argument("model", type=Path)
    args = parser.parse_args(argv)
    problems = check_folder(args.model)
    for problem in problems:
        print(f"{problem.path}: {problem.message}")
    if problems:
        return 1
    print("files: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
