"""Saving a definition in the project without a new snapshot."""

from __future__ import annotations

import sqlite3
from dataclasses import replace
from pathlib import Path
from typing import Callable

import pytest

from exactly.domain.definition import ColumnDef, ColumnRole, ColumnType, TableDef
from exactly.errors import InputError
from exactly.infrastructure.definition_io import definition_from_json
from exactly.infrastructure.storage import SnapshotStore
from exactly.services.project import save_table_definition, stored_table_definition
from exactly.services.snapshot import take_snapshot

Make = Callable[..., Path]


def _table() -> TableDef:
    return TableDef(
        "people",
        (
            ColumnDef("Id", ColumnType.TEXT, ColumnRole.KEY),
            ColumnDef("Name", ColumnType.TEXT, ColumnRole.DATA),
        ),
    )


@pytest.fixture
def project(make_workbook: Make, tmp_path: Path) -> Path:
    book = make_workbook(tmp_path / "people.xlsx", [["Id", "Name"], ["1", "x"]])
    path = tmp_path / "p.exactly"
    take_snapshot(path, book, (), dataset="people", definition=_table())
    return path


def test_saved_definition_is_used_next_and_old_snapshots_keep_theirs(project: Path) -> None:
    changed = replace(
        _table(),
        columns=(
            ColumnDef("Id", ColumnType.TEXT, ColumnRole.KEY),
            ColumnDef("Name", ColumnType.TEXT, ColumnRole.IGNORE),
        ),
    )

    save_table_definition(project, "people", changed)

    stored = stored_table_definition(project, "people")
    assert stored is not None and stored.ignored_columns == ("Name",)
    with SnapshotStore(project) as store:
        assert len(store.list_snapshots("people")) == 1  # no snapshot was made
        first = store.definition_json("people", 1)
    assert first is not None
    assert definition_from_json(first).tables[0].ignored_columns == ()


def test_a_newer_snapshot_overrides_the_saved_definition(
    make_workbook: Make, tmp_path: Path, project: Path
) -> None:
    ignoring = replace(
        _table(),
        columns=(
            ColumnDef("Id", ColumnType.TEXT, ColumnRole.KEY),
            ColumnDef("Name", ColumnType.TEXT, ColumnRole.IGNORE),
        ),
    )
    save_table_definition(project, "people", ignoring)
    book = make_workbook(tmp_path / "two.xlsx", [["Id", "Name"], ["1", "x"], ["2", "y"]])

    take_snapshot(project, book, (), dataset="people", definition=_table())

    stored = stored_table_definition(project, "people")
    assert stored is not None and stored.ignored_columns == ()


def test_unknown_dataset_and_missing_project(project: Path, tmp_path: Path) -> None:
    with pytest.raises(InputError):
        save_table_definition(project, "nope", _table())
    with pytest.raises(InputError, match="does not exist"):
        save_table_definition(tmp_path / "none.exactly", "people", _table())


def test_a_project_without_the_table_still_reads_and_is_extended_on_write(project: Path) -> None:
    conn = sqlite3.connect(project)
    conn.execute("DROP TABLE dataset_definition")
    conn.commit()
    conn.close()

    assert stored_table_definition(project, "people") is not None  # read-only fallback
    save_table_definition(project, "people", _table())  # a write adds the table again
    with SnapshotStore(project) as store:
        assert store.current_definition("people") is not None


def test_a_snapshot_can_be_renamed(project: Path) -> None:
    from exactly.services.project import rename_snapshot

    rename_snapshot(project, "people", 1, "  January close  ")
    with SnapshotStore(project) as store:
        assert store.get_snapshot("people", 1).label == "January close"
    rename_snapshot(project, "people", 1, "")
    with SnapshotStore(project) as store:
        assert store.get_snapshot("people", 1).label is None
    with pytest.raises(InputError):
        rename_snapshot(project, "people", 9, "x")
