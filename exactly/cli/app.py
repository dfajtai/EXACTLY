"""Application entry: wires parsing, logging, dispatch and error handling.

This is the only module that decides what the user sees when something goes
wrong. Lower layers raise exceptions; this module turns them into one clear
line on stderr plus an exit code.
"""

from __future__ import annotations

import argparse
import logging
import platform
import sys
from collections.abc import Callable, Sequence

from exactly import display_version
from exactly.cli.commands import catalog as catalog_command
from exactly.cli.commands import compact as compact_command
from exactly.cli.commands import compare as compare_command
from exactly.cli.commands import define as define_command
from exactly.cli.commands import diff as diff_command
from exactly.cli.commands import export_definition as export_definition_command
from exactly.cli.commands import gui as gui_command
from exactly.cli.commands import history as history_command
from exactly.cli.commands import log as log_command
from exactly.cli.commands import snapshot as snapshot_command
from exactly.cli.commands import update as update_command
from exactly.cli.exit_codes import (
    EXIT_INTERNAL,
    EXIT_INTERRUPTED,
    EXIT_USAGE,
    exit_code_for,
)
from exactly.cli.parser import build_parser
from exactly.errors import ExactlyError
from exactly.logging_setup import configure_logging

logger = logging.getLogger(__name__)

PROGRAM = "exactly"

# Subcommand name -> function taking the parsed arguments, returning an exit code.
COMMANDS: dict[str, Callable[[argparse.Namespace], int]] = {
    "define": define_command.run,
    "snapshot": snapshot_command.run,
    "log": log_command.run,
    "diff": diff_command.run,
    "history": history_command.run,
    "compact": compact_command.run,
    "catalog": catalog_command.run,
    "update": update_command.run,
    "compare": compare_command.run,
    "gui": gui_command.run,
    "export-definition": export_definition_command.run,
}


def dispatch(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    """Run the selected command.

    Args:
        args: Parsed command line.
        parser: The parser that produced ``args``, used to show usage.

    Returns:
        Process exit code.
    """
    if args.command is None:
        parser.print_help()
        return EXIT_USAGE
    return COMMANDS[args.command](args)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line tool and never let an exception escape.

    Args:
        argv: Arguments without the program name. Defaults to ``sys.argv[1:]``.

    Returns:
        Process exit code. ``--help`` and ``--version`` exit through
        ``SystemExit`` as usual for ``argparse``.
    """
    _tolerate_unencodable_output()
    parser = build_parser()
    args = parser.parse_args(argv)
    verbosity: int = args.verbose

    try:
        configure_logging(verbosity, args.log_file)
        logger.debug(
            "%s %s, Python %s, %s",
            PROGRAM,
            display_version(),
            platform.python_version(),
            platform.platform(),
        )
        return dispatch(args, parser)
    except ExactlyError as exc:
        logger.debug("Command failed", exc_info=True)
        _report(str(exc))
        return exit_code_for(exc)
    except KeyboardInterrupt:
        logger.debug("Interrupted", exc_info=True)
        _report("Interrupted.")
        return EXIT_INTERRUPTED
    except Exception:  # last line of defense: contain bugs, report them below
        logger.debug("Unexpected error", exc_info=True)
        _report(
            "Unexpected error. This is a bug. "
            "Run again with -vv, or with --log-file PATH, to capture details."
        )
        return EXIT_INTERNAL


def _report(message: str) -> None:
    """Print a one-line error message to stderr."""
    print(f"{PROGRAM}: error: {message}", file=sys.stderr)


def _tolerate_unencodable_output() -> None:
    """Make stdout and stderr replace characters the console cannot show.

    On Windows, redirected output often uses a legacy code page. Without this
    a Hungarian letter could crash a report that is otherwise fine.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="replace")
