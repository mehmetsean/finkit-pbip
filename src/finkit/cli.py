"""Command line entry point."""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from finkit import __version__
from finkit.build import build_data
from finkit.files import check_folder
from finkit.io import parse_date


def folder_argument(text: str) -> Path:
    if not text:
        raise argparse.ArgumentTypeError("the folder name is empty")
    return Path(text)


def date_argument(text: str) -> date:
    try:
        return parse_date(text)
    except ValueError:
        raise argparse.ArgumentTypeError("not a date in the form YYYY-MM-DD") from None


def printable(text: str) -> str:
    return "".join(
        char if char.isprintable() else char.encode("unicode_escape").decode("ascii")
        for char in text
    )


def run_build(args: argparse.Namespace) -> int:
    try:
        counts = build_data(
            args.source,
            args.map_path,
            args.out,
            args.column_map,
            args.as_of,
            args.force,
        )
    except ValueError as e:
        print(printable(f"Error: {e}"), file=sys.stderr)
        return 1
    for name, rows in counts.items():
        print(f"{name}: {rows} rows")
    print(printable(f"build-data: wrote {len(counts)} files to {args.out}"))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="finkit")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="check the files of a model folder")
    check.add_argument("model", type=folder_argument)
    build = sub.add_parser("build-data", help="write the model CSV files")
    build.add_argument("source", type=folder_argument)
    build.add_argument("--map", required=True, type=folder_argument, dest="map_path")
    build.add_argument("--column-map", type=folder_argument)
    build.add_argument("--out", required=True, type=folder_argument)
    build.add_argument("--as-of", type=date_argument)
    build.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "build-data":
        return run_build(args)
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
