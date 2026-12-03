"""Definition of a table: where it is in a worksheet, and what its columns are.

A definition says which part of a sheet is the table (``CellRange``), and for
every column its type and its role (key, compared data, ignored, excluded).
It is plain data with strict validation; reading and writing the JSON file is
done in ``infrastructure.definition_io``. Pure logic, no I/O.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Mapping

from exactly.domain.normalize import normalize_name
from exactly.errors import InputError

FORMAT_VERSION = 1

_MAX_COLUMN = 16384  # XFD, the last column of an .xlsx sheet
_RANGE_PATTERN = re.compile(r"^([A-Za-z]{1,3})(\d*):([A-Za-z]{1,3})(\d*)$")


class ColumnType(Enum):
    """How the values of a column are interpreted when a file is read."""

    TEXT = "text"
    INTEGER = "integer"
    DECIMAL = "decimal"
    DATE = "date"
    DATETIME = "datetime"
    BOOLEAN = "boolean"
    MIXED = "mixed"


class ColumnRole(Enum):
    """What the program does with a column."""

    KEY = "key"  # stored, identifies the row
    DATA = "data"  # stored and compared
    IGNORE = "ignore"  # stored, not compared
    EXCLUDE = "exclude"  # not stored at all


@dataclass(frozen=True)
class ColumnDef:
    """One column of a table definition.

    Attributes:
        name: Column name.
        type: How the values are interpreted.
        role: What the program does with the column.
        searchable: Whether a search without a chosen column looks in this column.
            It only changes what is searched, not what is stored or compared.
    """

    name: str
    type: ColumnType = ColumnType.MIXED
    role: ColumnRole = ColumnRole.DATA
    searchable: bool = True


@dataclass(frozen=True)
class CellRange:
    """A rectangle of a worksheet, such as ``A1:AB500`` or ``A1:AB``.

    The first row of the range is the header row, unless the definition says
    otherwise. Without an end row, the table runs to the last used row.

    Attributes:
        first_column: 1-based index of the first column.
        last_column: 1-based index of the last column.
        first_row: 1-based first row, or ``None`` if the range gives none.
        last_row: 1-based last row, or ``None`` for "to the end".
    """

    first_column: int
    last_column: int
    first_row: int | None = None
    last_row: int | None = None


@dataclass(frozen=True)
class TableDef:
    """Definition of one table.

    Attributes:
        id: Short name of the table; used as the default dataset name.
        columns: Column definitions. Names are unique.
        sheet: Worksheet name, or ``None`` for the first sheet.
        header_row: 1-based header row, or ``None`` (range start or first
            non-empty row).
        cell_range: Part of the sheet that holds the table, or ``None`` for
            the whole used area.
        label_columns: Columns whose values name a row for people (for example
            a name and a department), shown with or instead of the key. Empty
            means the key is shown as it is.
    """

    id: str
    columns: tuple[ColumnDef, ...]
    sheet: str | None = None
    header_row: int | None = None
    cell_range: CellRange | None = None
    label_columns: tuple[str, ...] = ()
    _by_name: dict[str, ColumnDef] = field(init=False, repr=False, compare=False, hash=False)

    def __post_init__(self) -> None:
        """Index the columns by name."""
        object.__setattr__(self, "_by_name", {c.name: c for c in self.columns})

    def column(self, name: str) -> ColumnDef | None:
        """Return the definition of a column, or ``None`` if it is not defined."""
        return self._by_name.get(name)

    def names_with_role(self, role: ColumnRole) -> tuple[str, ...]:
        """Names of the columns that have a role, in definition order."""
        return tuple(c.name for c in self.columns if c.role is role)

    @property
    def unsearchable_columns(self) -> tuple[str, ...]:
        """Names of the columns a search without a chosen column skips."""
        return tuple(c.name for c in self.columns if not c.searchable)

    @property
    def key_columns(self) -> tuple[str, ...]:
        """Names of the key columns."""
        return self.names_with_role(ColumnRole.KEY)

    @property
    def ignored_columns(self) -> tuple[str, ...]:
        """Names of the columns that are stored but not compared."""
        return self.names_with_role(ColumnRole.IGNORE)


@dataclass(frozen=True)
class Definition:
    """A named set of table definitions (one file on disk)."""

    name: str
    tables: tuple[TableDef, ...]

    def table(self, table_id: str | None = None) -> TableDef:
        """Pick a table by id; without an id the definition must hold exactly one.

        Raises:
            InputError: If the id is unknown, or no id was given although the
                definition holds several tables.
        """
        if table_id is None:
            if len(self.tables) == 1:
                return self.tables[0]
            ids = ", ".join(f"'{t.id}'" for t in self.tables)
            raise InputError(f"The definition has several tables ({ids}); choose one with --table.")
        for table in self.tables:
            if table.id == table_id:
                return table
        ids = ", ".join(f"'{t.id}'" for t in self.tables)
        raise InputError(f"The definition has no table '{table_id}'. Tables: {ids}.")


def parse_range(text: str) -> CellRange:
    """Parse a range such as ``A1:AB500``, ``A1:AB`` or ``B:F``.

    Raises:
        InputError: If the text is not a valid range.
    """
    match = _RANGE_PATTERN.match(text.strip())
    if match is None:
        raise InputError(f"'{text}' is not a valid range. Use for example A1:AB500 or A1:AB.")
    first_col, first_row, last_col, last_row = match.groups()
    first_index, last_index = _column_index(first_col), _column_index(last_col)
    if first_index > last_index:
        raise InputError(f"Range '{text}': the first column comes after the last one.")
    start = int(first_row) if first_row else None
    end = int(last_row) if last_row else None
    if (start is not None and start < 1) or (end is not None and end < 1):
        raise InputError(f"Range '{text}': row numbers start at 1.")
    if start is not None and end is not None and end < start:
        raise InputError(f"Range '{text}': the last row comes before the first one.")
    return CellRange(first_index, last_index, start, end)


def format_range(cell_range: CellRange) -> str:
    """Write a range the way ``parse_range`` reads it."""
    first = _column_letters(cell_range.first_column) + str(cell_range.first_row or "")
    last = _column_letters(cell_range.last_column) + str(cell_range.last_row or "")
    return f"{first}:{last}"


def table_to_dict(table: TableDef) -> dict[str, object]:
    """Convert a table definition to plain data for JSON."""
    source: dict[str, object] = {}
    if table.sheet is not None:
        source["sheet"] = table.sheet
    if table.header_row is not None:
        source["header_row"] = table.header_row
    if table.cell_range is not None:
        source["range"] = format_range(table.cell_range)
    data: dict[str, object] = {"id": table.id}
    if source:
        data["source"] = source
    if table.label_columns:
        data["label"] = list(table.label_columns)
    columns: list[dict[str, object]] = []
    for c in table.columns:
        item: dict[str, object] = {"name": c.name, "type": c.type.value, "role": c.role.value}
        if not c.searchable:
            item["searchable"] = False
        columns.append(item)
    data["columns"] = columns
    return data


def definition_to_dict(definition: Definition) -> dict[str, object]:
    """Convert a definition to plain data for JSON."""
    return {
        "format": FORMAT_VERSION,
        "name": definition.name,
        "tables": [table_to_dict(t) for t in definition.tables],
    }


def definition_from_dict(data: object) -> Definition:
    """Build a definition from parsed JSON, checking everything.

    Unknown keys are errors, so a typo such as ``"tpye"`` is not silently
    ignored. Column names are normalized like header names.

    Raises:
        InputError: With a message that says what is wrong and where.
    """
    top = _mapping(data, "the definition", ("format", "name", "tables"))
    version = top.get("format")
    if version != FORMAT_VERSION:
        raise InputError(
            f"Unsupported definition format {version!r}; this program reads format "
            f"{FORMAT_VERSION}."
        )
    name = _text(top.get("name"), "name")
    raw_tables = top.get("tables")
    if not isinstance(raw_tables, list) or not raw_tables:
        raise InputError("The definition needs a non-empty 'tables' list.")
    tables = tuple(_table_from_dict(item, index) for index, item in enumerate(raw_tables, 1))
    ids = [t.id for t in tables]
    repeated = sorted({i for i in ids if ids.count(i) > 1})
    if repeated:
        raise InputError(f"Table ids must be unique; repeated: {', '.join(repeated)}.")
    return Definition(name=name, tables=tables)


def _table_from_dict(item: object, index: int) -> TableDef:
    """Build one table definition."""
    where = f"table {index}"
    data = _mapping(item, where, ("id", "source", "columns", "label"))
    table_id = _text(data.get("id"), f"{where}: id")
    where = f"table '{table_id}'"

    source = _mapping(data.get("source", {}), f"{where}: source", ("sheet", "header_row", "range"))
    sheet = source.get("sheet")
    if sheet is not None and (not isinstance(sheet, str) or not sheet.strip()):
        raise InputError(f"{where}: 'sheet' must be a name.")
    header_row = source.get("header_row")
    if header_row is not None and (
        not isinstance(header_row, int) or isinstance(header_row, bool) or header_row < 1
    ):
        raise InputError(f"{where}: 'header_row' must be a whole number of 1 or more.")
    cell_range: CellRange | None = None
    if "range" in source:
        range_text = source["range"]
        if not isinstance(range_text, str):
            raise InputError(f"{where}: 'range' must be text such as A1:AB.")
        cell_range = parse_range(range_text)
        if (
            header_row is not None
            and cell_range.first_row is not None
            and header_row != cell_range.first_row
        ):
            raise InputError(
                f"{where}: header_row {header_row} differs from the first row of the range."
            )

    raw_columns = data.get("columns")
    if not isinstance(raw_columns, list) or not raw_columns:
        raise InputError(f"{where}: 'columns' must be a non-empty list.")
    columns = tuple(_column_from_dict(c, where, i) for i, c in enumerate(raw_columns, 1))
    names = [c.name for c in columns]
    repeated = sorted({n for n in names if names.count(n) > 1})
    if repeated:
        raise InputError(f"{where}: column names must be unique; repeated: {', '.join(repeated)}.")
    label = _label_from(data.get("label", []), columns, where)
    return TableDef(
        id=table_id,
        columns=columns,
        sheet=sheet.strip() if isinstance(sheet, str) else None,
        header_row=header_row,
        cell_range=cell_range,
        label_columns=label,
    )


def _label_from(value: object, columns: tuple[ColumnDef, ...], where: str) -> tuple[str, ...]:
    """The columns that name a row, checked against the table's columns."""
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise InputError(f"{where}: 'label' must be a list of column names.")
    names = [normalize_name(str(v)) for v in value]
    known = {c.name: c for c in columns}
    for name in names:
        column = known.get(name)
        if column is None:
            raise InputError(f"{where}: 'label' names the unknown column '{name}'.")
        if column.role is ColumnRole.EXCLUDE:
            raise InputError(f"{where}: 'label' uses the excluded column '{name}'.")
    if len(set(names)) != len(names):
        raise InputError(f"{where}: 'label' lists a column twice.")
    return tuple(names)


