"""The catalog tab's logic."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

import pytest

from exactly.domain.definition import ColumnDef, ColumnRole, ColumnType, TableDef
from exactly.errors import InputError
from exactly.gui.catalog import CatalogView
from exactly.gui.project import ProjectView

Make = Callable[..., Path]


@pytest.fixture
def table() -> TableDef:
    return TableDef(
        id="people",
        columns=(
            ColumnDef("Id", ColumnType.TEXT, ColumnRole.KEY),
            ColumnDef("Name", ColumnType.TEXT, ColumnRole.DATA),
        ),
    )


def test_missing_catalog_is_an_empty_list(tmp_path: Path) -> None:
    assert CatalogView(tmp_path / "none.db").rows() == []


def test_add_update_report_toggle_remove(
    make_workbook: Make, tmp_path: Path, table: TableDef
) -> None:
    source = make_workbook(tmp_path / "people.xlsx", [["Id", "Name"], ["1", "x"]])
    project = tmp_path / "people.exactly"
    view = CatalogView(tmp_path / "catalog.db")

    entry = view.add_workbook(source, project, table)

    assert (tmp_path / "people.definition.json").is_file()
    assert [(e.name, state) for e, state in view.rows()] == [("people.xlsx", "new")]

    first = view.update()
    assert [r.status for r in first] == ["updated"]
    assert [state for _, state in view.rows()] == ["unchanged"]

    make_workbook(source, [["Id", "Name"], ["1", "x"], ["2", "y"]])
    second = view.update((entry.id,))
    assert [r.status for r in second] == ["updated"]

    reports = view.reports(tmp_path / "reports")
    assert reports[0].output is not None and Path(reports[0].output).is_file()

    shown = ProjectView()
    shown.open_project(project)
    assert [i.seq for i in shown.snapshots()] == [1, 2]

    view.set_enabled(entry.id, False)
    view.set_note(entry.id, "monthly")
    row, state = view.rows()[0]
    assert (row.enabled, row.note, state) == (False, "monthly", "disabled")

    view.remove(entry.id)
    assert view.rows() == []


def test_the_same_workbook_cannot_be_added_twice(
    make_workbook: Make, tmp_path: Path, table: TableDef
) -> None:
    source = make_workbook(tmp_path / "people.xlsx", [["Id", "Name"], ["1", "x"]])
    view = CatalogView(tmp_path / "catalog.db")
    view.add_workbook(source, tmp_path / "p.exactly", table)

    with pytest.raises(InputError):
        view.add_workbook(source, tmp_path / "p.exactly", table)
