"""The ``catalog`` command: register, list, edit and remove tracked workbooks."""

from __future__ import annotations

import argparse
import sys

from exactly.cli.exit_codes import EXIT_OK
from exactly.infrastructure.reporting import format_catalog
from exactly.services.catalog import add_entry, edit_entry, list_entries, remove_entry


def run(args: argparse.Namespace) -> int:
    """Run one catalog action.

    Args:
        args: Parsed ``catalog`` arguments.

    Returns:
        ``EXIT_OK`` on success.

    Raises:
        InputError: For unusable input or an unknown entry.
        StorageError: If the catalog cannot be used.
    """
    action = args.catalog_action
    if action == "add":
        entry = add_entry(
            args.catalog,
            args.file,
            args.project,
            definition=args.definition,
            table=args.table,
            key_columns=tuple(args.key or ()),
            name=args.name,
            dataset=args.dataset,
            note=args.note,
        )
        sys.stdout.write(f"Registered entry {entry.id}: {entry.name}\n")
    elif action == "list":
        sys.stdout.write(format_catalog(list_entries(args.catalog)))
    elif action == "edit":
        enabled = True if args.enable else False if args.disable else None
        entry = edit_entry(
            args.catalog,
            args.id,
            name=args.name,
            source=args.path,
            project=args.project,
            definition=args.definition,
            enabled=enabled,
            note=args.note,
        )
        sys.stdout.write(f"Updated entry {entry.id}: {entry.name}\n")
    else:
        entry = remove_entry(args.catalog, args.id)
        sys.stdout.write(f"Removed entry {entry.id}: {entry.name} (files and history untouched)\n")
    return EXIT_OK
