"""Core data types shared by all layers."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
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
        formula_columns: Columns whose cells are formulas in the workbook (the
            values are their cached results). Informational only: it is never
            compared and not part of the content hash.
    """

    columns: tuple[str, ...]
    rows: tuple[tuple[CellValue, ...], ...]
    formula_columns: tuple[str, ...] = ()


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
        ignored_columns: Columns left out of the comparison on purpose.
        where: Description of the row filter that was applied, if any.
        formula_columns: Compared columns that hold formulas (in either version),
            so the values shown are results, not typed values.
        labels: Readable names of the changed rows by key (the values of the
            label columns of the definition); rows without a label are absent.
        unsearchable_columns: Columns a search without a chosen column skips.
    """

    key_columns: tuple[str, ...]
    changes: tuple[Change, ...]
    added_columns: tuple[str, ...]
    removed_columns: tuple[str, ...]
    key_problems: tuple[KeyProblem, ...]
    unchanged_rows: int
    ignored_columns: tuple[str, ...] = ()
    where: str | None = None
    formula_columns: tuple[str, ...] = ()
    labels: Mapping[Key, str] = field(default_factory=dict)
    unsearchable_columns: tuple[str, ...] = ()

    @property
    def has_differences(self) -> bool:
        """Whether anything differs, including columns added or removed."""
        return bool(self.changes or self.added_columns or self.removed_columns)


@dataclass(frozen=True)
class DocumentProperties:
    """Descriptive properties stored inside the workbook file.

    These are what Windows Explorer shows as author, tags and dates. They are
    informational only: the user can edit them and they may be blank, so they
    are never proof of who changed what. Times are UTC by convention.

    Attributes:
        creator: Author who created the file.
        last_modified_by: Person who saved it last.
        created: Creation time, ``YYYY-MM-DDTHH:MM:SSZ``.
        modified: Time of the last save, same format.
        title: Document title.
        keywords: The "tags" field.
    """

    creator: str | None = None
    last_modified_by: str | None = None
    created: str | None = None
    modified: str | None = None
    title: str | None = None
    keywords: str | None = None


@dataclass(frozen=True)
class SourceInfo:
    """Where a snapshot came from, and how to recognize the same data again.

    Attributes:
        name: File name, without folder.
        sha256: SHA-256 of the file bytes. Changes whenever the file is saved
            again, even without edits.
        content_sha256: SHA-256 of the table content, see
            ``domain.fingerprint``. Equal for tables with the same data
            regardless of row order, column order or how the file was saved.
        size: File size in bytes.
        modified_at: File system modification time, UTC, as reported by the
            operating system when the snapshot was taken.
        properties: Properties stored inside the workbook.
        sheet: The worksheet the table was read from (``None`` for snapshots
            stored before the sheet was recorded).
        formula_columns: Columns that held formulas when the version was stored
            (empty if none, or for snapshots stored before this was recorded).
    """

    name: str
    sha256: str
    content_sha256: str
    size: int
    modified_at: str
    properties: DocumentProperties = DocumentProperties()
    sheet: str | None = None
    formula_columns: tuple[str, ...] = ()


@dataclass(frozen=True)
class SnapshotInfo:
    """Metadata of one stored snapshot.

    Attributes:
        dataset: Name of the dataset the snapshot belongs to.
        seq: Number of the snapshot within its dataset, starting at 1.
        taken_at: UTC time of storing, ISO 8601 (``2024-05-01T13:30:00Z``).
        label: Free text given by the user, if any.
        source: The file the data came from.
        columns: Column names in file order.
        row_count: Number of stored data rows.
    """

    dataset: str
    seq: int
    taken_at: str
    label: str | None
    source: SourceInfo
    columns: tuple[str, ...]
    row_count: int


@dataclass(frozen=True)
class DatasetLog:
    """A dataset with its key and all its snapshots, oldest first."""

    name: str
    key_columns: tuple[str, ...]
    snapshots: tuple[SnapshotInfo, ...]


@dataclass(frozen=True)
class HistoryEntry:
    """What happened to one row in one snapshot.

    Attributes:
        snapshot: The snapshot this entry describes.
        present: Whether the row exists in this snapshot.
        changes: Differences against the previous snapshot: ``ADDED`` when
            the row first appears (or reappears), ``REMOVED`` when it
            disappears, one ``MODIFIED`` per changed cell, empty if the row is
            unchanged.
        key_problems: Set if the key was ambiguous in this snapshot.
    """

    snapshot: SnapshotInfo
    present: bool
    changes: tuple[Change, ...]
    key_problems: tuple[KeyProblem, ...]


@dataclass(frozen=True)
class RowHistory:
    """The life of one row across all snapshots of a dataset.

    Attributes:
        dataset: Dataset name.
        key_columns: Key column names.
        key_text: The key values as the user typed them.
        entries: One entry per snapshot in which the row exists or was just
            removed, oldest first.
    """

    dataset: str
    key_columns: tuple[str, ...]
    key_text: tuple[str, ...]
    entries: tuple[HistoryEntry, ...]
