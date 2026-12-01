"""The ``compare`` command: write a report of the latest change per workbook."""

from __future__ import annotations

import argparse
import sys

from exactly.cli.exit_codes import EXIT_BATCH_FAILED, EXIT_CHANGES, EXIT_OK
from exactly.errors import InputError
from exactly.infrastructure.reporting import format_batch
from exactly.services.batch import compare_entries


def run(args: argparse.Namespace) -> int:
    """Run the batch comparison and print a summary.

    Args:
        args: Parsed ``compare`` arguments.

    Returns:
        ``EXIT_BATCH_FAILED`` if any entry failed, else ``EXIT_CHANGES`` if
        ``--exit-code`` is set and any entry has differences, else ``EXIT_OK``.

    Raises:
        InputError: If neither ids nor ``--all`` is given, or the catalog is unusable.
        StorageError: If the catalog cannot be used.
    """
    if not args.ids and not args.all:
        raise InputError("Give entry numbers or --all.")
    results = compare_entries(args.catalog, args.output_dir, args.ids, html=args.format == "html")
    sys.stdout.write(format_batch(results))
    if any(r.status == "failed" for r in results):
        return EXIT_BATCH_FAILED
    if args.exit_code and any(r.has_differences for r in results):
        return EXIT_CHANGES
    return EXIT_OK
