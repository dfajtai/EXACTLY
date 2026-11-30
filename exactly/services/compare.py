"""Use case: compare two Excel files."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from pathlib import Path

from exactly.domain.differ import diff_tables
from exactly.domain.models import DiffResult
from exactly.infrastructure.excel import read_table
from exactly.infrastructure.storage import SnapshotStore

logger = logging.getLogger(__name__)


def compare_files(
    old_path: Path,
    new_path: Path,
    key_columns: Sequence[str],
    sheet: str | None = None,
    header_row: int | None = None,
) -> DiffResult:
    """Read two workbooks and compare the selected worksheet.

    Args:
        old_path: The older workbook.
        new_path: The newer workbook.
        key_columns: Column names that together identify a row.
        sheet: Worksheet name used in both files. Defaults to the first sheet.
        header_row: 1-based header row used in both files.

    Returns:
        The differences between the two tables.

    Raises:
        InputError: If a file or a key column is unusable (see
            ``read_table`` and ``diff_tables``).
    """
    old = read_table(old_path, sheet=sheet, header_row=header_row)
    new = read_table(new_path, sheet=sheet, header_row=header_row)
    result = diff_tables(old, new, key_columns)

    logger.info(
        "Compared %s and %s: %d changed cells or rows, %d unchanged rows",
        old_path,
        new_path,
        len(result.changes),
        result.unchanged_rows,
    )
    if result.key_problems:
        logger.warning(
            "%d rows were excluded because their key is empty or duplicated.",
            len(result.key_problems),
        )
    return result


def compare_snapshots(
    db_path: Path,
    dataset: str | None,
    first: int,
    second: int,
) -> tuple[str, DiffResult]:
    """Compare two stored snapshots of one dataset.

    Args:
        db_path: An existing snapshot database.
        dataset: Dataset name, or ``None`` if the database holds only one.
        first: Number of the older snapshot.
        second: Number of the newer snapshot.

    Returns:
        The dataset name and the differences, using the dataset's key.

    Raises:
        InputError: If the database, dataset or a snapshot number is unknown.
        StorageError: If the database cannot be read.
    """
    with SnapshotStore(db_path) as store:
        name = store.resolve_dataset(dataset)
        keys = store.key_columns(name) or ()
        old = store.load_table(name, first)
        new = store.load_table(name, second)
    result = diff_tables(old, new, keys)
    logger.info(
        "Compared snapshots #%d and #%d of '%s': %d changed cells or rows",
        first,
        second,
        name,
        len(result.changes),
    )
    return name, result
