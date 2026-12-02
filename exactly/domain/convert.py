"""Apply a table definition to a table: exclude columns, convert types.

Values arrive already normalized (see ``normalize``): text, whole numbers,
decimals, booleans, and dates as ISO text. A value that cannot be converted
is kept as it is and counted, never dropped or guessed. Pure logic, no I/O.
"""

from __future__ import annotations

import datetime
import re
from dataclasses import dataclass
from typing import Collection, cast

from exactly.domain.definition import ColumnRole, ColumnType, TableDef
from exactly.domain.models import CellValue, Table
from exactly.errors import InputError

_INTEGER_TEXT = re.compile(r"^-?\d+$")
_DECIMAL_TEXT = re.compile(r"^-?\d+\.\d+$")
_DATE_TEXT = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DATETIME_TEXT = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?$")


@dataclass(frozen=True)
class ColumnProblem:
    """Values of one column that do not fit its type.

    Attributes:
        column: Column name.
        count: How many cells could not be converted.
        example: The first such value.
    """

    column: str
    count: int
    example: CellValue


@dataclass(frozen=True)
class Conversion:
    """Result of applying a definition to a table.

    Attributes:
        table: The table without excluded columns and with converted values.
        problems: Columns with values that could not be converted.
        unknown_columns: Columns in the table that the definition lacks. They
            are kept unchanged, as ``mixed`` data.
        missing_columns: Defined columns that the table lacks.
        excluded_columns: Columns removed because of their role.
    """

    table: Table
    problems: tuple[ColumnProblem, ...]
    unknown_columns: tuple[str, ...]
    missing_columns: tuple[str, ...]
    excluded_columns: tuple[str, ...]


def convert_value(value: CellValue, column_type: ColumnType) -> tuple[CellValue, bool]:
    """Convert one normalized value to a column type.

    Args:
        value: A normalized cell value.
        column_type: The type the column is defined with.

    Returns:
        The converted value and whether the conversion worked. On failure the
        original value is returned.
    """
    if value is None or column_type is ColumnType.MIXED:
        return value, True
    converter = _CONVERTERS[column_type]
    converted = converter(value)
    if converted is _FAILED:
        return value, False
    return cast(CellValue, converted), True


def apply_definition(table: Table, definition: TableDef) -> Conversion:
    """Exclude columns and convert values as the definition says.

    Columns are matched by name. The order of the table's columns is kept.

    Args:
        table: A table with normalized values.
        definition: The table definition to apply.

    Returns:
        The converted table and a report of everything that did not fit.

    Raises:
        InputError: If a key column of the definition is missing in the table.
    """
    present = set(table.columns)
    missing = tuple(c.name for c in definition.columns if c.name not in present)
    missing_keys = [name for name in definition.key_columns if name in missing]
    if missing_keys:
        available = ", ".join(f"'{c}'" for c in table.columns)
        raise InputError(
            f"Key column '{missing_keys[0]}' of the definition was not found. "
            f"Available columns: {available}."
        )

    kept: list[int] = []
    types: list[ColumnType] = []
    unknown: list[str] = []
    excluded: list[str] = []
    for index, name in enumerate(table.columns):
        column = definition.column(name)
        if column is None:
            unknown.append(name)
        elif column.role is ColumnRole.EXCLUDE:
            excluded.append(name)
            continue
        kept.append(index)
        types.append(column.type if column is not None else ColumnType.MIXED)

    counts = [0] * len(kept)
    examples: list[CellValue] = [None] * len(kept)
    rows: list[tuple[CellValue, ...]] = []
    for row in table.rows:
        out: list[CellValue] = []
        for position, (index, column_type) in enumerate(zip(kept, types)):
            value, ok = convert_value(row[index], column_type)
            if not ok:
                if counts[position] == 0:
                    examples[position] = value
                counts[position] += 1
            out.append(value)
        rows.append(tuple(out))

    names = tuple(table.columns[i] for i in kept)
    problems = tuple(
        ColumnProblem(names[p], counts[p], examples[p]) for p in range(len(kept)) if counts[p]
    )
    return Conversion(
        table=Table(
            columns=names,
            rows=tuple(rows),
            formula_columns=tuple(n for n in table.formula_columns if n in names),
        ),
        problems=problems,
        unknown_columns=tuple(unknown),
        missing_columns=missing,
        excluded_columns=tuple(excluded),
    )


def drop_columns(table: Table, names: Collection[str]) -> Table:
    """Return the table without the named columns; names not present are skipped."""
    keep = [i for i, name in enumerate(table.columns) if name not in names]
    if len(keep) == len(table.columns):
        return table
    columns = tuple(table.columns[i] for i in keep)
    return Table(
        columns=columns,
        rows=tuple(tuple(row[i] for i in keep) for row in table.rows),
        formula_columns=tuple(n for n in table.formula_columns if n in columns),
    )


_FAILED = object()


def _to_text(value: CellValue) -> object:
    if isinstance(value, bool):
        return _FAILED
    if isinstance(value, str):
        return value
    return str(value)


def _to_integer(value: CellValue) -> object:
    if isinstance(value, bool):
        return _FAILED
    if isinstance(value, int):
        return value
    if isinstance(value, str) and _INTEGER_TEXT.match(value):
        return int(value)
    return _FAILED


def _to_decimal(value: CellValue) -> object:
    if isinstance(value, bool):
        return _FAILED
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str) and (_INTEGER_TEXT.match(value) or _DECIMAL_TEXT.match(value)):
        number = float(value)
        return int(number) if number.is_integer() else number
    return _FAILED


def _to_date(value: CellValue) -> object:
    if isinstance(value, str):
        if _DATE_TEXT.match(value) and _valid_date(value):
            return value
        if _DATETIME_TEXT.match(value) and _valid_datetime(value):
            return value[:10]
    return _FAILED


def _to_datetime(value: CellValue) -> object:
    if isinstance(value, str):
        if _DATETIME_TEXT.match(value) and _valid_datetime(value):
            return value
        if _DATE_TEXT.match(value) and _valid_date(value):
            return value + "T00:00:00"
    return _FAILED


def _to_boolean(value: CellValue) -> object:
    return value if isinstance(value, bool) else _FAILED


def _valid_date(text: str) -> bool:
    try:
        datetime.date.fromisoformat(text)
    except ValueError:
        return False
    return True


def _valid_datetime(text: str) -> bool:
    try:
        datetime.datetime.fromisoformat(text)
    except ValueError:
        return False
    return True


_CONVERTERS = {
    ColumnType.TEXT: _to_text,
    ColumnType.INTEGER: _to_integer,
    ColumnType.DECIMAL: _to_decimal,
    ColumnType.DATE: _to_date,
    ColumnType.DATETIME: _to_datetime,
    ColumnType.BOOLEAN: _to_boolean,
}
