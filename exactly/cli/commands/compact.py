"""The ``compact`` command: upgrade and rewrite the project file."""

from __future__ import annotations

import argparse
import sys

from exactly.cli.exit_codes import EXIT_OK
from exactly.services.project import compact_project


def run(args: argparse.Namespace) -> int:
    """Compact the project file and report the sizes.

    Args:
        args: Parsed ``compact`` arguments.

    Returns:
        ``EXIT_OK`` on success.

    Raises:
        InputError: If the project file does not exist.
        StorageError: If it cannot be rewritten.
        LockedError: If another work session holds the project lock.
    """
    before, after = compact_project(args.db, args.backups, args.break_lock)
    sys.stdout.write(f"Compacted {args.db}: {before} -> {after} bytes\n")
    return EXIT_OK
