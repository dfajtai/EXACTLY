"""Command line definition. Parsing only, no behavior."""

from __future__ import annotations

import argparse
from pathlib import Path

from exactly import __version__


def build_parser() -> argparse.ArgumentParser:
    """Create the top-level argument parser.

    Global options are defined here. Subcommands are added in later
    milestones.

    Returns:
        The configured parser.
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
    parser.add_argument(
        "-v",
        "--verbose",
        action="count",
        default=0,
        help="show more log output on stderr (-v: info, -vv: debug with tracebacks)",
    )
    parser.add_argument(
        "--log-file",
        type=Path,
        default=None,
        metavar="PATH",
        help="also write a full debug log to this file",
    )
    return parser
