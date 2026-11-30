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
    ``REMOVED`` produce one ``Change`` per row with no column set.

    Attributes:
        kind: Added, removed or modified.
        key: Key values identifying the row.
        column: Column of the changed cell, only for ``MODIFIED``.
        old: Previous value, only for ``MODIFIED``.
        new: New value, only for ``MODIFIED``.
    """

    kind: ChangeKind
    key: Key
    column: str | None = None
    old: CellValue = None
    new: CellValue = None