def _column_from_dict(item: object, where: str, index: int) -> ColumnDef:
    """Build one column definition."""
    data = _mapping(item, f"{where}: column {index}", ("name", "type", "role", "searchable"))
    name = normalize_name(_text(data.get("name"), f"{where}: column {index}: name"))
    if not name:
        raise InputError(f"{where}: column {index} has an empty name.")
    where = f"{where}: column '{name}'"
    try:
        column_type = ColumnType(data.get("type", ColumnType.MIXED.value))
    except ValueError:
        allowed = ", ".join(t.value for t in ColumnType)
        raise InputError(f"{where}: unknown type {data.get('type')!r}. Use: {allowed}.") from None
    try:
        role = ColumnRole(data.get("role", ColumnRole.DATA.value))
    except ValueError:
        allowed = ", ".join(r.value for r in ColumnRole)
        raise InputError(f"{where}: unknown role {data.get('role')!r}. Use: {allowed}.") from None
    searchable = data.get("searchable", True)
    if not isinstance(searchable, bool):
        raise InputError(f"{where}: 'searchable' must be true or false.")
    return ColumnDef(name=name, type=column_type, role=role, searchable=searchable)


def _mapping(value: object, where: str, allowed: tuple[str, ...]) -> Mapping[str, object]:
    """Require a JSON object that only uses the allowed keys."""
    if not isinstance(value, dict):
        raise InputError(f"{where} must be an object.")
    unknown = sorted(str(k) for k in value if k not in allowed)
    if unknown:
        raise InputError(
            f"{where}: unknown key(s) {', '.join(unknown)}. Allowed: {', '.join(allowed)}."
        )
    return value


def _text(value: object, where: str) -> str:
    """Require non-empty text."""
    if not isinstance(value, str) or not value.strip():
        raise InputError(f"{where} must be non-empty text.")
    return value.strip()


def _column_index(letters: str) -> int:
    """``A`` is 1, ``AB`` is 28."""
    index = 0
    for char in letters.upper():
        index = index * 26 + (ord(char) - ord("A") + 1)
    if index > _MAX_COLUMN:
        raise InputError(f"Column '{letters}' is beyond the last Excel column (XFD).")
    return index


def _column_letters(index: int) -> str:
    """Inverse of ``_column_index``."""
    letters: list[str] = []
    while index > 0:
        index, rest = divmod(index - 1, 26)
        letters.append(chr(ord("A") + rest))
    return "".join(reversed(letters))
