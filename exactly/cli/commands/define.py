"""The ``define`` command: suggest a definition for a workbook."""

from __future__ import annotations

import argparse
import sys

from exactly.cli.exit_codes import EXIT_OK
from exactly.infrastructure.definition_io import definition_to_json, save_definition
from exactly.infrastructure.reporting import format_suggestion
from exactly.services.definitions import suggest_definition


def run(args: argparse.Namespace) -> int:
    """Suggest a definition and print or save it.

    Args:
        args: Parsed ``define`` arguments.

    Returns:
        ``EXIT_OK`` on success.

    Raises:
        InputError: If the workbook cannot be read or the output cannot be written.
    """
    definition, suggestion, rows = suggest_definition(
        args.file,
        name=args.name,
        sheet=args.sheet,
        header_row=args.header_row,
        cell_range=args.range,
    )
    if args.output is None:
        sys.stdout.write(definition_to_json(definition))
        return EXIT_OK

    save_definition(definition, args.output)
    sys.stdout.write(format_suggestion(suggestion, rows, str(args.output)))
    return EXIT_OK
