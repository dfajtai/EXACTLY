"""Command line definition. Parsing only, no behavior."""

from __future__ import annotations

import argparse
from pathlib import Path

from exactly import __version__


def build_parser() -> argparse.ArgumentParser:
    """Create the top-level argument parser with all subcommands.

    Returns:
        The configured parser. ``args.command`` is ``None`` when no
        subcommand was given.
    """
    parser = argparse.ArgumentParser(
        prog="exactly",
        description="Track changes between versions of an Excel table.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    _add_logging_options(parser, top_level=True)

    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND")
    _add_diff_command(subparsers)
    return parser


def _add_logging_options(parser: argparse.ArgumentParser, top_level: bool) -> None:
    """Add ``-v`` and ``--log-file`` so they work before and after the command.

    On a subcommand the defaults are suppressed so that a value given before
    the command is not overwritten by an unset one.
    """
    parser.add_argument(
        "-v",
        "--verbose",
        action="count",
        default=0 if top_level else argparse.SUPPRESS,
        help="show more log output on stderr (-v: info, -vv: debug with tracebacks)",
    )
    parser.add_argument(
        "--log-file",
        type=Path,
        default=None if top_level else argparse.SUPPRESS,
        metavar="PATH",
        help="also write a full debug log to this file",
    )


def _add_diff_command(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Define ``exactly diff OLD NEW --key COLUMN``."""
    diff = subparsers.add_parser(
        "diff",
        help="compare two Excel files",
        description=(
            "Compare the same worksheet in two Excel files. Rows are matched by "
            "the key column(s), not by position."
        ),
    )
    diff.add_argument("old", type=Path, help="the older workbook (.xlsx, .xlsm)")
    diff.add_argument("new", type=Path, help="the newer workbook (.xlsx, .xlsm)")
    diff.add_argument(
        "--key",
        action="append",
        required=True,
        metavar="COLUMN",
        help="key column that identifies a row; repeat for a composite key",
    )
    diff.add_argument("--sheet", metavar="NAME", help="worksheet name (default: first sheet)")
    diff.add_argument(
        "--header-row",
        type=int,
        metavar="N",
        help="1-based row number of the header (default: first non-empty row)",
    )
    diff.add_argument(
        "--output",
        type=Path,
        metavar="PATH",
        help="write the report to this file instead of the console",
    )
    diff.add_argument(
        "--exit-code",
        action="store_true",
        help="exit with code 1 if there are differences",
    )
    _add_logging_options(diff, top_level=False)
