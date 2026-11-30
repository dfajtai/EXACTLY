from __future__ import annotations

import pytest

from exactly.domain.differ import diff_tables, values_equal
from exactly.domain.models import Change, ChangeKind, Table
from exactly.errors import InputError


def table(columns: tuple[str, ...], *rows: tuple[object, ...]) -> Table:
    return Table(columns=columns, rows=rows)  # type: ignore[arg-type]


OLD = table(
    ("id", "name", "qty"),
    (1, "Anna", 5),
    (2, "Béla", 7),
    (3, "Cecil", 9),
)


def test_identical_tables_have_no_differences() -> None:
    result = diff_tables(OLD, OLD, ["id"])

    assert result.changes == ()
    assert result.unchanged_rows == 3
    assert not result.has_differences


def test_added_removed_and_modified_rows() -> None:
    new = table(
        ("id", "name", "qty"),
        (1, "Anna", 6),  # qty changed
        (3, "Cecil", 9),  # same
        (4, "Dóra", 1),  # added; id 2 removed
    )

    result = diff_tables(OLD, new, ["id"])

    assert result.changes == (
        Change(ChangeKind.MODIFIED, (1,), column="qty", old=5, new=6),
        Change(ChangeKind.ADDED, (4,), row=(("id", 4), ("name", "Dóra"), ("qty", 1))),
        Change(ChangeKind.REMOVED, (2,), row=(("id", 2), ("name", "Béla"), ("qty", 7))),
    )
    assert result.unchanged_rows == 1


def test_row_order_does_not_matter() -> None:
    reordered = table(("id", "name", "qty"), (3, "Cecil", 9), (1, "Anna", 5), (2, "Béla", 7))

    assert not diff_tables(OLD, reordered, ["id"]).has_differences


def test_inserted_rows_do_not_shift_matching() -> None:
    new = table(
        ("id", "name", "qty"), (0, "Új", 1), (1, "Anna", 5), (2, "Béla", 7), (3, "Cecil", 9)
    )

    result = diff_tables(OLD, new, ["id"])

    assert [c.kind for c in result.changes] == [ChangeKind.ADDED]
    assert result.changes[0].key == (0,)


def test_each_changed_cell_is_its_own_change_in_new_column_order() -> None:
    new = table(("qty", "name", "id"), (6, "Anna2", 1), (7, "Béla", 2), (9, "Cecil", 3))

    result = diff_tables(OLD, new, ["id"])

    assert [(c.column, c.old, c.new) for c in result.changes] == [
        ("qty", 5, 6),
        ("name", "Anna", "Anna2"),
    ]


def test_composite_key() -> None:
    old = table(("a", "b", "v"), (1, "x", 10), (1, "y", 20))
    new = table(("a", "b", "v"), (1, "x", 10), (1, "y", 21))

    result = diff_tables(old, new, ["a", "b"])

    assert result.changes == (Change(ChangeKind.MODIFIED, (1, "y"), column="v", old=20, new=21),)


def test_column_changes_are_schema_changes_not_cell_changes() -> None:
    new = table(("id", "name", "note"), (1, "Anna", "x"), (2, "Béla", "y"), (3, "Cecil", "z"))

    result = diff_tables(OLD, new, ["id"])

    assert result.added_columns == ("note",)
    assert result.removed_columns == ("qty",)
    assert result.changes == ()
    assert result.has_differences


def test_blank_cell_versus_value_is_a_change() -> None:
    new = table(("id", "name", "qty"), (1, "Anna", None), (2, "Béla", 7), (3, "Cecil", 9))

    result = diff_tables(OLD, new, ["id"])

    assert result.changes == (Change(ChangeKind.MODIFIED, (1,), column="qty", old=5, new=None),)


def test_float_noise_is_not_a_change() -> None:
    old = table(("id", "v"), (1, 0.1 + 0.2), (2, 0.0))
    new = table(("id", "v"), (1, 0.3), (2, 1e-15))

    assert not diff_tables(old, new, ["id"]).has_differences


@pytest.mark.parametrize(
    ("left", "right", "equal"),
    [
        (None, None, True),
        (None, 0, False),
        (None, "", False),
        (True, 1, False),
        (True, True, True),
        (1, 1.0, True),
        (1, "1", False),
        ("a", "A", False),
        (1.0, 1.1, False),
    ],
)
def test_values_equal(left: object, right: object, equal: bool) -> None:
    assert values_equal(left, right) is equal  # type: ignore[arg-type]


def test_empty_key_rows_are_reported_and_excluded() -> None:
    old = table(("id", "v"), (1, "a"), (None, "orphan"))
    new = table(("id", "v"), (1, "a"), (None, "other orphan"))

    result = diff_tables(old, new, ["id"])

    assert result.changes == ()
    assert [(p.side, p.row_number, p.reason) for p in result.key_problems] == [
        ("old", 2, "empty"),
        ("new", 2, "empty"),
    ]


def test_duplicate_keys_are_excluded_from_both_sides_not_merged() -> None:
    old = table(("id", "v"), (1, "a"), (1, "b"), (2, "c"))
    new = table(("id", "v"), (1, "z"), (2, "c"))

    result = diff_tables(old, new, ["id"])

    # Key 1 is ambiguous in the old file: it must not show up as added or changed.
    assert result.changes == ()
    assert result.unchanged_rows == 1
    assert [(p.side, p.row_number, p.reason) for p in result.key_problems] == [
        ("old", 1, "duplicate"),
        ("old", 2, "duplicate"),
    ]


def test_missing_key_column_names_the_file_and_lists_columns() -> None:
    other = table(("name", "qty"), ("Anna", 1))

    with pytest.raises(InputError, match=r"'id' not found in the new file.*'name', 'qty'"):
        diff_tables(OLD, other, ["id"])


def test_no_key_column_is_an_error() -> None:
    with pytest.raises(InputError, match="At least one key"):
        diff_tables(OLD, OLD, [])


def test_repeated_key_column_is_an_error() -> None:
    with pytest.raises(InputError, match="more than once: 'id'"):
        diff_tables(OLD, OLD, ["id", "id"])
