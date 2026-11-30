from __future__ import annotations

import pytest

from exactly.domain.convert import apply_definition, convert_value, drop_columns
from exactly.domain.definition import (
    ColumnDef,
    ColumnRole,
    ColumnType,
    TableDef,
)
from exactly.domain.models import CellValue, Table
from exactly.errors import InputError


@pytest.mark.parametrize(
    ("value", "column_type", "expected", "ok"),
    [
        (None, ColumnType.INTEGER, None, True),
        (5, ColumnType.MIXED, 5, True),
        (8369258140, ColumnType.TEXT, "8369258140", True),
        ("abc", ColumnType.TEXT, "abc", True),
        (True, ColumnType.TEXT, True, False),
        (5, ColumnType.INTEGER, 5, True),
        ("0042", ColumnType.INTEGER, 42, True),
        ("-7", ColumnType.INTEGER, -7, True),
        (2.5, ColumnType.INTEGER, 2.5, False),
        ("1.5", ColumnType.INTEGER, "1.5", False),
        (True, ColumnType.INTEGER, True, False),
        (2, ColumnType.DECIMAL, 2, True),
        (2.5, ColumnType.DECIMAL, 2.5, True),
        ("2.5", ColumnType.DECIMAL, 2.5, True),
        ("3.0", ColumnType.DECIMAL, 3, True),
        ("2,5", ColumnType.DECIMAL, "2,5", False),
        ("2024-02-29", ColumnType.DATE, "2024-02-29", True),
        ("2024-02-29T13:45:00", ColumnType.DATE, "2024-02-29", True),
        ("2023-02-29", ColumnType.DATE, "2023-02-29", False),
        (45000, ColumnType.DATE, 45000, False),
        ("2024-02-29", ColumnType.DATETIME, "2024-02-29T00:00:00", True),
        ("2024-02-29T13:45:00", ColumnType.DATETIME, "2024-02-29T13:45:00", True),
        (True, ColumnType.BOOLEAN, True, True),
        (1, ColumnType.BOOLEAN, 1, False),
    ],
)
def test_convert_value(
    value: CellValue, column_type: ColumnType, expected: CellValue, ok: bool
) -> None:
    converted, worked = convert_value(value, column_type)

    assert (converted, worked) == (expected, ok)
    assert type(converted) is type(expected)


def _definition() -> TableDef:
    return TableDef(
        id="t",
        columns=(
            ColumnDef("id", ColumnType.TEXT, ColumnRole.KEY),
            ColumnDef("qty", ColumnType.INTEGER),
            ColumnDef("secret", ColumnType.TEXT, ColumnRole.EXCLUDE),
            ColumnDef("gone", ColumnType.TEXT),
        ),
    )


def test_apply_definition_converts_excludes_and_reports() -> None:
    table = Table(
        ("id", "qty", "secret", "extra"),
        ((1, 5, "s1", "x"), (2, "n/a", "s2", "y"), (3, "7", "s3", None)),
    )

    result = apply_definition(table, _definition())

    assert result.table.columns == ("id", "qty", "extra")
    assert result.table.rows == (("1", 5, "x"), ("2", "n/a", "y"), ("3", 7, None))
    assert [(p.column, p.count, p.example) for p in result.problems] == [("qty", 1, "n/a")]
    assert result.unknown_columns == ("extra",)
    assert result.missing_columns == ("gone",)
    assert result.excluded_columns == ("secret",)


def test_apply_definition_needs_the_key_column() -> None:
    table = Table(("qty",), ((1,),))

    with pytest.raises(InputError, match="Key column 'id'"):
        apply_definition(table, _definition())


def test_key_conversion_makes_text_and_number_keys_equal() -> None:
    old = apply_definition(Table(("id", "qty"), ((1, 1),)), _definition()).table
    new = apply_definition(Table(("id", "qty"), (("1", 1),)), _definition()).table

    assert old.rows == new.rows == (("1", 1),)


def test_drop_columns() -> None:
    table = Table(("a", "b", "c"), ((1, 2, 3),))

    assert drop_columns(table, {"b", "zzz"}) == Table(("a", "c"), ((1, 3),))
    assert drop_columns(table, set()) is table
