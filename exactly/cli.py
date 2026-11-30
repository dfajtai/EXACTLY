"""Command line interface: argument parsing and wiring.

This is the only module that prints to the console or decides exit codes.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from exactly import __version__

EXIT_OK = 0
EXIT_USAGE = 2


def build_parser() -> argparse.ArgumentParser:
    """Create the top-level argument parser.

    Returns:
        The configured parser. Subcommands are added in later milestones.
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
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line tool.

    Args:
        argv: Arguments without the program name. Defaults to ``sys.argv[1:]``.

    Returns:
        Process exit code.
    """
    parser = build_parser()
    parser.parse_args(argv)
    # No subcommands exist yet: show usage like a missing command would.
    parser.print_help()
    return EXIT_USAGE
