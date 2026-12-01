"""The ``snapshot`` command: store the current state of an Excel file."""

from __future__ import annotations

import argparse
import sys

from exactly.cli.exit_codes import EXIT_OK
from exactly.infrastructure.definition_io import load_definition
from exactly.services.snapshot import take_snapshot


def run(args: argparse.Namespace) -> int:
    """Store a workbook as the next snapshot of its dataset.

    Args:
        args: Parsed ``snapshot`` arguments.

    Returns:
        ``EXIT_OK`` on success.

    Raises:
        InputError: For unusable input, an unusable definition or an identical,
            already stored file.
        StorageError: If the database cannot be used.
        LockedError: If another work session holds the project lock.
    """
    table_def = load_definition(args.definition).table(args.table) if args.definition else None
    info = take_snapshot(
        db_path=args.db,
        file_path=args.file,
        key_columns=args.key or [],
        sheet=args.sheet,
        header_row=args.header_row,
        dataset=args.dataset,
        label=args.label,
        force=args.force,
        include_author=not args.no_author,
        cell_range=args.range,
        definition=table_def,
        backups_keep=args.backups,
        break_lock=args.break_lock,
    )
    sys.stdout.write(
        f"Stored snapshot #{info.seq} of dataset '{info.dataset}' "
        f"({info.row_count} rows, {len(info.columns)} columns) in {args.db}\n"
    )
    return EXIT_OK
