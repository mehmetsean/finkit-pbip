"""Command line."""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from finkit import __version__
from finkit.build import build_data
from finkit.compare import run_compare
from finkit.contract import MAX_SHOWN, check_contract
from finkit.files import check_folder
from finkit.io import parse_date
from finkit.notice import DISCLAIMER
from finkit.pbircontract import check_report
from finkit.pbirread import NOTE as REPORT_NOTE
from finkit.pipe import guarded
from finkit.refout import ENGINES, REFERENCE_FILES, run_reference
from finkit.site import build_site
from finkit.sitedata import DEFAULT_SEED, SEEDS


def path_argument(text: str) -> Path:
    if not text:
        raise argparse.ArgumentTypeError("the path is empty")
    return Path(text)


def date_argument(text: str) -> date:
    try:
        return parse_date(text)
    except ValueError:
        raise argparse.ArgumentTypeError("not a date in the form YYYY-MM-DD") from None


def month_argument(text: str) -> int:
    if not text.isascii() or not text.isdigit() or not 1 <= int(text) <= 12:
        raise argparse.ArgumentTypeError("not a month number from 1 to 12")
    return int(text)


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
            args.layout,
            args.bridge,
        )
    except ValueError as e:
        print(printable(f"Error: {e}"), file=sys.stderr)
        return 1
    for name, rows in counts.items():
        print(f"{name}: {rows} rows")
    print(printable(f"build-data: wrote {len(counts) + 1} files to {args.out}"))
    print(DISCLAIMER)
    return 0


def run_reference_command(args: argparse.Namespace) -> int:
    try:
        results = run_reference(
            args.source,
            args.map_path,
            args.layout,
            args.bridge,
            args.out,
            args.column_map,
            args.as_of,
            args.force,
            args.engine,
        )
    except ValueError as e:
        print(printable(f"Error: {e}"), file=sys.stderr)
        return 1
    for result in results:
        print(printable(f"{result.status}: {result.name}: {result.detail}"))
    print(printable(f"reference: wrote {len(REFERENCE_FILES) + 1} files to {args.out}"))
    print(DISCLAIMER)
    return 0 if all(r.ok for r in results) else 1


def run_compare_command(args: argparse.Namespace) -> int:
    try:
        problems, checked, absent = run_compare(
            args.expected, args.results, args.fiscal_start_month
        )
    except ValueError as e:
        print(printable(f"Error: {e}"), file=sys.stderr)
        return 1
    for line in problems[:MAX_SHOWN]:
        print(printable(line))
    if len(problems) > MAX_SHOWN:
        print(f"compare: {len(problems) - MAX_SHOWN} more differences not shown")
    if absent:
        print(f"compare: no rows in the results for: {', '.join(absent)}")
    if absent and not args.allow_partial:
        print("compare: FAIL: measures without rows (use --allow-partial to skip them)")
        return 1
    if problems:
        print(f"compare: FAIL: {len(problems)} differences, {checked} values expected")
        return 1
    print(f"compare: PASS: {checked} values equal")
    return 0


def run_site(args: argparse.Namespace) -> int:
    try:
        names = build_site(args.out, args.seed)
    except (ValueError, OSError) as e:
        print(printable(f"Error: {e}"), file=sys.stderr)
        return 1
    print(printable(f"site: wrote {len(names)} files to {args.out}"))
    return 0


def run_check(args: argparse.Namespace) -> int:
    problems = check_folder(args.model)
    for problem in problems[:MAX_SHOWN]:
        line = f"{problem.path}: {problem.message}"
        print(printable(line))
    if len(problems) > MAX_SHOWN:
        print(f"files: {len(problems) - MAX_SHOWN} more problems not shown")
    if problems:
        return 1
    print("files: PASS")
    try:
        if args.contract is not None:
            found = check_contract(args.model / "definition", args.contract)
            for line in found:
                print(printable(line))
            if found:
                return 1
            print("contract: PASS")
        report = check_report(args.model, args.report, args.contract)
    except ValueError as e:
        print(printable(f"Error: {e}"), file=sys.stderr)
        return 1
    if report is None:
        why = "give --contract or --report"
        if args.contract is not None:
            why = "no .Report folder next to the model and no report.json to match"
        print(f"report: not checked ({why})")
        return 0
    for line in report:
        print(printable(line))
    if report:
        return 1
    pinned = "" if args.contract is not None else " (no contract)"
    print(f"report: PASS{pinned}. {REPORT_NOTE}")
    return 0


def main(argv: list[str] | None = None) -> int:
    return guarded(lambda: _main(argv))


def _main(argv: list[str] | None) -> int:
    parser = argparse.ArgumentParser(prog="finkit")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="check the files of a model folder")
    check.add_argument("model", type=path_argument)
    check.add_argument("--contract", type=path_argument)
    check.add_argument("--report", type=path_argument)
    build = sub.add_parser("build-data", help="write the model CSV files")
    build.add_argument("source", type=path_argument)
    build.add_argument("--map", required=True, type=path_argument, dest="map_path")
    build.add_argument("--column-map", type=path_argument)
    build.add_argument("--out", required=True, type=path_argument)
    build.add_argument("--layout", type=path_argument)
    build.add_argument("--bridge", type=path_argument)
    build.add_argument("--as-of", type=date_argument)
    build.add_argument("--force", action="store_true")
    ref = sub.add_parser("reference", help="write statements, aging and checks")
    ref.add_argument("source", type=path_argument)
    ref.add_argument("--map", required=True, type=path_argument, dest="map_path")
    ref.add_argument("--layout", required=True, type=path_argument)
    ref.add_argument("--bridge", required=True, type=path_argument)
    ref.add_argument("--column-map", type=path_argument)
    ref.add_argument("--out", required=True, type=path_argument)
    ref.add_argument("--as-of", type=date_argument)
    ref.add_argument("--force", action="store_true")
    ref.add_argument("--engine", choices=ENGINES, default="python")
    cmp = sub.add_parser("compare", help="compare the reference with DAX results")
    cmp.add_argument("expected", type=path_argument)
    cmp.add_argument("results", type=path_argument)
    cmp.add_argument("--fiscal-start-month", type=month_argument, default=1)
    cmp.add_argument("--allow-partial", action="store_true")
    site = sub.add_parser("site", help="build the static site")
    site.add_argument("--out", type=path_argument, default=Path("site"))
    site.add_argument("--seed", type=int, choices=SEEDS, default=DEFAULT_SEED)
    args = parser.parse_args(argv)
    if args.command == "build-data":
        return run_build(args)
    if args.command == "reference":
        return run_reference_command(args)
    if args.command == "compare":
        return run_compare_command(args)
    if args.command == "site":
        return run_site(args)
    return run_check(args)


if __name__ == "__main__":
    sys.exit(main())
