"""Use cases: store a snapshot of an Excel file, and list stored snapshots."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from exactly.domain.differ import check_key_columns, index_rows, key_positions
from exactly.domain.fingerprint import content_hash
from exactly.domain.models import DatasetLog, SnapshotInfo, SourceInfo, Table
from exactly.errors import InputError
from exactly.infrastructure.excel import read_workbook
from exactly.infrastructure.files import file_facts, sha256_of
from exactly.infrastructure.storage import SnapshotStore

logger = logging.getLogger(__name__)


def take_snapshot(
    db_path: Path,
    file_path: Path,
    key_columns: Sequence[str],
    sheet: str | None = None,
    header_row: int | None = None,
    dataset: str | None = None,
    label: str | None = None,
    force: bool = False,
    include_author: bool = True,
    now: datetime | None = None,
) -> SnapshotInfo:
    """Read a workbook and store it as the next snapshot of a dataset.

    Rows with an empty or duplicated key are stored as they are (nothing is
    lost) and a warning is logged; they are excluded later when comparing.

    Args:
        db_path: The snapshot database; created if it does not exist.
        file_path: The workbook to store.
        key_columns: Key column names. May be empty for an existing dataset,
            in which case its stored key is reused.
        sheet: Worksheet name. Defaults to the first sheet.
        header_row: 1-based header row. Defaults to the first non-empty row.
        dataset: Dataset name. Defaults to the file name without extension.
        label: Free text stored with the snapshot.
        force: Store even if the data equals the latest snapshot.
        include_author: Keep the author names stored in the file (creator and
            last modified by). Pass ``False`` to leave them out.
        now: Time to record. Defaults to the current UTC time.

    Returns:
        Metadata of the new snapshot.

    Raises:
        InputError: For unusable files or keys, a key that differs from the
            dataset's, a missing key for a new dataset, or data that equals
            the latest snapshot without ``force``.
        StorageError: If the database cannot be used.
    """
    keys = tuple(key_columns)
    if not keys and not db_path.is_file():
        raise InputError("--key is required when a new dataset is created.")

    table, properties = read_workbook(file_path, sheet=sheet, header_row=header_row)
    if not include_author:
        properties = replace(properties, creator=None, last_modified_by=None)
    size, modified_at = file_facts(file_path)
    source = SourceInfo(
        name=file_path.name,
        sha256=sha256_of(file_path),
        content_sha256=content_hash(table),
        size=size,
        modified_at=modified_at,
        properties=properties,
    )
    name = dataset or file_path.stem
    if keys:
        _check_keys(table, keys)

    moment = now or datetime.now(timezone.utc)
    taken_at = moment.strftime("%Y-%m-%dT%H:%M:%SZ")

    with SnapshotStore(db_path, create=True) as store:
        if not keys:
            stored = store.key_columns(name)
            if stored is None:
                raise InputError(f"--key is required when a new dataset ('{name}') is created.")
            keys = stored
            _check_keys(table, keys)
        key_indexes = key_positions(table, keys, "new")
        problems = index_rows(table, keys, "new")[1]
        info = store.add_snapshot(
            dataset=name,
            key_columns=keys,
            table=table,
            key_indexes=key_indexes,
            source=source,
            label=label,
            taken_at=taken_at,
            force=force,
        )

    if problems:
        logger.warning(
            "%d rows have an empty or duplicated key. They are stored but will be "
            "excluded from comparisons.",
            len(problems),
        )
    logger.info(
        "Stored snapshot #%d of '%s': %d rows, %d columns",
        info.seq,
        info.dataset,
        info.row_count,
        len(info.columns),
    )
    return info


def snapshot_log(db_path: Path, dataset: str | None = None) -> list[DatasetLog]:
    """List datasets with their snapshots.

    Args:
        db_path: An existing snapshot database.
        dataset: Only this dataset. If ``None``, list every dataset.

    Returns:
        One entry per dataset, sorted by name.

    Raises:
        InputError: If the database does not exist or the dataset is unknown.
        StorageError: If the database cannot be read.
    """
    with SnapshotStore(db_path) as store:
        names = [store.resolve_dataset(dataset)] if dataset else store.dataset_names()
        if not names:
            raise InputError("The database has no snapshots yet.")
        logs = []
        for name in names:
            keys = store.key_columns(name) or ()
            logs.append(DatasetLog(name, keys, tuple(store.list_snapshots(name))))
        return logs


def _check_keys(table: Table, keys: tuple[str, ...]) -> None:
    """Validate key names and make sure the table has those columns."""
    check_key_columns(keys)
    key_positions(table, keys, "new")
