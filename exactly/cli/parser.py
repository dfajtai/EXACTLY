"""Command line definition. Parsing only, no behavior."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from exactly import display_version
from exactly.domain.definition import CellRange, parse_range
from exactly.domain.normalize import normalize_name
from exactly.errors import InputError
from exactly.infrastructure.catalog import default_catalog_path

DEFAULT_DB = Path("project.exactly")
BACKUPS_ENV = "EXACTLY_BACKUPS"


def build_parser() -> argparse.ArgumentParser:
    """Create the top-level argument parser with all subcommands.

    Returns:
        The configured parser. ``args.command`` is ``None`` when no
        subcommand was given.
    """
    parser = argparse.ArgumentParser(
        prog="exactly",
        description="Track changes between versions of an Excel table.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {display_version()}",
    )
    _add_logging_options(parser, top_level=True)

    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND")
    _add_define_command(subparsers)
    _add_snapshot_command(subparsers)
    _add_log_command(subparsers)
    _add_diff_command(subparsers)
    _add_history_command(subparsers)
    _add_compact_command(subparsers)
    _add_export_definition_command(subparsers)
    _add_catalog_command(subparsers)
    _add_update_command(subparsers)
    _add_compare_command(subparsers)
    _add_gui_command(subparsers)
    return parser


def _add_logging_options(parser: argparse.ArgumentParser, top_level: bool) -> None:
    """Add ``-v`` and ``--log-file`` so they work before and after the command.

    On a subcommand the defaults are suppressed so that a value given before
    the command is not overwritten by an unset one.
    """
    parser.add_argument(
        "-v",
        "--verbose",
        action="count",
        default=0 if top_level else argparse.SUPPRESS,
        help="show more log output on stderr (-v: info, -vv: debug with tracebacks)",
    )
    parser.add_argument(
        "--log-file",
        type=Path,
        default=None if top_level else argparse.SUPPRESS,
        metavar="PATH",
        help="also write a full debug log to this file",
    )


def _add_store_options(parser: argparse.ArgumentParser) -> None:
    """Add ``--db`` and ``--dataset``, shared by every command using the database."""
    parser.add_argument(
        "--db",
        type=Path,
        default=DEFAULT_DB,
        metavar="PATH",
        help=f"snapshot database (default: {DEFAULT_DB})",
    )
    parser.add_argument(
        "--dataset",
        metavar="NAME",
        help="dataset name (default: the only dataset in the database)",
    )


def _backups_count(text: str) -> int:
    """Parse ``--backups``: a whole number, 0 or more."""
    try:
        value = int(text)
    except ValueError:
        value = -1
    if value < 0:
        raise argparse.ArgumentTypeError(
            f"invalid backup count {text!r}: use 0 or a positive number"
        )
    return value


def _add_write_options(parser: argparse.ArgumentParser) -> None:
    """Add ``--backups`` and ``--break-lock``, shared by commands that write the project."""
    default = os.environ.get(BACKUPS_ENV, "3")
    parser.add_argument(
        "--backups",
        type=_backups_count,
        default=_backups_count(default),
        metavar="N",
        help=f"backup copies to keep before risky changes, 0 = none "
        f"(default: {default}, or set {BACKUPS_ENV})",
    )
    parser.add_argument(
        "--break-lock",
        action="store_true",
        help="ignore an existing lock file of another work session",
    )


def _add_layout_options(parser: argparse.ArgumentParser) -> None:
    """Add the options that say which table to read from a workbook."""
    parser.add_argument("--sheet", metavar="NAME", help="worksheet name (default: first sheet)")
    parser.add_argument(
        "--header-row",
        type=int,
        metavar="N",
        help="1-based row number of the header (default: first non-empty row)",
    )
    parser.add_argument(
        "--range",
        type=_range_argument,
        metavar="RANGE",
        help="part of the sheet that holds the table, for example A1:AB500 or A1:AB",
    )


def _range_argument(text: str) -> CellRange:
    """Parse ``--range``; report a bad value as a normal usage error."""
    try:
        return parse_range(text)
    except InputError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def _add_definition_options(parser: argparse.ArgumentParser) -> None:
    """Add ``--definition`` and ``--table``."""
    parser.add_argument(
        "--definition",
        type=Path,
        metavar="FILE",
        help="definition file (JSON): range, column types and roles, key columns",
    )
    parser.add_argument(
        "--table",
        metavar="ID",
        help="table of the definition to use (needed if it holds more than one)",
    )


def _add_define_command(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Define ``exactly define FILE``."""
    define = subparsers.add_parser(
        "define",
        help="suggest a definition (column types, key, ignored columns) for a workbook",
        description=(
            "Read a workbook and suggest a definition: a type and a role for every "
            "column. Without --output the definition (JSON) is printed; with --output "
            "it is saved and a summary with the reasons is printed. Edit the file, then "
            "use it with --definition."
        ),
    )
    define.add_argument("file", type=Path, help="the workbook (.xlsx, .xlsm)")
    _add_layout_options(define)
    define.add_argument("--name", metavar="NAME", help="name of the definition and its table")
    define.add_argument(
        "--output", type=Path, metavar="FILE", help="write the definition to this file"
    )
    _add_logging_options(define, top_level=False)


