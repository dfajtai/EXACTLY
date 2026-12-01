"""The catalog as an index of projects."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Callable

from exactly.gui.catalog import ProjectIndex
from exactly.infrastructure.catalog import CatalogStore
from exactly.services.snapshot import take_snapshot

Make = Callable[..., Path]


def _project(make: Make, tmp: Path, name: str, rows: int = 1) -> Path:
    book = make(tmp / f"{name}.xlsx", [["Id", "V"], *[[str(i), "x"] for i in range(rows)]])
    project = tmp / f"{name}.exactly"
    take_snapshot(project, book, ["Id"])
    return project


def test_no_catalog_means_an_empty_list(tmp_path: Path) -> None:
    assert ProjectIndex(tmp_path / "none.db").summaries() == []


def test_register_lists_the_project_with_its_contents(make_workbook: Make, tmp_path: Path) -> None:
    project = _project(make_workbook, tmp_path, "hr", rows=3)
    index = ProjectIndex(tmp_path / "catalog.db")

    index.register(project)
    index.register(project)  # again: still one line

    (row,) = index.summaries()
    assert (row.status, row.datasets, row.versions) == ("ok", ("hr",), 1)
    assert Path(row.record.path) == project.resolve()
    assert row.latest is not None


def test_missing_and_unreadable_projects_do_not_break_the_list(
    make_workbook: Make, tmp_path: Path
) -> None:
    gone = _project(make_workbook, tmp_path, "gone")
    junk = tmp_path / "junk.exactly"
    junk.write_text("not a database")
    index = ProjectIndex(tmp_path / "catalog.db")
    index.register(gone)
    index.register(junk)
    gone.unlink()

    states = {Path(r.record.path).name: r.status for r in index.summaries()}

    assert states == {"gone.exactly": "missing", "junk.exactly": "unreadable"}


def test_add_folder_note_and_forget(make_workbook: Make, tmp_path: Path) -> None:
    folder = tmp_path / "deep" / "er"
    folder.mkdir(parents=True)
    _project(make_workbook, folder, "a")
    _project(make_workbook, folder, "b")
    index = ProjectIndex(tmp_path / "catalog.db")

    assert index.add_folder(tmp_path) == 2
    first = index.summaries()[0].record.path
    index.set_note(first, "yearly")
    assert [r.record.note for r in index.summaries() if r.record.path == first] == ["yearly"]
    index.forget(first)

    assert len(index.summaries()) == 1


def test_a_version_1_catalog_is_upgraded(tmp_path: Path) -> None:
    path = tmp_path / "old.db"
    with CatalogStore(path, create=True):
        pass
    conn = sqlite3.connect(path)
    conn.execute("DROP TABLE project")
    conn.execute("UPDATE schema_version SET version = 1")
    conn.commit()
    conn.close()

    index = ProjectIndex(path)
    index.register(tmp_path / "p.exactly")

    assert len(index.summaries()) == 1


def test_tracking_a_workbook_starts_in_sync_and_follows_changes(
    make_workbook: Make, tmp_path: Path
) -> None:
    from exactly.domain.definition import ColumnDef, ColumnRole, ColumnType, TableDef
    from exactly.gui.workflow import add_versions, plan_versions

    book = make_workbook(tmp_path / "people.xlsx", [["Id", "Name"], ["1", "x"]])
    table = TableDef(
        "people",
        (
            ColumnDef("Id", ColumnType.TEXT, ColumnRole.KEY),
            ColumnDef("Name", ColumnType.TEXT, ColumnRole.DATA),
        ),
    )
    project = tmp_path / "people.exactly"
    add_versions(project, table, "people", plan_versions([book]))
    index = ProjectIndex(tmp_path / "catalog.db")
    index.register(project)

    entry = index.track(project, book, "people")

    assert entry is not None
    assert index.track(project, book, "people") is None  # already tracked
    ((tracked, state),) = index.tracked(str(project.resolve()))
    assert (tracked.last_snapshot, state) == (1, "unchanged")

    make_workbook(book, [["Id", "Name"], ["1", "x"], ["2", "y"]])
    results = index.update()
    assert [r.status for r in results] == ["updated"]
    assert index.summaries()[0].versions == 2
