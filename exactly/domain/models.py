"""Core data types shared by all layers."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional, Tuple, Union

# Evaluated at runtime, so typing constructs are required on Python 3.8.
CellValue = Optional[Union[str, int, float, bool]]
Key = Tuple[CellValue, ...]


class ChangeKind(Enum):
    """How a row differs between two snapshots."""

    ADDED = "added"
    REMOVED = "removed"
    MODIFIED = "modified"


@dataclass(frozen=True)
class Table:
    """A rectangular table read from one worksheet.

    Attributes:
        columns: Column names in file order.
        rows: Data rows, each as long as ``columns``.
    """

    columns: tuple[str, ...]
    rows: tuple[tuple[CellValue, ...], ...]


@dataclass(frozen=True)
class Change:
    """One difference between two snapshots.

    ``MODIFIED`` produces one ``Change`` per differing cell. ``ADDED`` and
    ``REMOVED`` produce one ``Change`` per row.

    Attributes:
        kind: Added, removed or modified.
        key: Key values identifying the row.
        column: Column of the changed cell, only for ``MODIFIED``.
        old: Previous value, only for ``MODIFIED``.
        new: New value, only for ``MODIFIED``.
        row: The whole row as ``(column, value)`` pairs, only for ``ADDED``
            and ``REMOVED``.
    """

    kind: ChangeKind
    key: Key
    column: str | None = None
    old: CellValue = None
    new: CellValue = None
    row: tuple[tuple[str, CellValue], ...] = ()


@dataclass(frozen=True)
class KeyProblem:
    """A row that could not take part in the comparison.

    Attributes:
        side: ``"old"`` or ``"new"``.
        row_number: 1-based position among the data rows (header excluded,
            empty rows already removed), not the Excel row number.
        key: The key values of the row. Contains ``None`` for an empty key.
        reason: ``"empty"`` if a key cell is blank, ``"duplicate"`` if the
            key occurs more than once on that side.
    """

    side: str
    row_number: int
    key: Key
    reason: str


@dataclass(frozen=True)
class DiffResult:
    """Everything that differs between two tables.

    Attributes:
        key_columns: Names of the key columns used to match rows.
        changes: Added, removed and modified items, in report order.
        added_columns: Columns present only in the new table.
        removed_columns: Columns present only in the old table.
        key_problems: Rows excluded from the comparison, see ``KeyProblem``.
        unchanged_rows: Number of matched rows with identical values.
    """

    key_columns: tuple[str, ...]
    changes: tuple[Change, ...]
    added_columns: tuple[str, ...]
    removed_columns: tuple[str, ...]
    key_problems: tuple[KeyProblem, ...]
    unchanged_rows: int

    @property
    def has_differences(self) -> bool:
        """Whether anything differs, including columns added or removed."""
        return bool(self.changes or self.added_columns or self.removed_columns)
