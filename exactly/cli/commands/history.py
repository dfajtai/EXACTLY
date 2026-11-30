"""The ``history`` command: follow one row through all snapshots."""

from __future__ import annotations

import argparse
import sys

from exactly.cli.exit_codes import EXIT_OK
from exactly.infrastructure.reporting import format_history
from exactly.services.history import row_history


def run(args: argparse.Namespace) -> int:
    """Print what happened to one row, snapshot by snapshot.

    Args:
        args: Parsed ``history`` arguments.

    Returns:
        ``EXIT_OK`` on success.

    Raises:
        InputError: If the database, dataset or row cannot be found.
        StorageError: If the database cannot be read.
    """
    history = row_history(args.db, args.dataset, args.key)
    sys.stdout.write(format_history(history))
    return EXIT_OK
