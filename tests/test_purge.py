"""Deleting a dataset (all its versions) from a project; the source files are never touched."""

from __future__ import annotations

from pathlib import Path

import pytest
from openpyxl import Workbook

from exactly.errors import InputError
from exactly.gui.workflow import add_versions, plan_versions
from exactly.infrastructure.storage import SnapshotStore
from exactly.services.backups import restore_backup
from exactly.services.project import purge_dataset, save_table_definition
from exactly.services.snapshot import snapshot_log
from tests.test_sheets import table


def workbook(path: Path, rows: list[list[object]]) -> Path:
    book = Workbook()
    sheet = book.active
    for row in [["Id", "Pay"], *rows]:
        sheet.append(row)
    book.save(path)
    return path


@pytest.fixture
def project(tmp_path: Path) -> Path:
    path = tmp_path / "p.exactly"
    hr = [workbook(tmp_path / f"hr_{n}.xlsx", [["1", n], ["2", 5]]) for n in (1, 2)]
    orders = [workbook(tmp_path / f"orders_{n}.xlsx", [["9", n]]) for n in (1, 2, 3)]
    add_versions(path, table(), "hr", plan_versions(hr))
    add_versions(path, table(), "orders", plan_versions(orders))
    return path


def test_the_dataset_and_all_its_versions_are_deleted_and_the_rest_stays(
    project: Path, tmp_path: Path
) -> None:
    result = purge_dataset(project, "orders")
    assert (result.dataset, result.versions, result.rows) == ("orders", 3, 3)
    assert [log.name for log in snapshot_log(project)] == ["hr"]
    assert [len(log.snapshots) for log in snapshot_log(project)] == [2]
    with SnapshotStore(project) as store:
        assert store.load_table("hr", 2).rows == (("1", 2), ("2", 5))
    # the workbooks are never touched
    assert all((tmp_path / f"orders_{n}.xlsx").is_file() for n in (1, 2, 3))
    assert all((tmp_path / f"hr_{n}.xlsx").is_file() for n in (1, 2))


def test_a_backup_is_made_first_and_brings_the_data_back(project: Path) -> None:
    result = purge_dataset(project, "orders")
    assert result.backup is not None and result.backup.is_file()
    restore_backup(project, 1)
    assert [log.name for log in snapshot_log(project)] == ["hr", "orders"]


def test_without_a_backup_none_is_made(project: Path) -> None:
    before = {p.name for p in project.parent.iterdir()}
    result = purge_dataset(project, "orders", backup_first=False)
    assert result.backup is None
    assert {p.name for p in project.parent.iterdir()} == before


def test_an_unknown_dataset_changes_nothing_and_makes_no_backup(project: Path) -> None:
    before = {p.name for p in project.parent.iterdir()}
    with pytest.raises(InputError, match="no dataset 'nope'"):
        purge_dataset(project, "nope")
    assert {p.name for p in project.parent.iterdir()} == before
    assert [log.name for log in snapshot_log(project)] == ["hr", "orders"]


def test_deleting_the_last_dataset_leaves_an_empty_usable_project(project: Path) -> None:
    purge_dataset(project, "orders")
    purge_dataset(project, "hr")
    assert snapshot_log(project, allow_empty=True) == []
    with SnapshotStore(project) as store:
        assert store.dataset_names() == []


def test_definitions_nothing_uses_any_more_are_removed(project: Path) -> None:
    save_table_definition(project, "orders", table("Other"))
    with SnapshotStore(project) as store:
        before = store._conn.execute("SELECT COUNT(*) FROM definition").fetchone()[0]
    purge_dataset(project, "orders")
    with SnapshotStore(project) as store:
        after = store._conn.execute("SELECT COUNT(*) FROM definition").fetchone()[0]
        saved = store._conn.execute("SELECT COUNT(*) FROM dataset_definition").fetchone()[0]
    assert after < before
    assert saved == 1  # only the one of 'hr' is left
