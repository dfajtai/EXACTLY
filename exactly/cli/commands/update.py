"""The ``update`` command: snapshot every registered workbook that changed."""

from __future__ import annotations

import argparse
import sys

from exactly.cli.exit_codes import EXIT_BATCH_FAILED, EXIT_OK
from exactly.errors import InputError
from exactly.infrastructure.reporting import format_batch
from exactly.services.batch import update_entries


def run(args: argparse.Namespace) -> int:
    """Run the batch update and print a summary.

    Args:
        args: Parsed ``update`` arguments.

    Returns:
        ``EXIT_BATCH_FAILED`` if any entry failed, otherwise ``EXIT_OK``.

    Raises:
        InputError: If neither ids nor ``--all`` is given, or the catalog is unusable.
        StorageError: If the catalog cannot be used.
    """
    if not args.ids and not args.all:
        raise InputError("Give entry numbers or --all.")
    results = update_entries(
        args.catalog,
        args.ids,
        dry_run=args.dry_run,
        include_author=not args.no_author,
        backups_keep=args.backups,
        break_lock=args.break_lock,
    )
    sys.stdout.write(format_batch(results))
    return EXIT_BATCH_FAILED if any(r.status == "failed" for r in results) else EXIT_OK
