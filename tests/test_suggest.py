from __future__ import annotations

from exactly.domain.definition import ColumnRole, ColumnType
from exactly.domain.models import Table
from exactly.domain.suggest import classify, suggest_table


def _kinds(table: Table) -> dict:
    return {s.column.name: (s.column.type, s.column.role) for s in suggest_table(table).columns}


def test_classify() -> None:
    assert [classify(v) for v in (True, 1, 1.5, "2024-01-31", "2024-01-31T10:00:00", "x")] == [
        "boolean",
        "integer",
        "decimal",
        "date",
        "datetime",
        "text",
    ]


def test_types_from_values() -> None:
    table = Table(
        ("id", "n", "amount", "when", "stamp", "flag", "note", "empty", "mixed"),
        (
            (1, 1, 1, "2024-01-01", "2024-01-01", True, "a", None, 1),
            (2, 2, 2.5, "2024-01-02", "2024-01-02T08:00:00", False, "b", None, "x"),
        ),
    )

    kinds = _kinds(table)

    assert kinds["n"][0] is ColumnType.INTEGER
    assert kinds["amount"][0] is ColumnType.DECIMAL
    assert kinds["when"][0] is ColumnType.DATE
    assert kinds["stamp"][0] is ColumnType.DATETIME
    assert kinds["flag"][0] is ColumnType.BOOLEAN
    assert kinds["note"][0] is ColumnType.TEXT
    assert kinds["empty"][0] is ColumnType.MIXED
    assert kinds["mixed"][0] is ColumnType.MIXED


def test_long_whole_numbers_are_identifiers() -> None:
    table = Table(("tax", "amount"), ((8369258140, 1000), (8123456789, 2000)))

    kinds = _kinds(table)

    assert kinds["tax"][0] is ColumnType.TEXT
    assert kinds["amount"][0] is ColumnType.INTEGER


def test_same_date_in_every_row_is_ignored() -> None:
    day = "2024-01-31"
    table = Table(("id", "today"), ((1, day), (2, day), (3, day)))

    assert _kinds(table)["today"] == (ColumnType.DATE, ColumnRole.IGNORE)


def test_two_rows_with_the_same_date_are_not_enough_to_ignore() -> None:
    table = Table(("id", "when"), ((1, "2024-01-31"), (2, "2024-01-31")))

    assert _kinds(table)["when"][1] is ColumnRole.DATA


def test_single_unique_column_becomes_the_key() -> None:
    table = Table(("id", "grp"), ((1, "a"), (2, "a"), (3, "b")))

    suggestion = suggest_table(table)

    assert suggestion.key_candidates == ("id",)
    assert _kinds(table)["id"][1] is ColumnRole.KEY


def test_several_candidates_leave_the_key_to_the_user() -> None:
    table = Table(("a", "b"), ((1, "x"), (2, "y")))

    suggestion = suggest_table(table)

    assert suggestion.key_candidates == ("a", "b")
    assert all(s.column.role is not ColumnRole.KEY for s in suggestion.columns)


def test_dates_are_never_key_candidates() -> None:
    table = Table(("when", "n"), (("2024-01-01", 1), ("2024-01-02", 1)))

    assert suggest_table(table).key_candidates == ()
