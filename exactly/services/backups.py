"""Use cases for the backup copies of a project file.

Backups are the files ``<project>.bak1`` (newest) to ``<project>.bakN`` that
are written next to the project whenever it is rewritten or upgraded, and
whenever the user asks for one. Restoring never destroys anything: the file it
replaces is kept as ``<project>.before-restore``.
"""

from __future__ import annotations

import contextlib
import logging
import os
import shutil
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from exactly.errors import InputError, StorageError
from exactly.infrastructure.lock import ProjectLock
from exactly.infrastructure.storage import DEFAULT_BACKUPS, backup_path, make_backup

logger = logging.getLogger(__name__)

MAX_BACKUPS = 99
_SUFFIX = ".before-restore"


@dataclass(frozen=True)
class BackupInfo:
    """One backup copy.

    Attributes:
        number: ``1`` is the newest.
        path: The backup file.
        size: Size in bytes.
        modified: Local time the copy was made.
        status: ``ok`` or ``damaged`` (SQLite finds it unusable).
        snapshots: Number of stored snapshots in it (``0`` if damaged).
    """

    number: int
    path: Path
    size: int
    modified: datetime
    status: str
    snapshots: int


def list_backups(project: Path) -> list[BackupInfo]:
    """The backup copies of a project, newest first, each checked."""
    found = []
    for number in range(1, MAX_BACKUPS + 1):
        path = backup_path(project, number)
        if not path.is_file():
            continue
        stat = path.stat()
        status, snapshots = _inspect(path)
        found.append(
            BackupInfo(
                number, path, stat.st_size, datetime.fromtimestamp(stat.st_mtime), status, snapshots
            )
        )
    return found


def check_project(project: Path) -> str:
    """Check that a project file is intact.

    Returns:
        ``"ok"`` or a short description of the problem.
    """
    if not project.is_file():
        return "the file does not exist"
    status, _count = _inspect(project)
    return "ok" if status == "ok" else "the file is damaged"


def backup_now(project: Path, keep: int = DEFAULT_BACKUPS, break_lock: bool = False) -> Path:
    """Make a backup copy now (at least one is kept, whatever ``keep`` says).

    Returns:
        The new backup, ``<project>.bak1``.

    Raises:
        InputError: If the project does not exist.
        StorageError: If the copy cannot be written or fails its check.
        LockedError: If another work session holds the project lock.
    """
    if not project.is_file():
        raise InputError(f"Project '{project}' does not exist.")
    with ProjectLock(project, "backup", break_lock):
        conn = sqlite3.connect(str(project))
        try:
            made = make_backup(conn, project, max(keep, 1))
        except sqlite3.Error as exc:
            raise StorageError(f"Cannot back up '{project}': {exc}.") from exc
        finally:
            conn.close()
    if made is None:  # cannot happen with keep >= 1
        raise StorageError(f"Cannot back up '{project}'.")
    return made


def restore_backup(project: Path, number: int, break_lock: bool = False) -> Path:
    """Replace the project with one of its backups.

    The backup is checked first and left in place. The file that is replaced is
    kept as ``<project>.before-restore`` (an earlier such copy is overwritten).

    Returns:
        The file the replaced project was kept as (empty file name if there was
        no project to keep).

    Raises:
        InputError: If the backup does not exist.
        StorageError: If the backup is damaged or the files cannot be written.
        LockedError: If another work session holds the project lock.
    """
    source = backup_path(project, number)
    if not source.is_file():
        raise InputError(f"There is no backup number {number} of '{project.name}'.")
    kept = project.with_name(project.name + _SUFFIX)
    staging = project.with_name(project.name + ".restore.tmp")
    with ProjectLock(project, "restore", break_lock):
        status, _count = _inspect(source)
        if status != "ok":
            raise StorageError(f"Backup {number} is damaged and cannot be restored.")
        try:
            shutil.copy2(source, staging)
            if project.is_file():
                shutil.copy2(project, kept)
            os.replace(staging, project)
        except OSError as exc:
            _discard(staging)
            raise StorageError(f"Cannot restore '{project}': {exc.strerror or exc}.") from exc
    logger.info("Restored %s from backup %d (the replaced file is %s)", project, number, kept)
    return kept


def delete_backup(project: Path, number: int) -> None:
    """Delete one backup copy.

    Raises:
        InputError: If it does not exist.
        StorageError: If it cannot be deleted.
    """
    path = backup_path(project, number)
    if not path.is_file():
        raise InputError(f"There is no backup number {number} of '{project.name}'.")
    try:
        path.unlink()
    except OSError as exc:
        raise StorageError(f"Cannot delete '{path}': {exc.strerror or exc}.") from exc


def _inspect(path: Path) -> tuple[str, int]:
    """Check a database file read-only; return ``("ok" | "damaged", snapshot count)``."""
    try:
        conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        try:
            result = conn.execute("PRAGMA quick_check").fetchone()
            if result is None or result[0] != "ok":
                return "damaged", 0
            count = conn.execute("SELECT COUNT(*) FROM snapshot").fetchone()
        finally:
            conn.close()
    except sqlite3.Error:
        return "damaged", 0
    return "ok", int(count[0])


def _discard(path: Path) -> None:
    """Remove a temporary file if it exists."""
    with contextlib.suppress(OSError):
        path.unlink()
