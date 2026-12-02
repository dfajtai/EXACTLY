"""Use cases: store a snapshot of an Excel file, and list stored snapshots."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from exactly.domain.convert import drop_columns
from exactly.domain.definition import CellRange, Definition, TableDef
from exactly.domain.differ import check_key_columns, index_rows, key_positions
from exactly.domain.fingerprint import content_hash
from exactly.domain.models import DatasetLog, SnapshotInfo, SourceInfo, Table
from exactly.errors import ExactlyError, InputError
from exactly.infrastructure.definition_io import definition_to_json
from exactly.infrastructure.excel import list_sheets, read_workbook
from exactly.infrastructure.files import file_facts, sha256_of
from exactly.infrastructure.lock import ProjectLock
from exactly.infrastructure.storage import DEFAULT_BACKUPS, SnapshotStore
from exactly.services.definitions import apply_to_table, resolve_layout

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
    cell_range: CellRange | None = None,
    definition: TableDef | None = None,
    backups_keep: int = DEFAULT_BACKUPS,
    break_lock: bool = False,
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
        cell_range: Part of the sheet that holds the table.
        definition: Table definition. It sets the sheet and range (unless given
            explicitly), the key columns (unless ``key_columns`` is given) and
            the default dataset name (its table id), converts values to the
            defined types and leaves out excluded columns. Ignored columns are
            stored, but do not count for the content hash. It is stored with
            the snapshot.
        backups_keep: Backup copies to keep if the database has to be upgraded.
        break_lock: Take the project lock even if another session holds it.

    Returns:
        Metadata of the new snapshot.

    Raises:
        InputError: For unusable files or keys, a key that differs from the
            dataset's, a missing key for a new dataset, or data that equals
            the latest snapshot without ``force``.
        StorageError: If the database cannot be used.
        LockedError: If another work session holds the project lock.
    """
    keys = tuple(key_columns) or (definition.key_columns if definition else ())
    if not keys and not db_path.is_file():
        raise InputError("--key (or a definition with key columns) is required for a new dataset.")

    layout = resolve_layout(definition, sheet, header_row, cell_range)
    table, properties = read_workbook(
        file_path,
        sheet=layout.sheet,
        header_row=layout.header_row,
        cell_range=layout.cell_range,
        detect_formulas=True,
    )
    compared = table
    if definition is not None:
        table = apply_to_table(table, definition).table
        compared = drop_columns(table, definition.ignored_columns)
    if not include_author:
        properties = replace(properties, creator=None, last_modified_by=None)
    size, modified_at = file_facts(file_path)
    source = SourceInfo(
        name=file_path.name,
        sha256=sha256_of(file_path),
        content_sha256=content_hash(compared),
        size=size,
        modified_at=modified_at,
        properties=properties,
        sheet=layout.sheet or _first_sheet(file_path),
        formula_columns=table.formula_columns,
    )
    name = dataset or (definition.id if definition else file_path.stem)
    if keys:
        _check_keys(table, keys)

    moment = now or datetime.now(timezone.utc)
    taken_at = moment.strftime("%Y-%m-%dT%H:%M:%SZ")

    stored_definition = (
        definition_to_json(Definition(name=definition.id, tables=(definition,)))
        if definition
        else None
    )
    with ProjectLock(db_path, "snapshot", break_lock), SnapshotStore(
        db_path, create=True, backups_keep=backups_keep
    ) as store:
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
            definition_json=stored_definition,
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


def snapshot_log(
    db_path: Path, dataset: str | None = None, allow_empty: bool = False
) -> list[DatasetLog]:
    """List datasets with their snapshots.

    Args:
        db_path: An existing snapshot database.
        dataset: Only this dataset. If ``None``, list every dataset.
        allow_empty: Return an empty list for a project without snapshots instead of
            raising an error (a freshly created project).

    Returns:
        One entry per dataset, sorted by name.

    Raises:
        InputError: If the database does not exist or the dataset is unknown.
        StorageError: If the database cannot be read.
    """
    with SnapshotStore(db_path) as store:
        names = [store.resolve_dataset(dataset)] if dataset else store.dataset_names()
        if not names:
            if allow_empty:
                return []
            raise InputError("The database has no snapshots yet.")
        logs = []
        for name in names:
            keys = store.key_columns(name) or ()
            logs.append(DatasetLog(name, keys, tuple(store.list_snapshots(name))))
        return logs


def _first_sheet(path: Path) -> str | None:
    """Name of the first worksheet (the one read when none is chosen), if it can be found."""
    try:
        return list_sheets(path)[0]
    except ExactlyError:
        return None


def _check_keys(table: Table, keys: tuple[str, ...]) -> None:
    """Validate key names and make sure the table has those columns."""
    check_key_columns(keys)
    key_positions(table, keys, "new")
