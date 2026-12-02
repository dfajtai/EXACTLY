"""Finding the columns that hold formulas."""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook

from exactly.domain.definition import CellRange
from exactly.infrastructure.excel import read_workbook


def book(path: Path) -> Path:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Data"
    sheet.append(["Id", "Qty", "Price", "Total", "Note"])
    sheet.append(["a", 2, 5, "=B2*C2", "typed"])
    sheet.append(["b", 3, 5, "=B3*C3", "typed"])
    other = workbook.create_sheet("Other")
    other.append(["Id", "Calc"])
    other.append(["x", "=1+1"])
    workbook.save(path)
    return path


def test_only_columns_with_formulas_are_found(tmp_path: Path) -> None:
    table, _ = read_workbook(book(tmp_path / "w.xlsx"), detect_formulas=True)
    assert table.formula_columns == ("Total",)
    assert table.columns == ("Id", "Qty", "Price", "Total", "Note")


def test_detection_is_off_unless_asked(tmp_path: Path) -> None:
    table, _ = read_workbook(book(tmp_path / "w.xlsx"))
    assert table.formula_columns == ()


def test_the_sheet_is_the_one_that_was_read(tmp_path: Path) -> None:
    table, _ = read_workbook(book(tmp_path / "w.xlsx"), sheet="Other", detect_formulas=True)
    assert table.formula_columns == ("Calc",)


def test_a_formula_in_the_header_row_does_not_count(tmp_path: Path) -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["Id", '="Label"'])
    sheet.append(["a", 1])
    workbook.save(tmp_path / "h.xlsx")
    table, _ = read_workbook(tmp_path / "h.xlsx", detect_formulas=True)
    assert table.formula_columns == ()


def test_the_range_decides_which_columns_and_rows_are_looked_at(tmp_path: Path) -> None:
    path = book(tmp_path / "w.xlsx")
    # Qty..Total, only the first data row: the formula in Total is inside
    inside = CellRange(first_column=2, first_row=1, last_column=4, last_row=2)
    table, _ = read_workbook(path, cell_range=inside, detect_formulas=True)
    assert table.columns == ("Qty", "Price", "Total")
    assert table.formula_columns == ("Total",)
    # a range that stops before the formula column
    narrow = CellRange(first_column=1, first_row=1, last_column=3, last_row=3)
    table, _ = read_workbook(path, cell_range=narrow, detect_formulas=True)
    assert table.formula_columns == ()


def versions(tmp_path: Path) -> Path:
    """A project with two versions of a table whose Total column holds formulas."""
    from exactly.services.snapshot import take_snapshot

    project = tmp_path / "p.exactly"
    for number, qty in enumerate((2, 3), start=1):
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Data"
        sheet.append(["Id", "Qty", "Total"])
        sheet.append(["a", qty, "=B2*5"])
        sheet.append(["b", 1, "=B3*5"])
        path = tmp_path / f"v{number}.xlsx"
        workbook.save(path)
        take_snapshot(project, path, ["Id"], dataset="d")
    return project


def test_the_formula_columns_are_stored_with_each_version(tmp_path: Path) -> None:
    from exactly.services.snapshot import snapshot_log

    project = versions(tmp_path)
    snapshots = snapshot_log(project)[0].snapshots
    assert [s.source.formula_columns for s in snapshots] == [("Total",), ("Total",)]


def test_a_comparison_names_the_computed_columns(tmp_path: Path) -> None:
    from exactly.gui.changes import FORMULA, CellNode, build_model
    from exactly.infrastructure.reporting import format_html, format_text
    from exactly.services.compare import compare_snapshots

    project = versions(tmp_path)
    _name, result = compare_snapshots(project, "d", 1, 2)
    assert result.formula_columns == ("Total",)
    assert "Computed by formulas (results, not typed values): Total" in format_text(
        result, "v1", "v2"
    )
    assert "Computed by formulas" in format_html(result, "v1", "v2")
    model = build_model(result)
    assert model.formula_columns == ("Total",)
    # openpyxl stores no cached results, so only Qty differs between the two files
    assert [(c.column, c.computed) for row in model.rows for c in row.cells] == [("Qty", False)]
    assert CellNode("Total", "1", "2", computed=True).label == f"Total  {FORMULA}"
    assert CellNode("Qty", "1", "2").label == "Qty"


