"""Backup copies of a project: list, make, restore, delete."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

import pytest

from exactly.errors import InputError, StorageError
from exactly.infrastructure.storage import SnapshotStore, backup_path
from exactly.services.backups import (
    backup_now,
    check_project,
    delete_backup,
    list_backups,
    restore_backup,
)
from exactly.services.snapshot import take_snapshot

Make = Callable[..., Path]


def _snapshot(make: Make, tmp: Path, project: Path, name: str, rows: int) -> None:
    book = make(tmp / f"{name}.xlsx", [["Id", "V"], *[[str(i), "x"] for i in range(rows)]])
    take_snapshot(project, book, ["Id"], dataset="d")


def _versions(project: Path) -> int:
    with SnapshotStore(project) as store:
        return len(store.list_snapshots("d"))


@pytest.fixture
def project(make_workbook: Make, tmp_path: Path) -> Path:
    path = tmp_path / "p.exactly"
    _snapshot(make_workbook, tmp_path, path, "one", 2)
    return path


def test_no_backups_to_start_with(project: Path) -> None:
    assert list_backups(project) == []
    assert check_project(project) == "ok"
    assert check_project(project.with_name("none.exactly")) == "the file does not exist"


def test_backup_now_makes_numbered_copies_newest_first(
    make_workbook: Make, tmp_path: Path, project: Path
) -> None:
    backup_now(project, keep=3)
    _snapshot(make_workbook, tmp_path, project, "two", 3)
    backup_now(project, keep=3)

    backups = list_backups(project)

    assert [b.number for b in backups] == [1, 2]
    assert [b.snapshots for b in backups] == [2, 1]  # bak1 is the newer, with two versions
    assert all(b.status == "ok" for b in backups)


def test_backup_now_keeps_at_least_one_even_if_backups_are_off(project: Path) -> None:
    backup_now(project, keep=0)

    assert len(list_backups(project)) == 1


def test_old_copies_beyond_the_limit_are_dropped(project: Path) -> None:
    for _ in range(4):
        backup_now(project, keep=2)

    assert [b.number for b in list_backups(project)] == [1, 2]


def test_restore_replaces_the_project_and_keeps_what_it_replaced(
    make_workbook: Make, tmp_path: Path, project: Path
) -> None:
    backup_now(project)  # one version
    _snapshot(make_workbook, tmp_path, project, "two", 3)
    assert _versions(project) == 2

    kept = restore_backup(project, 1)

    assert _versions(project) == 1
    assert kept.name == "p.exactly.before-restore" and _versions(kept) == 2
    assert backup_path(project, 1).is_file()  # the backup itself stays
    assert not project.with_name("p.exactly.restore.tmp").exists()


def test_restore_refuses_a_damaged_backup_and_changes_nothing(project: Path) -> None:
    backup_now(project)
    backup_path(project, 1).write_bytes(b"this is not a database" * 100)

    assert list_backups(project)[0].status == "damaged"
    with pytest.raises(StorageError, match="damaged"):
        restore_backup(project, 1)
    assert _versions(project) == 1


def test_restore_works_when_the_project_file_is_gone(project: Path) -> None:
    backup_now(project)
    project.unlink()

    restore_backup(project, 1)

    assert _versions(project) == 1


def test_unknown_numbers_and_delete(project: Path) -> None:
    backup_now(project)
    with pytest.raises(InputError):
        restore_backup(project, 7)
    with pytest.raises(InputError):
        delete_backup(project, 7)

    delete_backup(project, 1)

    assert list_backups(project) == []


def test_a_locked_project_cannot_be_restored(project: Path) -> None:
    from exactly.errors import LockedError

    backup_now(project)
    lock = project.with_name(project.name + ".lock")
    lock.write_text('{"pid": 1, "host": "other-machine"}')

    with pytest.raises(LockedError):
        restore_backup(project, 1)
    assert lock.exists()
