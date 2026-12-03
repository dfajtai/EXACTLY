"""Readable row names (label columns) and searched columns."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

import pytest

from exactly.domain.definition import (
    ColumnDef,
    ColumnRole,
    ColumnType,
    Definition,
    TableDef,
    definition_from_dict,
    definition_to_dict,
)
from exactly.domain.filters import Condition, Filter, Op
from exactly.domain.labels import display_name, label_text, row_labels
from exactly.domain.models import ChangeKind, Table
from exactly.errors import InputError
from exactly.gui.changes import build_model, select_rows
from exactly.gui.editor import ColumnRow, DefinitionEditor
from exactly.infrastructure.reporting import format_text
from exactly.services.compare import compare_snapshots
from exactly.services.project import save_table_definition
from exactly.services.search import search_snapshot
from exactly.services.series import collect_series
from exactly.services.snapshot import take_snapshot

Make = Callable[..., Path]
HEADER = ["Id", "Name", "Dept", "Note", "Pay"]


def _table(label: tuple[str, ...] = ("Name", "Dept"), note_searched: bool = False) -> TableDef:
    return TableDef(
        "d",
        (
            ColumnDef("Id", ColumnType.TEXT, ColumnRole.KEY),
            ColumnDef("Name", ColumnType.TEXT),
            ColumnDef("Dept", ColumnType.TEXT),
            ColumnDef("Note", ColumnType.TEXT, searchable=note_searched),
            ColumnDef("Pay", ColumnType.INTEGER),
        ),
        label_columns=label,
    )


@pytest.fixture
def project(make_workbook: Make, tmp_path: Path) -> Path:
    versions = [
        [["E1", "Anna", "IT", "likes anna", 10], ["E2", "Bela", "HR", "", 20]],
        [["E1", "Anna", "IT", "likes anna", 15], ["E3", "Cili", "IT", "", 30]],
    ]
    path = tmp_path / "p.exactly"
    for number, rows in enumerate(versions, start=1):
        book = make_workbook(tmp_path / f"v{number}.xlsx", [HEADER, *rows])
        take_snapshot(path, book, ["Id"], dataset="d")
    save_table_definition(path, "d", _table())
    return path


def test_definition_round_trip_keeps_label_and_searchable() -> None:
    table = _table()
    data = definition_to_dict(Definition("d", (table,)))
    again = definition_from_dict(data).tables[0]
    assert again.label_columns == ("Name", "Dept")
    assert again.unsearchable_columns == ("Note",)
    plain = definition_to_dict(Definition("d", (_table(()),)))
    assert "label" not in plain["tables"][0]  # type: ignore[index]


def test_label_must_name_stored_columns() -> None:
    data = definition_to_dict(Definition("d", (_table(),)))
    data["tables"][0]["label"] = ["Nope"]  # type: ignore[index]
    with pytest.raises(InputError, match="unknown column"):
        definition_from_dict(data)
    data["tables"][0]["label"] = ["Name", "Name"]  # type: ignore[index]
    with pytest.raises(InputError, match="twice"):
        definition_from_dict(data)


def test_label_text_skips_empty_values() -> None:
    assert label_text(["A", "B"], ["x", None], ["A", "B"]) == "x"
    assert label_text(["A", "B"], ["x", "y"], ["B", "A"]) == "y · x"
    assert display_name("Id=1", "x") == "x (Id=1)" and display_name("Id=1", "") == "Id=1"


def test_row_labels_by_key() -> None:
    table = Table(("Id", "Name"), (("1", "Anna"), ("2", None)))
    assert row_labels(table, ["Id"], ["Name"]) == {("1",): "Anna"}
    assert row_labels(table, ["Id"], ["Name"], {("9",)}) == {}


def test_compare_names_changed_rows(project: Path) -> None:
    _name, result = compare_snapshots(project, "d", 1, 2)
    assert result.labels[("E3",)] == "Cili · IT"  # added
    assert result.labels[("E2",)] == "Bela · HR"  # removed: from the older version
    assert result.labels[("E1",)] == "Anna · IT"  # modified
    assert result.unsearchable_columns == ("Note",)
    model = build_model(result)
    names = {row.kind: row.name for row in model.rows}
    assert names[ChangeKind.ADDED] == 'Cili · IT (Id="E3")'
    assert "Anna · IT" in [r.label for r in model.rows]
    text = format_text(result, "1", "2")
    assert "(Anna · IT)" in text and "(Cili · IT)" in text


def test_changes_search_can_be_limited_to_a_column(project: Path) -> None:
    _name, result = compare_snapshots(project, "d", 1, 2)
    model = build_model(result)
    kinds = set(ChangeKind)
    by_label, _ = select_rows(model, kinds, "anna")
    assert [r.label for r in by_label] == ["Anna · IT"]  # the name of the row is searched
    in_pay, _ = select_rows(model, kinds, "15", column="Pay")
    assert [r.label for r in in_pay] == ["Anna · IT"]
    none, total = select_rows(model, kinds, "anna", column="Pay")
    assert not none and total == 0
    assert "Pay" in model.searchable_columns


def test_search_text_skips_unsearched_columns(project: Path) -> None:
    default = search_snapshot(project, "d", 1, None, text="anna")
    assert [r[0] for r in default.rows] == ["E1"]  # found in Name; Note is not searched
    assert "Note" not in default.text_columns
    only_note = search_snapshot(project, "d", 1, None, text="likes", column="Note")
    assert [r[0] for r in only_note.rows] == ["E1"] and only_note.text_columns == ("Note",)
    assert search_snapshot(project, "d", 1, None, text="likes").total == 0
    assert search_snapshot(project, "d", 1, None, text="").total == 2  # no text: all rows
    with pytest.raises(InputError, match="no column"):
        search_snapshot(project, "d", 1, None, text="x", column="Nope")


def test_search_text_combines_with_a_filter(project: Path) -> None:
    where = Filter((Condition("Dept", Op.EQUALS, ("IT",)),), ())
    found = search_snapshot(project, "d", 2, where, text="c")
    assert [r[0] for r in found.rows] == ["E3"]


def test_series_carry_labels(project: Path) -> None:
    data = collect_series(project, "d", "Pay")
    names = {s.key: s.name for s in data.series}
    assert names["E1"] == "Anna · IT (E1)"
    assert names["E2"] == "Bela · HR (E2)"  # left in version 2: named from version 1


def test_editor_label_and_searchable() -> None:
    editor = DefinitionEditor()
    editor.columns = [
        ColumnRow(name, ColumnType.TEXT, ColumnRole.DATA, "", "") for name in ("Id", "Name", "Dept")
    ]
    editor.set_in_label(2, True)
    editor.set_in_label(1, True)
    editor.set_searchable(0, False)
    table = editor.table_definition()
    assert table.label_columns == ("Dept", "Name") and table.unsearchable_columns == ("Id",)
    editor.set_role(2, ColumnRole.EXCLUDE)  # an excluded column cannot name a row
    assert editor.label_columns == ["Name"]
    with pytest.raises(InputError):
        editor.set_in_label(2, True)