def test_comparing_two_files_notes_the_computed_columns(tmp_path: Path) -> None:
    from exactly.services.compare import compare_files

    versions(tmp_path)
    result = compare_files(tmp_path / "v1.xlsx", tmp_path / "v2.xlsx", ["Id"])
    assert result.formula_columns == ("Total",)


def test_an_ignored_column_is_not_reported_as_computed(tmp_path: Path) -> None:
    from exactly.domain.definition import ColumnDef, ColumnRole, ColumnType, TableDef
    from exactly.services.compare import compare_files

    versions(tmp_path)
    table = TableDef(
        "d",
        (
            ColumnDef("Id", ColumnType.TEXT, ColumnRole.KEY),
            ColumnDef("Qty", ColumnType.INTEGER, ColumnRole.DATA),
            ColumnDef("Total", ColumnType.INTEGER, ColumnRole.IGNORE),
        ),
    )
    result = compare_files(tmp_path / "v1.xlsx", tmp_path / "v2.xlsx", [], definition=table)
    assert result.formula_columns == ()


def test_an_old_project_without_the_column_still_reads(tmp_path: Path) -> None:
    import sqlite3

    from exactly.infrastructure.storage import _SCHEMA, SnapshotStore

    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    schema = _SCHEMA.replace("    sheet         TEXT,\n", "").replace(
        "    formula_columns TEXT,\n", ""
    )
    conn.executescript(schema)
    conn.execute("INSERT INTO schema_version VALUES (3)")
    conn.execute("INSERT INTO dataset (id, name, key_columns) VALUES (1, 'd', '[\"k\"]')")
    conn.execute(
        "INSERT INTO snapshot (dataset_id, seq, taken_at, label, source_name, source_sha256, "
        "content_sha256, source_size, source_modified, columns) "
        "VALUES (1, 1, '2024-01-01T00:00:00Z', NULL, 'a.xlsx', 'x', 'y', 1, "
        "'2024-01-01T00:00:00Z', '[\"k\"]')"
    )
    conn.commit()
    conn.close()
    with SnapshotStore(path) as store:
        assert store.list_snapshots("d")[0].source.formula_columns == ()
    with SnapshotStore(path, create=True):
        pass
    conn = sqlite3.connect(path)
    columns = {row[1] for row in conn.execute("PRAGMA table_info(snapshot)")}
    conn.close()
    assert {"sheet", "formula_columns"} <= columns


def with_results(path: Path, results: dict[str, object]) -> Path:
    """Fill in the cached results of formula cells (as Excel stores them on save)."""
    import re
    import zipfile

    source = path.read_bytes()
    target = path.with_name(path.stem + "_r.xlsx")
    with zipfile.ZipFile(path) as old, zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as new:
        for item in old.infolist():
            data = old.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                text = data.decode()
                for ref, value in results.items():
                    text = re.sub(
                        rf'(<c r="{ref}"[^>]*><f>[^<]*</f>)(?:<v\s*/>|<v></v>)',
                        rf"\g<1><v>{value}</v>",
                        text,
                    )
                data = text.encode()
            new.writestr(item, data)
    assert source  # the original is left as it was
    return target


def test_changed_results_of_computed_columns_are_marked(tmp_path: Path) -> None:
    from exactly.gui.changes import build_model
    from exactly.services.compare import compare_files

    def make(name: str, qty: int, total: int) -> Path:
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["Id", "Qty", "Total"])
        sheet.append(["a", qty, "=B2*5"])
        workbook.save(tmp_path / f"{name}.xlsx")
        return with_results(tmp_path / f"{name}.xlsx", {"C2": total})

    result = compare_files(make("one", 2, 10), make("two", 3, 15), ["Id"])
    assert result.formula_columns == ("Total",)
    model = build_model(result)
    cells = {c.column: (c.old, c.new, c.computed) for row in model.rows for c in row.cells}
    assert cells == {"Qty": ("2", "3", False), "Total": ("10", "15", True)}


def test_only_the_first_rows_are_examined(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from exactly.infrastructure import formulas

    monkeypatch.setattr(formulas, "MAX_ROWS", 3)
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["Id", "Early", "Late"])
    for number in range(2, 9):
        sheet.append(
            [
                f"r{number}",
                f"=1+{number}" if number <= 3 else 5,
                f"=2+{number}" if number > 6 else 5,
            ]
        )
    workbook.save(tmp_path / "long.xlsx")
    table, _ = read_workbook(tmp_path / "long.xlsx", detect_formulas=True)
    assert table.formula_columns == ("Early",)  # the formulas in Late start after row 4
