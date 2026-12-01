"""The ``export-definition`` command: write a stored definition to a file."""

from __future__ import annotations

import argparse
import sys

from exactly.cli.exit_codes import EXIT_OK
from exactly.services.project import export_definition


def run(args: argparse.Namespace) -> int:
    """Export the definition of a snapshot.

    Args:
        args: Parsed ``export-definition`` arguments.

    Returns:
        ``EXIT_OK`` on success.

    Raises:
        InputError: If the snapshot is unknown or has no definition.
        StorageError: If the project cannot be read.
    """
    definition = export_definition(args.db, args.output, args.dataset, args.snapshot)
    sys.stdout.write(f"Wrote definition '{definition.name}' to {args.output}\n")
    return EXIT_OK
