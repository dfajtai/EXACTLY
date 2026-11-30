"""Use cases around definitions: suggest one, and apply one to a table."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from exactly.domain.convert import Conversion, apply_definition
from exactly.domain.definition import CellRange, ColumnDef, Definition, TableDef
from exactly.domain.models import Table
from exactly.domain.suggest import TableSuggestion, suggest_table
from exactly.infrastructure.excel import read_table

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Layout:
    """Which part of which worksheet is the table.

    Attributes:
        sheet: Worksheet name, or ``None`` for the first sheet.
        header_row: 1-based header row, or ``None``.
        cell_range: Part of the sheet, or ``None`` for the used area.
    """

    sheet: str | None = None
    header_row: int | None = None
    cell_range: CellRange | None = None


def resolve_layout(
    definition: TableDef | None,
    sheet: str | None = None,
    header_row: int | None = None,
    cell_range: CellRange | None = None,
) -> Layout:
    """Combine a definition's source with options given on the command line.

    Options that are given explicitly win over the definition.
    """
    if definition is None:
        return Layout(sheet, header_row, cell_range)
    return Layout(
        sheet=sheet or definition.sheet,
        header_row=header_row or definition.header_row,
        cell_range=cell_range or definition.cell_range,
    )


def suggest_definition(
    path: Path,
    name: str | None = None,
    sheet: str | None = None,
    header_row: int | None = None,
    cell_range: CellRange | None = None,
) -> tuple[Definition, TableSuggestion, int]:
    """Read a workbook and suggest a definition for its table.

    Args:
        path: The workbook.
        name: Name of the definition and its table. Defaults to the file name
            without extension.
        sheet: Worksheet name. Defaults to the first sheet.
        header_row: 1-based header row.
        cell_range: Part of the sheet that holds the table.

    Returns:
        The suggested definition, the suggestion with reasons, and the number
        of data rows that were looked at.

    Raises:
        InputError: If the workbook cannot be read.
    """
    table = read_table(path, sheet=sheet, header_row=header_row, cell_range=cell_range)
    suggestion = suggest_table(table)
    table_id = name or path.stem
    table_def = TableDef(
        id=table_id,
        columns=tuple(s.column for s in suggestion.columns),
        sheet=sheet,
        header_row=header_row,
        cell_range=cell_range,
    )
    return Definition(name=table_id, tables=(table_def,)), suggestion, len(table.rows)


def apply_to_table(table: Table, definition: TableDef) -> Conversion:
    """Apply a definition and log everything that did not fit.

    Cell contents are not logged, only column names and counts.
    """
    conversion = apply_definition(table, definition)
    for problem in conversion.problems:
        logger.warning(
            "Column '%s': %d value(s) do not fit the type '%s' and were kept as they are.",
            problem.column,
            problem.count,
            _type_of(definition, problem.column),
        )
    if conversion.unknown_columns:
        logger.warning(
            "Columns not in the definition (kept as mixed data): %s",
            ", ".join(conversion.unknown_columns),
        )
    if conversion.missing_columns:
        logger.warning(
            "Columns of the definition not found in the file: %s",
            ", ".join(conversion.missing_columns),
        )
    if conversion.excluded_columns:
        logger.info("Columns excluded: %s", ", ".join(conversion.excluded_columns))
    return conversion


def _type_of(definition: TableDef, name: str) -> str:
    """Type name of a defined column, for messages."""
    column: ColumnDef | None = definition.column(name)
    return column.type.value if column else "mixed"
