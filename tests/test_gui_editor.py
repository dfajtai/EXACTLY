"""The GUI logic that does not need a display."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

import pytest

from exactly.domain.definition import ColumnRole, ColumnType
from exactly.errors import InputError
from exactly.gui.editor import PREVIEW_ROWS, DefinitionEditor
from exactly.gui.project import ProjectView
from exactly.infrastructure.definition_io import load_definition

Make = Callable[..., Path]

ROWS = [
    ["noise", None],
    ["Id", "Amount"],
    ["8000000001", 10],
    ["8000000002", 20],
    ["8000000003", "n/a"],
]


@pytest.fixture
def book(make_workbook: Make, tmp_path: Path) -> Path:
    return make_workbook(tmp_path / "pay.xlsx", ROWS, sheet="Pay")


def test_open_workbook_suggests_a_definition(book: Path) -> None:
    editor = DefinitionEditor()
    editor.open_workbook(book)

    assert editor.sheets == ["Pay"]
    assert editor.table_id == "pay"
    assert [c.name for c in editor.columns] == ["noise", "Id", "Amount"][: len(editor.columns)]


def test_layout_change_keeps_choices_and_reports_bad_input(book: Path) -> None:
    editor = DefinitionEditor()
    editor.open_workbook(book)
    editor.set_layout("Pay", "2", "")
    assert [c.name for c in editor.columns] == ["Id", "Amount"]

    editor.set_role(0, ColumnRole.KEY)
    editor.set_type(0, ColumnType.TEXT)
    editor.set_layout("Pay", "2", "A2:B")  # reload with a range
    assert editor.range_text == "A2:B"
    assert (editor.columns[0].role, editor.columns[0].type) == (ColumnRole.KEY, ColumnType.TEXT)

    with pytest.raises(InputError, match="header row"):
        editor.set_layout("Pay", "x", "")
    with pytest.raises(InputError):
        editor.set_layout("Pay", "", "not a range")


def test_problems_and_preview(book: Path) -> None:
    editor = DefinitionEditor()
    editor.open_workbook(book)
    editor.set_layout("Pay", "2", "")
    editor.set_type(1, ColumnType.INTEGER)

    assert [(p.column, p.count) for p in editor.problems()] == [("Amount", 1)]
    columns, rows = editor.preview()
    assert columns == ("Id", "Amount") and len(rows) == 3 <= PREVIEW_ROWS


def test_save_and_load_definition_round_trip(book: Path, tmp_path: Path) -> None:
    editor = DefinitionEditor()
    editor.open_workbook(book)
    editor.set_layout("Pay", "2", "")
    editor.set_role(0, ColumnRole.KEY)
    editor.set_role(1, ColumnRole.IGNORE)
    saved = tmp_path / "d.json"
    editor.save_definition_file(saved)
    assert load_definition(saved).table(None).key_columns == ("Id",)

    other = DefinitionEditor()
    other.open_workbook(book)
    other.load_definition_file(saved)
    assert other.header_row == 2
    assert [(c.role) for c in other.columns] == [ColumnRole.KEY, ColumnRole.IGNORE]


def test_snapshot_needs_a_key_and_then_works(book: Path, tmp_path: Path) -> None:
    editor = DefinitionEditor()
    with pytest.raises(InputError, match="Open a workbook"):
        editor.take_snapshot(tmp_path / "p.exactly")
    editor.open_workbook(book)
    editor.set_layout("Pay", "2", "")
    with pytest.raises(InputError, match="role 'key'"):
        editor.take_snapshot(tmp_path / "p.exactly")

    editor.set_role(0, ColumnRole.KEY)
    editor.set_type(0, ColumnType.TEXT)
    project = tmp_path / "p.exactly"
    info = editor.take_snapshot(project, "first")

    assert (info.dataset, info.seq, info.row_count, info.label) == ("pay", 1, 3, "first")

    view = ProjectView()
    with pytest.raises(InputError, match="Open a project"):
        view.report_html("pay", 1, 2)
    view.open_project(project)
    assert [(s.dataset, s.seq) for s in view.snapshots()] == [("pay", 1)]
    exported = tmp_path / "out.json"
    view.export_definition("pay", 1, exported)
    assert load_definition(exported).table(None).key_columns == ("Id",)


def test_project_report_compares_two_snapshots(make_workbook: Make, tmp_path: Path) -> None:
    editor = DefinitionEditor()
    project = tmp_path / "p.exactly"
    for amount in (10, 99):
        book = make_workbook(tmp_path / "pay.xlsx", [["Id", "Amount"], [1, amount]])
        editor.open_workbook(book)
        editor.set_role(0, ColumnRole.KEY)
        editor.take_snapshot(project)

    view = ProjectView()
    view.open_project(project)
    html = view.report_html("pay", 1, 2)

    assert "<html" in html and "99" in html
