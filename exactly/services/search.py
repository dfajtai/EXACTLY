"""Use cases around row filters: the values of a column, and searching rows."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from exactly.domain.filters import Filter, canonical
from exactly.domain.models import CellValue
from exactly.errors import InputError
from exactly.infrastructure.definition_io import definition_from_json
from exactly.infrastructure.storage import SnapshotStore

logger = logging.getLogger(__name__)

MAX_CHOICES = 2000


@dataclass(frozen=True)
class ColumnValues:
    """The values found in one column, for a pick list.

    Attributes:
        column: Column name.
        values: Distinct values as text (``None`` for empty cells), most
            frequent first.
        counts: How many rows hold each value (same order as ``values``).
        truncated: Whether there were more values than ``MAX_CHOICES``.
    """

    column: str
    values: tuple[str | None, ...]
    counts: tuple[int, ...]
    truncated: bool


@dataclass(frozen=True)
class SearchResult:
    """Rows of one snapshot that match a filter.

    Attributes:
        dataset: Dataset name.
        seq: Snapshot number.
        columns: Column names.
        rows: The first matching rows in file order.
        total: How many rows matched in all.
        searched: How many rows were looked at.
        text_columns: The columns the search text was looked for in (empty when
            there was no search text).
    """

    dataset: str
    seq: int
    columns: tuple[str, ...]
    rows: tuple[tuple[CellValue, ...], ...]
    total: int
    searched: int
    text_columns: tuple[str, ...] = ()


def column_values(
    db_path: Path, dataset: str | None, seqs: Sequence[int], column: str
) -> ColumnValues:
    """List the distinct values of a column over one or more snapshots.

    Args:
        db_path: An existing project.
        dataset: Dataset name, or ``None`` if the project holds only one.
        seqs: Snapshot numbers to look at (their values are combined).
        column: Column name.

    Raises:
        InputError: If the dataset, a snapshot or the column does not exist.
        StorageError: If the project cannot be read.
    """
    totals: dict[str | None, int] = {}
    with SnapshotStore(db_path) as store:
        name = store.resolve_dataset(dataset)
        for seq in seqs:
            info = store.get_snapshot(name, seq)
            if column not in info.columns:
                continue  # a column missing from one of the versions
            for value, count in store.column_counts(name, seq, column).items():
                text = canonical(value)
                totals[text] = totals.get(text, 0) + count
    ordered = sorted(
        totals.items(), key=lambda item: (-item[1], "" if item[0] is None else item[0])
    )
    truncated = len(ordered) > MAX_CHOICES
    ordered = ordered[:MAX_CHOICES]
    return ColumnValues(
        column,
        tuple(v for v, _ in ordered),
        tuple(c for _, c in ordered),
        truncated,
    )


def search_snapshot(
    db_path: Path,
    dataset: str | None,
    seq: int,
    where: Filter | None,
    limit: int = 2000,
    text: str = "",
    column: str | None = None,
) -> SearchResult:
    """Find the rows of one snapshot that match a filter and contain a text.

    Args:
        db_path: An existing project.
        dataset: Dataset name, or ``None`` if the project holds only one.
        seq: Snapshot number.
        where: The filter; without one every row matches.
        limit: How many rows to return at most.
        text: If not empty, only rows with this text in a cell (ignoring case).
        column: Look for the text only in this column. Without it, all columns
            are searched except those the dataset's definition marks as not searched.

    Raises:
        InputError: If the dataset or snapshot does not exist, the filter
            names an unknown column, or ``column`` is not a column of the version.
        StorageError: If the project cannot be read.
    """
    if limit < 1:
        raise InputError("The row limit must be at least 1.")
    with SnapshotStore(db_path) as store:
        name = store.resolve_dataset(dataset)
        table = store.load_table(name, seq)
        current = store.current_definition(name)
    test = (where or Filter(())).compile(table.columns)
    matched = [row for row in table.rows if test(row)]
    needle = text.strip().casefold()
    in_columns: tuple[str, ...] = ()
    if needle:
        in_columns = _text_columns(table.columns, column, current)
        at = [table.columns.index(c) for c in in_columns]
        matched = [row for row in matched if any(needle in _folded(row[i]) for i in at)]
    logger.debug("Search in '%s' #%d: %d of %d rows", name, seq, len(matched), len(table.rows))
    return SearchResult(
        name,
        seq,
        table.columns,
        tuple(matched[:limit]),
        len(matched),
        len(table.rows),
        in_columns,
    )


def _text_columns(
    columns: Sequence[str], column: str | None, definition_text: str | None
) -> tuple[str, ...]:
    """The columns a search text is looked for in."""
    if column is not None:
        if column not in columns:
            raise InputError(f"This version has no column '{column}'.")
        return (column,)
    skipped: set[str] = set()
    if definition_text:
        skipped = set(definition_from_json(definition_text).tables[0].unsearchable_columns)
    return tuple(c for c in columns if c not in skipped)


def _folded(value: CellValue) -> str:
    """A cell as lower-case text for matching (empty cells match nothing)."""
    text = canonical(value)
    return "" if text is None else text.casefold()
