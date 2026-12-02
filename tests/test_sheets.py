"""Several worksheets in one workbook: as versions of one table, or as separate tables."""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook

from exactly.domain.definition import ColumnDef, ColumnRole, ColumnType, TableDef
from exactly.gui.workflow import Status, add_versions, plan_sheet_versions, summarize
from exactly.infrastructure.excel import list_sheets
from exactly.services.sheets import order_sheets, sheet_date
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


def test_a_tracked_sheets_workbook_stores_only_the_new_sheets(tmp_path: Path) -> None:
    from exactly.gui.catalog import ProjectIndex
    from exactly.services.sheets import dataset_mode, new_sheets

    header = ["Id", "Pay"]
    sheets: dict[str, list[list[object]]] = {
        "2024-01": [header, ["1", 100]],
        "2024-02": [header, ["1", 110]],
    }
    path = book(tmp_path / "year.xlsx", sheets)
    project = tmp_path / "p.exactly"
    add_versions(project, table(), "pay", plan_sheet_versions(path, list_sheets(path)))
    assert dataset_mode(project, "pay") == "sheets"

    index = ProjectIndex(tmp_path / "c.db")
    entry = index.track(project, path, "pay", "sheets")
    assert entry is not None and entry.mode == "sheets"
    assert [e.mode for e, _state in index.tracked(str(project.resolve()))] == ["sheets"]
    assert len(snapshot_log(project)[0].snapshots) == 2  # nothing new yet

    sheets["2024-03"] = [header, ["1", 120]]  # the next month's tab appears
    book(path, sheets)
    assert new_sheets(project, "pay", path) == ["2024-03"]
    dry = index.update()  # the whole catalog; the file changed
    assert [r.status for r in dry] == ["updated"]
    assert "2024-03" in dry[0].message
    log = snapshot_log(project)[0]
    assert [s.source.sheet for s in log.snapshots] == ["2024-01", "2024-02", "2024-03"]
    assert [r.status for r in index.update()] == ["unchanged"]


def test_dataset_mode_is_file_for_ordinary_datasets(tmp_path: Path) -> None:
    from exactly.services.sheets import dataset_mode

    first = book(tmp_path / "a.xlsx", {"S": [["Id", "Pay"], ["1", 1]]})
    second = book(tmp_path / "b.xlsx", {"S": [["Id", "Pay"], ["1", 2]]})
    project = tmp_path / "p.exactly"
    for path in (first, second):
        take_snapshot(project, path, ["Id"], dataset="d")
    assert dataset_mode(project, "d") == "file"
    assert dataset_mode(project, "missing") == "file"


def test_sheets_of_a_tracked_workbook_and_the_ones_left_to_track(tmp_path: Path) -> None:
    from exactly.gui.catalog import ProjectIndex

    path = book(
        tmp_path / "co.xlsx",
        {"Staff": [["Id", "Pay"], ["1", 1]], "Orders": [["Id", "Pay"], ["9", 5]], "Misc": [["Id"]]},
    )
    project = tmp_path / "p.exactly"
    add_versions(project, table("Staff"), "co / Staff", plan_sheet_versions(path, ["Staff"]))
    index = ProjectIndex(tmp_path / "c.db")
    entry = index.track(project, path, "co / Staff")
    assert entry is not None
    assert index.sheet_of(entry) == "Staff"
    assert index.untracked_sheets(entry) == ["Orders", "Misc"]

    add_versions(project, table("Orders"), "co / Orders", plan_sheet_versions(path, ["Orders"]))
    other = index.track(project, path, "co / Orders")
    assert other is not None and index.sheet_of(other) == "Orders"
    assert index.untracked_sheets(entry) == ["Misc"]


def test_a_new_project_is_empty_but_usable(tmp_path: Path) -> None:
    import pytest

    from exactly.errors import InputError
    from exactly.gui.project import ProjectView
    from exactly.services.project import create_project
    from exactly.services.projects import list_projects, register_project

    path = tmp_path / "new.exactly"
    create_project(path)
    assert path.is_file()
    with pytest.raises(InputError, match="exists already"):
        create_project(path)  # never overwritten
    with pytest.raises(InputError, match="no snapshots"):
        snapshot_log(path)  # the command line still says so
    assert snapshot_log(path, allow_empty=True) == []

    view = ProjectView()
    view.open_project(path)
    assert view.datasets() == [] and view.snapshots() == []

    register_project(tmp_path / "c.db", path)
    summary = list_projects(tmp_path / "c.db")[0]
    assert (summary.status, summary.versions, summary.datasets) == ("ok", 0, ())

    # the first versions can be added to it afterwards
    book_path = book(tmp_path / "w.xlsx", {"S": [["Id", "Pay"], ["1", 1]]})
    add_versions(path, table(), "d", plan_sheet_versions(book_path, ["S"]))
    assert [log.name for log in snapshot_log(path)] == ["d"]


def test_dataset_names_and_suggestions_from_file_names() -> None:
    from exactly.gui.workflow import dataset_name_for, suggest_dataset

    assert dataset_name_for(Path("hr_2024-01.xlsx")) == "hr"
    assert dataset_name_for(Path("Orders 2024.03.15.xlsx")) == "Orders"
    assert dataset_name_for(Path("sales_20240115.xlsx")) == "sales"
    assert dataset_name_for(Path("report.xlsx")) == "report"
    assert dataset_name_for(Path("2024-01.xlsx")) == "2024-01"

    latest = {"hr": "hr_2024-02.xlsx", "stock": "stock_final.xlsx"}
    assert suggest_dataset(Path("hr_2024-03.xlsx"), latest) == "hr"
    assert suggest_dataset(Path("orders_2024-01.xlsx"), latest) is None  # another table
    assert suggest_dataset(Path("stock.xlsx"), {"stock": "x.xlsx"}) == "stock"  # by name
    assert suggest_dataset(Path("ab.xlsx"), {"ac": "ac_1.xlsx"}) is None  # too short to tell


def test_stopping_the_tracking_leaves_the_versions_alone(tmp_path: Path) -> None:
    from exactly.gui.catalog import ProjectIndex

    path = book(tmp_path / "w.xlsx", {"S": [["Id", "Pay"], ["1", 1]]})
    project = tmp_path / "p.exactly"
    add_versions(project, table(), "d", plan_sheet_versions(path, ["S"]))
    index = ProjectIndex(tmp_path / "c.db")
    entry = index.track(project, path, "d")
    assert entry is not None
    assert index.current(str(project.resolve()), "d") is not None

    index.untrack(entry.id)

    assert index.current(str(project.resolve()), "d") is None
    assert path.is_file()
    assert [len(log.snapshots) for log in snapshot_log(project)] == [1]
    # and it can be set again afterwards
    assert index.track(project, path, "d") is not None
