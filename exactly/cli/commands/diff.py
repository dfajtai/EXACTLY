"""The ``diff`` command: compare two Excel files."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from exactly.cli.exit_codes import EXIT_CHANGES, EXIT_OK
from exactly.errors import InputError
from exactly.infrastructure.reporting import format_text
from exactly.services.compare import compare_files

logger = logging.getLogger(__name__)


def run(args: argparse.Namespace) -> int:
    """Compare two workbooks and print or save the report.

    Args:
        args: Parsed ``diff`` arguments.

    Returns:
        ``EXIT_CHANGES`` if ``--exit-code`` is set and differences exist,
        otherwise ``EXIT_OK``.

    Raises:
        InputError: For unusable input files or an unwritable output file.
    """
    result = compare_files(
        args.old,
        args.new,
        args.key,
        sheet=args.sheet,
        header_row=args.header_row,
    )
    report = format_text(result, args.old.name, args.new.name)
    _emit(report, args.output)

    if args.exit_code and result.has_differences:
        return EXIT_CHANGES
    return EXIT_OK


def _emit(report: str, output: Path | None) -> None:
    """Write the report to a file, or to stdout when no file is given."""
    if output is None:
        sys.stdout.write(report)
        return
    try:
        output.write_text(report, encoding="utf-8")
    except OSError as exc:
        raise InputError(f"Cannot write '{output}': {exc.strerror or exc}.") from exc
    logger.info("Report written to %s", output)
