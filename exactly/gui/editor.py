"""State and actions of the definition editor, without any widgets.

The window (``exactly.gui.app``) only shows this state and forwards clicks, so
everything here can be tested without a display.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from pathlib import Path

from exactly.domain.convert import ColumnProblem, apply_definition
from exactly.domain.definition import (
    CellRange,
    ColumnDef,
    ColumnRole,
    ColumnType,
    Definition,
    TableDef,
    format_range,
    parse_range,
)
from exactly.domain.models import CellValue, SnapshotInfo, Table
from exactly.domain.suggest import suggest_table
from exactly.errors import InputError
from exactly.infrastructure.definition_io import load_definition, save_definition
from exactly.infrastructure.excel import list_sheets, read_table
from exactly.infrastructure.reporting import format_value
from exactly.infrastructure.storage import DEFAULT_BACKUPS
from exactly.services.snapshot import take_snapshot

logger = logging.getLogger(__name__)

PREVIEW_ROWS = 15


@dataclass(frozen=True)
class ColumnRow:
    """One line of the column table.

    Attributes:
        name: Column name.
        type: Chosen type.
        role: Chosen role.
        reason: Why the program suggested this type, or ``""`` for columns
            that came from a loaded definition.
        samples: A few example values, as text.
        searchable: Whether a search without a chosen column looks in this column.
    """

    name: str
    type: ColumnType
    role: ColumnRole
    reason: str
    samples: str
    searchable: bool = True


class DefinitionEditor:
    """Edit the definition of one table of one workbook."""

    def __init__(self) -> None:
        """Start with nothing open."""
        self.path: Path | None = None
        self.sheets: list[str] = []
        self.formula_columns: tuple[str, ...] = ()
        self.sheet: str | None = None
        self.header_row: int | None = None
        self.cell_range: CellRange | None = None
        self.table_id = ""
        self.columns: list[ColumnRow] = []
        self.label_columns: list[str] = []
        self._table: Table | None = None

    # --- opening and layout -----------------------------------------------

    def open_workbook(self, path: Path) -> None:
        """Open a workbook, show its first sheet and suggest a definition.

        Raises:
            InputError: If the workbook cannot be read.
        """
        sheets = list_sheets(path)
        self.path = path
        self.sheets = sheets
        self.sheet = sheets[0]
        self.header_row = None
        self.cell_range = None
        self.table_id = path.stem
        self.columns = []
        self.reload()

    def set_layout(self, sheet: str | None, header_row: str, cell_range: str) -> None:
        """Change sheet, header row and range, and read the table again.

        Types and roles already chosen are kept for columns with the same name.

        Args:
            sheet: Worksheet name.
            header_row: Header row as typed; empty for automatic.
            cell_range: Range as typed (``A1:AB500``); empty for the used area.

        Raises:
            InputError: For an unusable row number or range, or an unreadable file.
        """
        row_text = header_row.strip()
        if row_text and not (row_text.isascii() and row_text.isdigit() and int(row_text) >= 1):
            raise InputError(f"The header row must be a number from 1, not '{row_text}'.")
        new_range = parse_range(cell_range.strip()) if cell_range.strip() else None
        self.sheet = sheet or self.sheet
        self.header_row = int(row_text) if row_text else None
        self.cell_range = new_range
        self.reload()

    def reload(self) -> None:
        """Read the table with the current layout and suggest types and roles."""
        if self.path is None:
            raise InputError("Open a workbook first.")
        table = read_table(
            self.path,
            sheet=self.sheet,
            header_row=self.header_row,
            cell_range=self.cell_range,
            detect_formulas=True,
        )
        self.formula_columns = table.formula_columns
        chosen = {row.name: row for row in self.columns}
        rows = []
        for suggestion in suggest_table(table).columns:
            column = suggestion.column
            old = chosen.get(column.name)
            rows.append(
                ColumnRow(
                    name=column.name,
                    type=old.type if old else column.type,
                    role=old.role if old else column.role,
                    reason=suggestion.reason,
                    samples=", ".join(format_value(v) for v in suggestion.samples),
                    searchable=old.searchable if old else True,
                )
            )
        self._table = table
        self.columns = rows
        self.label_columns = [n for n in self.label_columns if n in {r.name for r in rows}]

    @property
    def range_text(self) -> str:
        """The current range as text, or ``""``."""
        return format_range(self.cell_range) if self.cell_range else ""

    # --- editing -----------------------------------------------------------

    def set_type(self, index: int, column_type: ColumnType) -> None:
        """Choose the type of a column."""
        self.columns[index] = replace(self.columns[index], type=column_type)

    def set_role(self, index: int, role: ColumnRole) -> None:
        """Choose the role of a column."""
        self.columns[index] = replace(self.columns[index], role=role)
        if role is ColumnRole.EXCLUDE:
            self.set_in_label(index, False)

    def set_searchable(self, index: int, searchable: bool) -> None:
        """Choose whether a search without a chosen column looks in a column."""
        self.columns[index] = replace(self.columns[index], searchable=searchable)

    def set_in_label(self, index: int, wanted: bool) -> None:
        """Add a column to the row name (after the others) or take it out."""
        name = self.columns[index].name
        if wanted and name not in self.label_columns:
            if self.columns[index].role is ColumnRole.EXCLUDE:
                raise InputError("An excluded column is not stored, so it cannot name a row.")
            self.label_columns.append(name)
        elif not wanted and name in self.label_columns:
            self.label_columns.remove(name)

    # --- results -----------------------------------------------------------

    def preview(self) -> tuple[tuple[str, ...], list[tuple[CellValue, ...]]]:
        """Return the column names and the first rows of the table."""
        if self._table is None:
            return (), []
        return self._table.columns, list(self._table.rows[:PREVIEW_ROWS])

    @property
    def has_key(self) -> bool:
        """Whether at least one column has the role ``key``."""
        return any(c.role is ColumnRole.KEY for c in self.columns)

    def table_definition(self) -> TableDef:
        """Build the definition of the table as currently edited."""
        return TableDef(
            id=self.table_id or "table",
            columns=tuple(ColumnDef(c.name, c.type, c.role, c.searchable) for c in self.columns),
            sheet=self.sheet,
            header_row=self.header_row,
            cell_range=self.cell_range,
            label_columns=tuple(self.label_columns),
        )

    def definition(self) -> Definition:
        """Build the definition file content as currently edited."""
        table = self.table_definition()
        return Definition(name=table.id, tables=(table,))

    def problems(self) -> list[ColumnProblem]:
        """Values that do not fit the chosen types (kept as they are when stored)."""
        if self._table is None:
            return []
        return list(apply_definition(self._table, self.table_definition()).problems)

    # --- files -------------------------------------------------------------

    def load_definition_file(self, path: Path) -> None:
        """Take the layout, types and roles from a definition file.

        The workbook must be open. Columns the file does not mention keep
        their suggestion.

        Raises:
            InputError: If the file is unusable or the workbook cannot be read.
        """
        self.apply_table_definition(load_definition(path).table(None))

    def apply_table_definition(self, table: TableDef) -> None:
        """Take the layout, types and roles from a table definition.

        Raises:
            InputError: If the workbook cannot be read with that layout.
        """
        self.sheet = table.sheet or self.sheet
        self.header_row = table.header_row
        self.cell_range = table.cell_range
        self.table_id = table.id
        self.columns = [
            ColumnRow(c.name, c.type, c.role, "", "", c.searchable) for c in table.columns
        ]
        self.label_columns = list(table.label_columns)
        self.reload()

    def save_definition_file(self, path: Path) -> None:
        """Write the definition as JSON.

        Raises:
            InputError: If the file cannot be written.
        """
        save_definition(self.definition(), path)

    def take_snapshot(
        self, project: Path, label: str | None = None, backups_keep: int = DEFAULT_BACKUPS
    ) -> SnapshotInfo:
        """Store the open workbook as the next snapshot of a project.

        Raises:
            InputError: If nothing is open, no column is a key, or the data
                equals the latest snapshot.
            StorageError: If the project cannot be used.
            LockedError: If another work session holds the project lock.
        """
        if self.path is None:
            raise InputError("Open a workbook first.")
        table = self.table_definition()
        if not table.key_columns:
            raise InputError("Choose at least one column with the role 'key' first.")
        return take_snapshot(
            db_path=project,
            file_path=self.path,
            key_columns=(),
            label=label or None,
            definition=table,
            backups_keep=backups_keep,
        )
