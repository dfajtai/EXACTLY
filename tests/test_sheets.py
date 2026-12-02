"""Several worksheets in one workbook: as versions of one table, or as separate tables."""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook

from exactly.domain.definition import ColumnDef, ColumnRole, ColumnType, TableDef
from exactly.gui.workflow import (
    Status,
    add_versions,
    order_sheets,
    plan_sheet_versions,
    sheet_date,
    summarize,
)
from exactly.infrastructure.excel import list_sheets
from exactly.services.snapshot import snapshot_log, take_snapshot


def book(path: Path, sheets: dict[str, list[list[object]]]) -> Path:
    workbook = Workbook()
    workbook.remove(workbook.active)
    for name, rows in sheets.items():
        worksheet = workbook.create_sheet(name)
        for row in rows:
            worksheet.append(row)
    workbook.save(path)
    return path


def table(sheet: str | None = None) -> TableDef:
    return TableDef(
        "t",
        (
            ColumnDef("Id", ColumnType.TEXT, ColumnRole.KEY),
            ColumnDef("Pay", ColumnType.INTEGER, ColumnRole.DATA),
        ),
        sheet=sheet,
    )


def test_sheet_names_that_are_dates_are_ordered() -> None:
    assert sheet_date("2024-03") is not None and sheet_date("Mar 2024") is not None
    assert sheet_date("Summary") is None
    assert order_sheets(["2024-03", "2024-01", "2024-02"]) == ["2024-01", "2024-02", "2024-03"]
    assert order_sheets(["Summary", "2024-01"]) == ["Summary", "2024-01"]  # not all dates


def test_sheets_become_versions_of_one_dataset(tmp_path: Path) -> None:
    path = book(
        tmp_path / "year.xlsx",
        {
            "2024-02": [["Id", "Pay"], ["1", 110], ["2", 200]],
            "2024-01": [["Id", "Pay"], ["1", 100], ["2", 200]],
        },
    )
    versions = plan_sheet_versions(path, list_sheets(path))
    assert [v.label for v in versions] == ["2024-01", "2024-02"]  # oldest first

    project = tmp_path / "p.exactly"
    results = add_versions(project, table(), "pay", versions)
    assert [r.status for r in results] == [Status.STORED, Status.STORED]
    log = snapshot_log(project)[0]
    assert [s.source.sheet for s in log.snapshots] == ["2024-01", "2024-02"]
    assert [s.label for s in log.snapshots] == ["2024-01", "2024-02"]
    assert "year.xlsx › 2024-01: stored" in summarize(results)


def test_a_sheet_with_the_same_data_is_skipped(tmp_path: Path) -> None:
    rows = [["Id", "Pay"], ["1", 100]]
    path = book(tmp_path / "w.xlsx", {"Jan": rows, "Feb": rows})
    results = add_versions(
        tmp_path / "p.exactly", table(), "pay", plan_sheet_versions(path, ["Jan", "Feb"])
    )
    assert [r.status for r in results] == [Status.STORED, Status.UNCHANGED]


def test_each_sheet_can_be_its_own_dataset(tmp_path: Path) -> None:
    first = book(
        tmp_path / "a.xlsx",
        {"Staff": [["Id", "Pay"], ["1", 1]], "Orders": [["Id", "Pay"], ["9", 5]]},
    )
    second = book(
        tmp_path / "b.xlsx",
        {"Staff": [["Id", "Pay"], ["1", 2]], "Orders": [["Id", "Pay"], ["9", 5], ["8", 7]]},
    )
    project = tmp_path / "p.exactly"
    for sheet in ("Staff", "Orders"):
        versions = [
            v for v in plan_sheet_versions(first, [sheet]) + plan_sheet_versions(second, [sheet])
        ]
        versions = [type(v)(v.path, v.modified, v.label, None) for v in versions]  # file mode
        add_versions(project, table(sheet), f"co / {sheet}", versions)
    logs = {log.name: log for log in snapshot_log(project)}
    assert set(logs) == {"co / Staff", "co / Orders"}
    assert [s.source.sheet for s in logs["co / Orders"].snapshots] == ["Orders", "Orders"]
    assert [s.row_count for s in logs["co / Orders"].snapshots] == [1, 2]


def test_the_sheet_is_recorded_even_when_none_was_chosen(tmp_path: Path) -> None:
    path = book(tmp_path / "x.xlsx", {"Only": [["Id", "Pay"], ["1", 1]]})
    info = take_snapshot(tmp_path / "p.exactly", path, ["Id"])
    assert info.source.sheet == "Only"
