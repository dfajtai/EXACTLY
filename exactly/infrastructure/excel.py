"""Excel adapter: reads one worksheet of an .xlsx / .xlsm file as a Table.

This is the only module that imports ``openpyxl``. Excel itself is never
started, so the installed Office version does not matter, only the file
format. The workbook is opened read-only and values are the ones Excel cached
on last save (formulas are not evaluated).

The whole file is read into memory first and parsed from there. That keeps
no file handle open on the original, so a workbook that is currently open
in Excel can still be read as long as the operating system allows reading it.
"""

from __future__ import annotations

import datetime
import io
import logging
from dataclasses import replace
from pathlib import Path
from typing import Iterator, Tuple

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from openpyxl.workbook.workbook import Workbook
from openpyxl.worksheet._read_only import ReadOnlyWorksheet

from exactly.domain.definition import CellRange
from exactly.domain.models import CellValue, DocumentProperties, Table
from exactly.domain.normalize import normalize_cell, normalize_name
from exactly.errors import InputError
from exactly.infrastructure.formulas import formula_columns

logger = logging.getLogger(__name__)

SUPPORTED_SUFFIXES = (".xlsx", ".xlsm")

_UNSUPPORTED_HINTS = {
    ".xls": "Legacy .xls files are not supported. Open it in Excel and save it as .xlsx.",
    ".xlsb": "Binary .xlsb files are not supported. Open it in Excel and save it as .xlsx.",
    ".ods": "OpenDocument .ods files are not supported. Save it as .xlsx first.",
    ".csv": "CSV files are not supported. Open it in Excel and save it as .xlsx.",
}

# Start of an OLE2 compound file: old .xls, or an encrypted modern workbook.
_OLE_SIGNATURE = bytes.fromhex("D0CF11E0A1B11AE1")

RawRow = Iterator[Tuple[object, ...]]


def read_table(
    path: Path,
    sheet: str | None = None,
    header_row: int | None = None,
    cell_range: CellRange | None = None,
    detect_formulas: bool = False,
) -> Table:
    """Read one worksheet as a table of normalized values.

    See :func:`read_workbook` for the rules and the errors.

    Args:
        path: The workbook, ``.xlsx`` or ``.xlsm``.
        sheet: Worksheet name. Defaults to the first worksheet.
        header_row: 1-based row number of the header. Defaults to the first
            row of ``cell_range``, or the first row that contains anything.
        cell_range: Only this part of the sheet is the table.
        detect_formulas: Also note the columns that hold formulas.

    Returns:
        The table with normalized cell values.
    """
    return read_workbook(path, sheet, header_row, cell_range, detect_formulas)[0]


def list_sheets(path: Path) -> list[str]:
    """Return the worksheet names of a workbook, in file order.

    Raises:
        InputError: If the file is missing, unsupported, unreadable or password
            protected, or holds no worksheets.
    """
    workbook = _open_workbook(_read_file(path), path)
    try:
        names = [worksheet.title for worksheet in workbook.worksheets]
    finally:
        workbook.close()
    if not names:
        raise InputError("The workbook contains no worksheets.")
    return names


