"""Adding several versions at once: ordering, labels and storing."""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from typing import Callable

import pytest

from exactly.domain.definition import ColumnDef, ColumnRole, ColumnType, TableDef
from exactly.errors import InputError
from exactly.gui.project import ProjectView
from exactly.gui.workflow import (
    Status,
    add_versions,
    plan_versions,
    sort_by_date,
    summarize,
    with_label,
)

Make = Callable[..., Path]


def _book(make: Make, path: Path, rows: list[list[object]], when: datetime) -> Path:
    make(path, [["Id", "Name"], *rows])
    stamp = when.timestamp()
    os.utime(path, (stamp, stamp))
    return path


@pytest.fixture
def table() -> TableDef:
    return TableDef(
        id="people",
        columns=(
            ColumnDef("Id", ColumnType.TEXT, ColumnRole.KEY),
            ColumnDef("Name", ColumnType.TEXT, ColumnRole.DATA),
        ),
    )


def test_versions_are_ordered_by_date_and_labelled_with_it(
    make_workbook: Make, tmp_path: Path
) -> None:
    newer = _book(make_workbook, tmp_path / "a.xlsx", [["1", "x"]], datetime(2024, 3, 5, 9, 0))
    older = _book(make_workbook, tmp_path / "b.xlsx", [["1", "y"]], datetime(2024, 1, 2, 9, 0))

    versions = plan_versions([newer, older])

    assert [v.path for v in versions] == [older, newer]
    assert [v.label for v in versions] == ["2024-01-02", "2024-03-05"]


def test_same_day_labels_get_the_time(make_workbook: Make, tmp_path: Path) -> None:
    first = _book(make_workbook, tmp_path / "a.xlsx", [["1", "x"]], datetime(2024, 1, 2, 9, 0))
    second = _book(make_workbook, tmp_path / "b.xlsx", [["1", "y"]], datetime(2024, 1, 2, 15, 30))

    labels = [v.label for v in plan_versions([second, first])]

    assert labels == ["2024-01-02 09:00", "2024-01-02 15:30"]


def test_missing_file_is_an_input_error(tmp_path: Path) -> None:
    with pytest.raises(InputError, match="Cannot read"):
        plan_versions([tmp_path / "nope.xlsx"])


def test_relabel_and_sort(make_workbook: Make, tmp_path: Path) -> None:
    a = _book(make_workbook, tmp_path / "a.xlsx", [["1", "x"]], datetime(2024, 1, 1))
    b = _book(make_workbook, tmp_path / "b.xlsx", [["1", "y"]], datetime(2024, 2, 1))
    versions = plan_versions([a, b])

    renamed = with_label(versions[1], "  final  ")

    assert renamed.label == "final"
    assert [v.path for v in sort_by_date([renamed, versions[0]])] == [a, b]


def test_add_versions_stores_in_order_and_skips_duplicates(
    make_workbook: Make, tmp_path: Path, table: TableDef
) -> None:
    one = _book(make_workbook, tmp_path / "one.xlsx", [["1", "x"]], datetime(2024, 1, 1))
    two = _book(
        make_workbook, tmp_path / "two.xlsx", [["1", "x"], ["2", "y"]], datetime(2024, 2, 1)
    )
    same = _book(
        make_workbook, tmp_path / "same.xlsx", [["1", "x"], ["2", "y"]], datetime(2024, 3, 1)
    )
    project = tmp_path / "p.exactly"
    seen: list[int] = []

    results = add_versions(
        project,
        table,
        "people",
        plan_versions([same, two, one]),
        progress=lambda index, total, version: seen.append(index),
    )

    assert [r.status for r in results] == [Status.STORED, Status.STORED, Status.UNCHANGED]
    assert seen == [0, 1, 2]
    assert "2 stored, 1 unchanged, 0 failed" in summarize(results)
    view = ProjectView()
    view.open_project(project)
    assert [(i.seq, i.label) for i in view.snapshots()] == [(1, "2024-01-01"), (2, "2024-02-01")]


def test_one_bad_file_does_not_stop_the_others(
    make_workbook: Make, tmp_path: Path, table: TableDef
) -> None:
    good = _book(make_workbook, tmp_path / "good.xlsx", [["1", "x"]], datetime(2024, 1, 1))
    bad = tmp_path / "bad.xlsx"
    bad.write_text("not a workbook")
    os.utime(bad, (datetime(2024, 2, 1).timestamp(),) * 2)
    later = _book(make_workbook, tmp_path / "later.xlsx", [["1", "z"]], datetime(2024, 3, 1))

    results = add_versions(
        tmp_path / "p.exactly", table, "people", plan_versions([good, bad, later])
    )

    assert [r.status for r in results] == [Status.STORED, Status.FAILED, Status.STORED]


def test_project_view_reports_changes_and_the_stored_definition(
    make_workbook: Make, tmp_path: Path, table: TableDef
) -> None:
    one = _book(
        make_workbook, tmp_path / "one.xlsx", [["1", "x"], ["2", "y"]], datetime(2024, 1, 1)
    )
    two = _book(
        make_workbook, tmp_path / "two.xlsx", [["1", "X"], ["3", "z"]], datetime(2024, 2, 1)
    )
    project = tmp_path / "p.exactly"
    add_versions(project, table, "people", plan_versions([one, two]))
    view = ProjectView()
    view.open_project(project)

    first_summary, first_text = view.changes("people", None, 1)
    summary, text = view.changes("people", 1, 2)

    assert view.datasets() == ["people"]
    assert "nothing to compare" in first_summary and first_text == ""
    assert summary == "1 added, 1 removed, 1 modified rows, 0 unchanged"
    assert "Comparing people #1 -> people #2" in text
    stored = view.stored_definition("people")
    assert stored is not None and stored.key_columns == ("Id",)


def test_labels_can_always_carry_the_time(make_workbook: Make, tmp_path: Path) -> None:
    book = _book(make_workbook, tmp_path / "a.xlsx", [["1", "x"]], datetime(2024, 1, 2, 9, 5))

    assert [v.label for v in plan_versions([book], with_time=True)] == ["2024-01-02 09:05"]
