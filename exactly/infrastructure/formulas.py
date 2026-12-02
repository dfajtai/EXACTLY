"""Find the columns of a worksheet whose cells are formulas.

The normal reader returns the cached results of formulas, so it cannot tell a
formula from a typed value. This module looks at the worksheet's XML once more,
streaming and without building cell objects, and notes in which columns a cell
has an ``<f>`` (formula) element. It is purely informational: a failure here
only means no column is marked.
"""

from __future__ import annotations

import io
import logging
import posixpath
import re
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Sequence

logger = logging.getLogger(__name__)

_MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REL_ID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
_PACKAGE = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_CELL = _MAIN + "c"
_FORMULA = _MAIN + "f"
_ROW = _MAIN + "row"
_FORMULA_TAG = re.compile(rb"<f[ />]")
_CHUNK = 1 << 20
# A column of formulas shows within the first rows, so only these many data rows are examined.
MAX_ROWS = 5000


def formula_columns(
    data: bytes,
    sheet_title: str,
    header_row: int,
    first_column: int,
    columns: Sequence[str],
    last_row: int | None = None,
) -> tuple[str, ...]:
    """The table columns that contain at least one formula in their data rows.

    Args:
        data: The ``.xlsx`` file.
        sheet_title: Name of the worksheet the table was read from.
        header_row: 1-based row number of the table's header (formulas in it
            do not count).
        first_column: 1-based sheet column of the table's first column.
        columns: The table's column names, left to right.
        last_row: 1-based last row of the table, if the range ends before the
            end of the sheet.

    Returns:
        The names of the columns with formulas among the first ``MAX_ROWS`` data
        rows, in table order. Empty if there are none or the sheet could not be
        examined.
    """
    try:
        found = _scan(data, sheet_title, header_row, first_column, len(columns), last_row)
    except (zipfile.BadZipFile, KeyError, ET.ParseError, ValueError, OSError) as exc:
        logger.debug("Could not look for formulas in sheet '%s': %s", sheet_title, exc)
        return ()
    return tuple(columns[i] for i in sorted(found))


def _scan(
    data: bytes,
    sheet_title: str,
    header_row: int,
    first_column: int,
    width: int,
    last_row: int | None,
) -> set[int]:
    """Collect the 0-based table column indexes that hold a formula."""
    found: set[int] = set()
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        part = _sheet_part(archive, sheet_title)
        if part is None:
            return found
        if not _may_have_formulas(archive, part):
            return found  # the usual case: no formula anywhere, no need to parse the sheet
        letters: dict[str, int] = {}
        reference = ""
        with archive.open(part) as stream:
            for event, element in ET.iterparse(stream, events=("start", "end")):
                tag = element.tag
                if event == "end":
                    if tag == _ROW:
                        element.clear()  # keep memory flat on big sheets
                    continue
                if tag == _CELL:
                    reference = element.get("r") or ""
                elif tag == _FORMULA and reference:
                    column, row = _split(reference, letters)
                    if row > header_row + MAX_ROWS or (last_row is not None and row > last_row):
                        break  # rows come in order: nothing more to look at
                    if row <= header_row:
                        continue
                    index = column - first_column
                    if 0 <= index < width:
                        found.add(index)
                        if len(found) == width:
                            break
    return found


def _may_have_formulas(archive: zipfile.ZipFile, part: str) -> bool:
    """Quickly check whether the sheet's XML contains a formula element at all."""
    tail = b""
    with archive.open(part) as stream:
        while True:
            chunk = stream.read(_CHUNK)
            if not chunk:
                return False
            if _FORMULA_TAG.search(tail + chunk):
                return True
            tail = chunk[-3:]  # a tag cut by the chunk boundary


def _split(reference: str, cache: dict[str, int]) -> tuple[int, int]:
    """Split ``B7`` into the 1-based column number and row number."""
    end = 0
    while end < len(reference) and reference[end].isalpha():
        end += 1
    letters = reference[:end].upper()
    column = cache.get(letters)
    if column is None:
        column = 0
        for letter in letters:
            column = column * 26 + (ord(letter) - 64)
        cache[letters] = column
    return column, int(reference[end:])


def _sheet_part(archive: zipfile.ZipFile, title: str) -> str | None:
    """The path inside the file of the worksheet with the given name."""
    workbook = ET.fromstring(archive.read("xl/workbook.xml"))
    relation_id = None
    for sheet in workbook.iter(_MAIN + "sheet"):
        if sheet.get("name") == title:
            relation_id = sheet.get(_REL_ID)
            break
    if relation_id is None:
        return None
    relations = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
    for relation in relations.iter(_PACKAGE + "Relationship"):
        if relation.get("Id") == relation_id:
            target = relation.get("Target") or ""
            if target.startswith("/"):
                return target.lstrip("/")
            return posixpath.normpath(posixpath.join("xl", target))
    return None
