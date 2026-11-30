"""The ``diff`` command: compare two Excel files or two stored snapshots."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from exactly.cli.exit_codes import EXIT_CHANGES, EXIT_OK
from exactly.domain.definition import TableDef
from exactly.domain.models import DiffResult
from exactly.errors import InputError
from exactly.infrastructure.definition_io import load_definition
from exactly.infrastructure.reporting import format_html, format_text
from exactly.services.compare import compare_files, compare_snapshots

logger = logging.getLogger(__name__)


def run(args: argparse.Namespace) -> int:
    """Compare two workbooks, or two snapshots, and print or save the report.

    Two plain numbers (``exactly diff 1 2``) select snapshots from the
    database. Anything else is treated as two Excel files.

    Args:
        args: Parsed ``diff`` arguments.

    Returns:
        ``EXIT_CHANGES`` if ``--exit-code`` is set and differences exist,
        otherwise ``EXIT_OK``.

    Raises:
        InputError: For unusable input, a mix of numbers and files, options
            that do not fit the chosen mode, or an unwritable output file.
        StorageError: If snapshots are requested and the database fails.
    """
    first_is_number = _is_snapshot_number(args.old)
    second_is_number = _is_snapshot_number(args.new)
    if first_is_number != second_is_number:
        raise InputError("Give either two snapshot numbers or two Excel files, not a mix.")

    if first_is_number:
        result, old_label, new_label = _compare_snapshots(args)
    else:
        result, old_label, new_label = _compare_files(args)

    render = format_html if _wants_html(args) else format_text
    _emit(render(result, old_label, new_label), args.output)

    if args.exit_code and result.has_differences:
        return EXIT_CHANGES
    return EXIT_OK


def _compare_files(args: argparse.Namespace) -> tuple[DiffResult, str, str]:
    """Compare two files; ``--key`` is required."""
    table_def = _table_definition(args)
    if not args.key and not (table_def and table_def.key_columns):
        raise InputError("Comparing two files needs at least one --key COLUMN or a definition.")
    old, new = Path(args.old), Path(args.new)
    result = compare_files(
        old,
        new,
        args.key or [],
        sheet=args.sheet,
        header_row=args.header_row,
        cell_range=args.range,
        definition=table_def,
    )
    return result, old.name, new.name


def _compare_snapshots(args: argparse.Namespace) -> tuple[DiffResult, str, str]:
    """Compare two stored snapshots; the key comes from the dataset."""
    ignored = [
        option
        for option, value in (
            ("--key", args.key),
            ("--sheet", args.sheet),
            ("--header-row", args.header_row),
            ("--range", args.range),
        )
        if value
    ]
    if ignored:
        raise InputError(
            f"{', '.join(ignored)} cannot be used with snapshot numbers; "
            "the key and layout are stored with the dataset."
        )
    first, second = int(args.old), int(args.new)
    dataset, result = compare_snapshots(
        args.db, args.dataset, first, second, definition=_table_definition(args)
    )
    return result, f"{dataset} #{first}", f"{dataset} #{second}"


def _table_definition(args: argparse.Namespace) -> TableDef | None:
    """Load the table definition chosen with ``--definition`` and ``--table``, if any."""
    if not args.definition:
        return None
    return load_definition(args.definition).table(args.table)


def _wants_html(args: argparse.Namespace) -> bool:
    """HTML if ``--format html`` is given, or if ``--output`` ends in ``.html``/``.htm``."""
    if args.format:
        return bool(args.format == "html")
    return args.output is not None and args.output.suffix.lower() in (".html", ".htm")


def _is_snapshot_number(text: str) -> bool:
    """Whether an argument is a plain snapshot number such as ``3``."""
    return text.isascii() and text.isdigit()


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