def read_workbook(
    path: Path,
    sheet: str | None = None,
    header_row: int | None = None,
    cell_range: CellRange | None = None,
    detect_formulas: bool = False,
) -> tuple[Table, DocumentProperties]:
    """Read one worksheet and the workbook's document properties.

    The header row gives the column names. Completely empty rows are skipped.
    Short rows are padded with ``None``; cells to the right of the last
    header column are ignored with a warning.

    Args:
        path: The workbook, ``.xlsx`` or ``.xlsm``.
        sheet: Worksheet name. Defaults to the first worksheet.
        header_row: 1-based row number of the header. Defaults to the first
            row of ``cell_range``, or the first row that contains anything.
        cell_range: Only this part of the sheet is the table: its columns,
            and its rows from the first (the header) to the last, if given.
        detect_formulas: Also find which columns hold formulas (see
            ``Table.formula_columns``). This scans the sheet once more.

    Returns:
        The table with normalized cell values, and the properties stored in
        the file (author, dates, title, keywords), which may all be blank.

    Raises:
        InputError: If the file is missing, unsupported, unreadable or
            password protected, the sheet does not exist, or the header is
            empty, has blank cells or has duplicate names.
    """
    if header_row is not None and header_row < 1:
        raise InputError(f"The header row must be 1 or greater, not {header_row}.")

    data = _read_file(path)
    workbook = _open_workbook(data, path)
    try:
        worksheet = _select_worksheet(workbook, sheet)
        table, header_number = _read_worksheet(worksheet, header_row, cell_range)
        properties = _read_properties(workbook)
        title = worksheet.title
    finally:
        workbook.close()
    if detect_formulas:
        first_column = cell_range.first_column if cell_range else 1
        last_row = cell_range.last_row if cell_range else None
        found = formula_columns(data, title, header_number, first_column, table.columns, last_row)
        table = replace(table, formula_columns=found)

    logger.info(
        "Read %d rows and %d columns from sheet '%s' of %s",
        len(table.rows),
        len(table.columns),
        worksheet.title,
        path,
    )
    return table, properties


def _read_file(path: Path) -> bytes:
    """Check the file type and return its content."""
    suffix = path.suffix.lower()
    if suffix in _UNSUPPORTED_HINTS:
        raise InputError(f"'{path}': {_UNSUPPORTED_HINTS[suffix]}")
    if suffix not in SUPPORTED_SUFFIXES:
        raise InputError(
            f"'{path}' is not a supported Excel file. Use one of: {', '.join(SUPPORTED_SUFFIXES)}."
        )
    if not path.is_file():
        raise InputError(f"File '{path}' does not exist.")

    try:
        data = path.read_bytes()
    except PermissionError as exc:
        raise InputError(
            f"Cannot read '{path}': access denied. Is the file locked by another program?"
        ) from exc
    except OSError as exc:
        raise InputError(f"Cannot read '{path}': {exc.strerror or exc}.") from exc

    if data.startswith(_OLE_SIGNATURE):
        raise InputError(
            f"'{path}' is not a plain .xlsx file. It is probably password protected, "
            "or an old .xls renamed to .xlsx. Remove the password and save it as .xlsx."
        )
    return data


def _open_workbook(data: bytes, path: Path) -> Workbook:
    """Parse the workbook from memory, translating any parser failure."""
    try:
        return load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:  # openpyxl raises many types for damaged files
        logger.debug("Opening %s failed", path, exc_info=True)
        raise InputError(
            f"'{path}' could not be read as an .xlsx workbook. The file may be corrupt."
        ) from exc


def _select_worksheet(workbook: Workbook, sheet: str | None) -> ReadOnlyWorksheet:
    """Return the requested worksheet, or the first one."""
    worksheets = workbook.worksheets
    if not worksheets:
        raise InputError("The workbook contains no worksheets.")
    if sheet is None:
        logger.debug("No sheet given, using the first one: '%s'", worksheets[0].title)
        return worksheets[0]

    for worksheet in worksheets:
        if worksheet.title == sheet:
            return worksheet
    folded = [w for w in worksheets if w.title.casefold() == sheet.casefold()]
    if len(folded) == 1:
        return folded[0]

    available = ", ".join(f"'{w.title}'" for w in worksheets)
    raise InputError(f"Sheet '{sheet}' not found. Available sheets: {available}.")


