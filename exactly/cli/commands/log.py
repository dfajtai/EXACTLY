"""The ``log`` command: list stored snapshots."""

from __future__ import annotations

import argparse
import sys

from exactly.cli.exit_codes import EXIT_OK
from exactly.infrastructure.reporting import format_log
from exactly.services.snapshot import snapshot_log


def run(args: argparse.Namespace) -> int:
    """Print every dataset with its snapshots.

    Args:
        args: Parsed ``log`` arguments.

    Returns:
        ``EXIT_OK`` on success.

    Raises:
        InputError: If the database or the dataset does not exist.
        StorageError: If the database cannot be read.
    """
    sys.stdout.write(format_log(snapshot_log(args.db, args.dataset), details=args.details))
    return EXIT_OK