def _add_key_option(parser: argparse.ArgumentParser, help_text: str) -> None:
    """Add the repeatable ``--key`` option."""
    parser.add_argument(
        "--key",
        action="append",
        type=normalize_name,
        metavar="COLUMN",
        help=help_text,
    )


def _add_snapshot_command(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Define ``exactly snapshot FILE --key COLUMN``."""
    snapshot = subparsers.add_parser(
        "snapshot",
        help="store the current state of an Excel file",
        description=(
            "Store a workbook as the next snapshot of a dataset. The dataset is "
            "created on first use and named after the file unless --dataset is given."
        ),
    )
    snapshot.add_argument("file", type=Path, help="the workbook (.xlsx, .xlsm)")
    _add_key_option(
        snapshot,
        "key column that identifies a row; repeat for a composite key "
        "(required for a new dataset, afterwards the stored key is reused)",
    )
    _add_layout_options(snapshot)
    _add_definition_options(snapshot)
    _add_store_options(snapshot)
    _add_write_options(snapshot)
    snapshot.add_argument("--label", metavar="TEXT", help="free text stored with the snapshot")
    snapshot.add_argument(
        "--force",
        action="store_true",
        help="store even if the data equals the latest snapshot",
    )
    snapshot.add_argument(
        "--no-author",
        action="store_true",
        help="do not store the author names found in the file (creator, last saved by)",
    )
    _add_logging_options(snapshot, top_level=False)


def _add_log_command(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Define ``exactly log``."""
    log = subparsers.add_parser(
        "log",
        help="list stored snapshots",
        description="List the datasets in the database and their snapshots.",
    )
    _add_store_options(log)
    log.add_argument(
        "--details",
        action="store_true",
        help="also show size, hashes and document properties of every snapshot",
    )
    _add_logging_options(log, top_level=False)


def _add_diff_command(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Define ``exactly diff A B``."""
    diff = subparsers.add_parser(
        "diff",
        help="compare two Excel files or two stored snapshots",
        description=(
            "Compare two versions of a table. Give two Excel files (with --key), or "
            "two snapshot numbers from the database, for example 'exactly diff 1 2'. "
            "Rows are matched by the key column(s), not by position."
        ),
    )
    diff.add_argument("old", help="the older workbook, or snapshot number")
    diff.add_argument("new", help="the newer workbook, or snapshot number")
    _add_key_option(
        diff,
        "key column that identifies a row; repeat for a composite key (files only)",
    )
    _add_layout_options(diff)
    _add_definition_options(diff)
    _add_store_options(diff)
    diff.add_argument(
        "--output",
        type=Path,
        metavar="PATH",
        help="write the report to this file instead of the console",
    )
    diff.add_argument(
        "--format",
        choices=("text", "html"),
        help="report format (default: html if --output ends in .html, otherwise text)",
    )
    diff.add_argument(
        "--exit-code",
        action="store_true",
        help="exit with code 1 if there are differences",
    )
    _add_logging_options(diff, top_level=False)


def _add_history_command(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Define ``exactly history KEY...``."""
    history = subparsers.add_parser(
        "history",
        help="show the history of one row",
        description=(
            "Show what happened to one row across all snapshots. Give one value per "
            "key column, in the order of the dataset's key."
        ),
    )
    history.add_argument("key", nargs="+", help="key value(s) of the row")
    _add_store_options(history)
    _add_logging_options(history, top_level=False)


def _add_compact_command(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Define ``exactly compact``."""
    compact = subparsers.add_parser(
        "compact",
        help="upgrade an older project file and rewrite it without free space",
        description=(
            "Rewrite the project file safely: a compacted copy is written and checked, "
            "the old file is kept as a backup (--backups), then the copy replaces it."
        ),
    )
    compact.add_argument(
        "--db",
        type=Path,
        default=DEFAULT_DB,
        metavar="PATH",
        help=f"project file (default: {DEFAULT_DB})",
    )
    _add_write_options(compact)
    _add_logging_options(compact, top_level=False)


def _add_export_definition_command(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """Define ``exactly export-definition OUTPUT``."""
    export = subparsers.add_parser(
        "export-definition",
        help="write the definition stored with a snapshot to a JSON file",
        description=(
            "Every snapshot remembers the definition it was taken with. Export it to "
            "share it or to use it again with --definition."
        ),
    )
    export.add_argument("output", type=Path, help="the JSON file to write")
    _add_store_options(export)
    export.add_argument(
        "--snapshot",
        type=int,
        metavar="N",
        help="snapshot number (default: the latest)",
    )
    _add_logging_options(export, top_level=False)


def _add_catalog_option(parser: argparse.ArgumentParser) -> None:
    """Add ``--catalog``, shared by every command using the catalog."""
    default = default_catalog_path()
    parser.add_argument(
        "--catalog",
        type=Path,
        default=default,
        metavar="PATH",
        help=f"catalog of tracked workbooks (default: {default}; or set EXACTLY_CATALOG)",
    )


def _add_catalog_command(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Define ``exactly catalog add|list|edit|remove``."""
    catalog = subparsers.add_parser(
        "catalog",
        help="register, list, edit and remove tracked workbooks",
        description=(
            "The catalog lists the workbooks the program tracks and the project each "
            "belongs to, so 'update' and 'compare' can process them all in one run."
        ),
    )
    actions = catalog.add_subparsers(dest="catalog_action", metavar="ACTION", required=True)

    add = actions.add_parser("add", help="register a workbook")
    add.add_argument("file", type=Path, help="the workbook (.xlsx, .xlsm)")
    add.add_argument("--project", type=Path, required=True, metavar="PATH", help="project file")
    _add_definition_options(add)
    _add_key_option(add, "key column (needed for a new project without a definition key)")
    add.add_argument("--name", metavar="NAME", help="display name (default: the file name)")
    add.add_argument("--dataset", metavar="NAME", help="dataset name in the project")
    add.add_argument("--note", metavar="TEXT", help="free text")
    _add_catalog_option(add)
    _add_logging_options(add, top_level=False)

    listing = actions.add_parser("list", help="list entries with their status")
    _add_catalog_option(listing)
    _add_logging_options(listing, top_level=False)

    edit = actions.add_parser("edit", help="change an entry")
    edit.add_argument("id", type=int, help="entry number")
    edit.add_argument("--path", type=Path, metavar="FILE", help="new location of the workbook")
    edit.add_argument("--project", type=Path, metavar="PATH", help="another project file")
    edit.add_argument("--definition", type=Path, metavar="FILE", help="another definition file")
    edit.add_argument("--name", metavar="NAME", help="new display name")
    edit.add_argument("--note", metavar="TEXT", help="new note")
    state = edit.add_mutually_exclusive_group()
    state.add_argument("--enable", action="store_true", help="include in batch runs")
    state.add_argument("--disable", action="store_true", help="skip in batch runs")
    _add_catalog_option(edit)
    _add_logging_options(edit, top_level=False)

    remove = actions.add_parser(
        "remove", help="remove the registration (files and history stay untouched)"
    )
    remove.add_argument("id", type=int, help="entry number")
    _add_catalog_option(remove)
    _add_logging_options(remove, top_level=False)


def _add_entry_selection(parser: argparse.ArgumentParser) -> None:
    """Add the entry ids and ``--all``."""
    parser.add_argument("ids", nargs="*", type=int, metavar="ID", help="entry numbers")
    parser.add_argument("--all", action="store_true", help="every entry of the catalog")


def _add_update_command(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Define ``exactly update``."""
    update = subparsers.add_parser(
        "update",
        help="take a snapshot of every registered workbook that changed",
        description=(
            "For each selected, enabled entry: if the file changed, store a snapshot in "
            "its project. One failing entry does not stop the others. Exit code 6 if "
            "any entry failed."
        ),
    )
    _add_entry_selection(update)
    update.add_argument("--dry-run", action="store_true", help="only report what would be done")
    update.add_argument("--no-author", action="store_true", help="do not store author names")
    _add_catalog_option(update)
    _add_write_options(update)
    _add_logging_options(update, top_level=False)


def _add_compare_command(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Define ``exactly compare``."""
    compare = subparsers.add_parser(
        "compare",
        help="write a report of the latest change for registered workbooks",
        description=(
            "For each selected entry, compare its newest snapshot with the previous one "
            "and write one report file into --output-dir."
        ),
    )
    _add_entry_selection(compare)
    compare.add_argument(
        "--output-dir", type=Path, required=True, metavar="DIR", help="folder for the reports"
    )
    compare.add_argument("--format", choices=("html", "text"), default="html")
    compare.add_argument(
        "--exit-code", action="store_true", help="exit with 1 if any entry has differences"
    )
    _add_catalog_option(compare)
    _add_logging_options(compare, top_level=False)


def _add_gui_command(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Define ``exactly gui``."""
    gui = subparsers.add_parser(
        "gui",
        help="open the graphical interface (definition editor and project browser)",
        description="Edit definitions on a preview of the workbook, store snapshots, show reports.",
    )
    gui.add_argument("file", nargs="?", type=Path, help="a workbook to open at start")
    gui.add_argument("--project", type=Path, metavar="PATH", help="a project to open at start")
    _add_logging_options(gui, top_level=False)