def _read_worksheet(
    worksheet: ReadOnlyWorksheet, header_row: int | None, cell_range: CellRange | None
) -> tuple[Table, int]:
    """Turn a worksheet, or the part of it given by ``cell_range``, into a table.

    Returns:
        The table and the 1-based row number of its header.
    """
    worksheet.reset_dimensions()  # some generators write a wrong size hint
    # The stubs declare iter_rows for the normal Worksheet only.
    rows: RawRow = worksheet.iter_rows(values_only=True)  # type: ignore[misc]
    last_row: int | None = None
    if cell_range is not None:
        first, last = cell_range.first_column - 1, cell_range.last_column
        rows = (raw[first:last] for raw in rows)
        header_row = header_row or cell_range.first_row
        last_row = cell_range.last_row

    header_number, header_cells = _find_header(rows, header_row, worksheet.title)
    columns = _build_columns(header_cells, header_number, worksheet.title)
    width = len(columns)

    data_rows: list[tuple[CellValue, ...]] = []
    empty_rows = 0
    ignored_cells = 0
    for number, raw in enumerate(rows, start=header_number + 1):
        if last_row is not None and number > last_row:
            break
        cells = [normalize_cell(value) for value in raw]
        if all(cell is None for cell in cells):
            empty_rows += 1
            continue
        ignored_cells += sum(1 for cell in cells[width:] if cell is not None)
        row = cells[:width]
        row.extend([None] * (width - len(row)))
        data_rows.append(tuple(row))

    if empty_rows:
        logger.debug("Skipped %d empty rows in sheet '%s'", empty_rows, worksheet.title)
    if ignored_cells:
        logger.warning(
            "Sheet '%s': %d non-empty cells to the right of the last header column were ignored.",
            worksheet.title,
            ignored_cells,
        )
    return Table(columns=columns, rows=tuple(data_rows)), header_number


def _find_header(
    rows: RawRow, header_row: int | None, sheet_title: str
) -> tuple[int, list[CellValue]]:
    """Consume rows up to and including the header row.

    Returns:
        The 1-based number of the header row and its normalized cells.
    """
    number = 0
    for number, raw in enumerate(rows, start=1):
        if header_row is not None and number < header_row:
            continue
        cells = [normalize_cell(value) for value in raw]
        if any(cell is not None for cell in cells):
            return number, cells
        if header_row is not None:
            raise InputError(f"Row {header_row} of sheet '{sheet_title}' is empty.")

    if header_row is not None and number < header_row:
        raise InputError(
            f"Sheet '{sheet_title}' has only {number} rows, "
            f"so header row {header_row} does not exist."
        )
    raise InputError(f"Sheet '{sheet_title}' is empty.")


def _build_columns(cells: list[CellValue], row_number: int, sheet_title: str) -> tuple[str, ...]:
    """Validate header cells and return the column names."""
    while cells and cells[-1] is None:
        cells.pop()  # trailing blank cells are not columns

    names: list[str] = []
    for index, cell in enumerate(cells, start=1):
        if cell is None:
            raise InputError(
                f"Header cell {get_column_letter(index)}{row_number} in sheet '{sheet_title}' "
                "is empty. Every column in the header needs a name; merged header cells "
                "are not supported."
            )
        names.append(normalize_name(cell))

    duplicates = sorted({name for name in names if names.count(name) > 1})
    if duplicates:
        listed = ", ".join(f"'{name}'" for name in duplicates)
        raise InputError(
            f"Duplicate column names in sheet '{sheet_title}', row {row_number}: {listed}."
        )
    return tuple(names)


def _read_properties(workbook: Workbook) -> DocumentProperties:
    """Collect the descriptive properties stored in the workbook."""
    props = workbook.properties
    return DocumentProperties(
        creator=_property_text(props.creator),
        last_modified_by=_property_text(props.lastModifiedBy),
        created=_property_time(props.created),
        modified=_property_time(props.modified),
        title=_property_text(props.title),
        keywords=_property_text(props.keywords),
    )


def _property_text(value: object) -> str | None:
    """Normalize a text property; blank becomes ``None``."""
    cleaned = normalize_cell(value)
    return None if cleaned is None else str(cleaned)


def _property_time(value: datetime.datetime | None) -> str | None:
    """Format a property timestamp as UTC text (the file stores UTC)."""
    if value is None:
        return None
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")
