"""Use cases on the project file as a whole: compacting and exporting."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from exactly.domain.definition import Definition, TableDef
from exactly.errors import InputError
from exactly.infrastructure.definition_io import (
    definition_from_json,
    definition_to_json,
    save_definition,
)
from exactly.infrastructure.lock import ProjectLock
from exactly.infrastructure.storage import DEFAULT_BACKUPS, SnapshotStore, compact_file
from exactly.services.backups import backup_now

logger = logging.getLogger(__name__)


def create_project(db_path: Path) -> None:
    """Create an empty project file, ready for its first versions.

    Raises:
        InputError: If a file with that name exists already (it is never overwritten).
        StorageError: If the file cannot be created.
    """
    if db_path.exists():
        raise InputError(
            f"'{db_path.name}' exists already. Open it, or choose another name for the new project."
        )
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with SnapshotStore(db_path, create=True):
        pass
    logger.info("Created project %s", db_path)


@dataclass(frozen=True)
class PurgeResult:
    """What deleting a dataset removed.

    Attributes:
        dataset: The dataset that was deleted.
        versions: How many versions (snapshots) were deleted.
        rows: How many stored rows those versions held.
        backup: The backup copy made before deleting (``None`` if none was made).
    """

    dataset: str
    versions: int
    rows: int
    backup: Path | None


def purge_dataset(
    db_path: Path,
    dataset: str,
    backups_keep: int = DEFAULT_BACKUPS,
    backup_first: bool = True,
    break_lock: bool = False,
) -> PurgeResult:
    """Delete a dataset and all its stored versions from a project.

    The workbooks the versions were read from are never touched: only the project
    file changes. A backup copy is made first (so the deletion can be undone with the
    backups), and the file is compacted afterwards to give the space back.

    Args:
        db_path: An existing project.
        dataset: Dataset to delete.
        backups_keep: Backup copies to keep.
        backup_first: Make a backup copy before deleting.
        break_lock: Take the project lock even if another session holds it.

    Raises:
        InputError: If the project or the dataset does not exist.
        StorageError: If the project cannot be changed.
        LockedError: If another work session holds the project lock.
    """
    if not db_path.is_file():
        raise InputError(f"Project '{db_path}' does not exist.")
    with SnapshotStore(db_path) as store:
        if dataset not in store.dataset_names():
            raise InputError(f"There is no dataset '{dataset}' in this project.")
    made = backup_now(db_path, backups_keep, break_lock) if backup_first else None
    with ProjectLock(db_path, "purge", break_lock), SnapshotStore(db_path, create=True) as store:
        versions, rows = store.delete_dataset(dataset)
        store.vacuum()
    logger.info(
        "Deleted dataset '%s' from %s: %d versions, %d rows (backup: %s)",
        dataset,
        db_path,
        versions,
        rows,
        made,
    )
    return PurgeResult(dataset, versions, rows, made)


def compact_project(
    db_path: Path, backups_keep: int = DEFAULT_BACKUPS, break_lock: bool = False
) -> tuple[int, int]:
    """Upgrade an older project file if needed, then rewrite it without free space.

    Args:
        db_path: The project file.
        backups_keep: Backup copies to keep; ``0`` turns backups off.
        break_lock: Take the project lock even if another session holds it.

    Returns:
        File size before and after, in bytes.

    Raises:
        InputError: If the file does not exist.
        StorageError: If the file is not usable or cannot be rewritten.
        LockedError: If another work session holds the project lock.
    """
    if not db_path.is_file():
        raise InputError(f"Database '{db_path}' does not exist.")
    with ProjectLock(db_path, "compact", break_lock):
        with SnapshotStore(db_path, create=True, backups_keep=backups_keep):
            pass  # opening upgrades an older schema, with a backup
        return compact_file(db_path, backups_keep)


def export_definition(
    db_path: Path, output: Path, dataset: str | None = None, seq: int | None = None
) -> Definition:
    """Write the definition a snapshot was taken with to a JSON file.

    Args:
        db_path: An existing project file.
        output: Where to write the definition.
        dataset: Dataset name, or ``None`` if the project has only one.
        seq: Snapshot number; defaults to the latest.

    Returns:
        The exported definition.

    Raises:
        InputError: If the snapshot does not exist or was stored without a
            definition, or the file cannot be written.
        StorageError: If the project cannot be read.
    """
    with SnapshotStore(db_path) as store:
        name = store.resolve_dataset(dataset)
        number = seq if seq is not None else store.list_snapshots(name)[-1].seq
        text = store.definition_json(name, number)
    if text is None:
        raise InputError(f"Snapshot #{number} of '{name}' was stored without a definition.")
    definition = definition_from_json(text)
    save_definition(definition, output)
    return definition


def stored_table_definition(db_path: Path, dataset: str | None = None) -> TableDef | None:
    """Return the definition the latest snapshot of a dataset was taken with.

    Args:
        db_path: An existing project file.
        dataset: Dataset name, or ``None`` if the project has only one.

    Returns:
        The table definition, or ``None`` if the snapshot has none.

    Raises:
        InputError: If the dataset is unknown or has no snapshots.
        StorageError: If the project cannot be read.
    """
    with SnapshotStore(db_path) as store:
        name = store.resolve_dataset(dataset)
        text = store.current_definition(name)
    return definition_from_json(text).tables[0] if text else None


def save_table_definition(
    db_path: Path,
    dataset: str,
    table: TableDef,
    now: datetime | None = None,
    break_lock: bool = False,
) -> None:
    """Save a definition in the project for the next snapshots of a dataset.

    No snapshot is made; earlier snapshots keep the definition they were taken
    with. The next ``snapshot`` of the dataset uses it unless another
    definition is given.

    Raises:
        InputError: If the project or dataset does not exist.
        StorageError: If the project cannot be written.
        LockedError: If another work session holds the project lock.
    """
    if not db_path.is_file():
        raise InputError(f"Project '{db_path}' does not exist.")
    moment = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    text = definition_to_json(Definition(name=table.id, tables=(table,)))
    with ProjectLock(db_path, "save definition", break_lock), SnapshotStore(
        db_path, create=True
    ) as store:
        store.set_current_definition(dataset, text, moment)


def rename_snapshot(
    db_path: Path, dataset: str, seq: int, label: str, break_lock: bool = False
) -> None:
    """Give a stored snapshot another label (empty removes it).

    Raises:
        InputError: If the project or snapshot does not exist.
        StorageError: If the project cannot be written.
        LockedError: If another work session holds the project lock.
    """
    if not db_path.is_file():
        raise InputError(f"Project '{db_path}' does not exist.")
    with ProjectLock(db_path, "rename", break_lock), SnapshotStore(db_path, create=True) as store:
        store.set_label(dataset, seq, label.strip() or None)
