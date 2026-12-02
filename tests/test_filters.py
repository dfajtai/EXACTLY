"""Row filters: conditions, joins and negation."""

from __future__ import annotations

import pytest

from exactly.domain.differ import diff_tables
from exactly.domain.filters import Condition, Filter, Join, Op, canonical
from exactly.domain.models import ChangeKind, Table
from exactly.errors import InputError

COLUMNS = ("Id", "Dept", "Salary", "Active", "Name")
ROWS = [
    (1, "Sales", 1000, True, "Anna"),
    (2, "sales", 2500.5, False, "Bela"),
    (3, "IT", 4000, True, "Cecil"),
    (4, "IT", None, True, ""),
    (5, "HR", "n/a", None, "Dora"),
]


def ids(flt: Filter, columns=COLUMNS, rows=ROWS) -> list[int]:
    test = flt.compile(columns)
    return [row[0] for row in rows if test(row)]


def one(column: str, op: Op, *values: str | None, negate: bool = False) -> Filter:
    return Filter((Condition(column, op, tuple(values), negate),))


def test_empty_filter_matches_everything() -> None:
    assert ids(Filter(())) == [1, 2, 3, 4, 5]


def test_equals_ignores_case_and_compares_numbers_as_numbers() -> None:
    assert ids(one("Dept", Op.EQUALS, "SALES")) == [1, 2]
    assert ids(one("Salary", Op.EQUALS, "1000")) == [1]
    assert ids(one("Salary", Op.EQUALS, "2500,5")) == [2]
    assert ids(one("Active", Op.EQUALS, "true")) == [1, 3, 4]


@pytest.mark.parametrize(
    ("op", "limit", "expected"),
    [
        (Op.GREATER, "1000", [2, 3]),
        (Op.GREATER_EQUAL, "1000", [1, 2, 3]),
        (Op.LESS, "2500.5", [1]),
        (Op.LESS_EQUAL, "2500.5", [1, 2]),
    ],
)
def test_ordering(op: Op, limit: str, expected: list[int]) -> None:
    assert ids(one("Salary", op, limit)) == expected


def test_empty_and_unusable_cells_never_match_a_comparison() -> None:
    # row 4 is empty and row 5 holds text: neither is greater than anything
    assert 4 not in ids(one("Salary", Op.GREATER, "0"))
    assert 5 not in ids(one("Salary", Op.GREATER, "0"))
    assert ids(one("Salary", Op.GREATER, "0", negate=True)) == [4, 5]


def test_in_list_and_empty_member() -> None:
    assert ids(one("Dept", Op.IN, "IT", "HR")) == [3, 4, 5]
    assert ids(one("Name", Op.IN, "Anna", None)) == [1, 4]
    assert ids(one("Dept", Op.IN, "IT", negate=True)) == [1, 2, 5]


def test_range_includes_both_limits_and_may_be_open() -> None:
    assert ids(one("Salary", Op.RANGE, "1000", "2500.5")) == [1, 2]
    assert ids(one("Salary", Op.RANGE, "3000", "")) == [3]
    assert ids(one("Salary", Op.RANGE, "", "1000")) == [1]


def test_contains_and_empty() -> None:
    assert ids(one("Name", Op.CONTAINS, "EL")) == [2]
    assert ids(one("Name", Op.EMPTY)) == [4]
    assert ids(one("Name", Op.EMPTY, negate=True)) == [1, 2, 3, 5]


def test_and_binds_tighter_than_or() -> None:
    flt = Filter(
        (
            Condition("Dept", Op.EQUALS, ("IT",)),
            Condition("Active", Op.EQUALS, ("true",)),
            Condition("Dept", Op.EQUALS, ("HR",)),
        ),
        (Join.AND, Join.OR),
    )
    assert ids(flt) == [3, 4, 5]
    only_and = Filter(flt.conditions[:2], (Join.AND,))
    assert ids(only_and) == [3, 4]


def test_negating_the_whole_filter() -> None:
    flt = Filter(
        (Condition("Dept", Op.EQUALS, ("IT",)), Condition("Dept", Op.EQUALS, ("HR",))),
        (Join.OR,),
        negate=True,
    )
    assert ids(flt) == [1, 2]
    assert flt.describe().startswith("NOT (")


def test_column_names_ignore_case_and_unknown_ones_fail() -> None:
    assert ids(one("dept", Op.EQUALS, "it")) == [3, 4]
    with pytest.raises(InputError, match="Nope"):
        one("Nope", Op.EQUALS, "x").compile(COLUMNS)
    assert one("Nope", Op.EQUALS, "x").unknown_columns(COLUMNS) == ["Nope"]


def test_lenient_compile_treats_missing_column_as_empty() -> None:
    test = one("Nope", Op.EMPTY).compile(COLUMNS, lenient=True)
    assert all(test(row) for row in ROWS)


def test_joins_must_fit_conditions() -> None:
    with pytest.raises(ValueError):
        Filter((Condition("a", Op.EMPTY), Condition("b", Op.EMPTY)))


def test_canonical_values() -> None:
    assert canonical(3.0) == "3"
    assert canonical(2.5) == "2.5"
    assert canonical(True) == "TRUE"
    assert canonical("  ") is None
    assert canonical(None) is None


def test_describe() -> None:
    flt = Filter(
        (
            Condition("A", Op.RANGE, ("1", "")),
            Condition("B", Op.IN, ("x", None), negate=True),
        ),
        (Join.OR,),
    )
    assert flt.describe() == "A in range 1 to … OR NOT (B in ('x', (empty)))"


def test_diff_with_filter_uses_old_or_new_row() -> None:
    cols = ("Id", "Dept", "Pay")
    old = Table(cols, ((1, "A", 1), (2, "A", 1), (3, "B", 1), (4, "B", 1), (5, "B", 1)))
    new = Table(cols, ((1, "A", 2), (2, "B", 1), (3, "B", 2), (4, "B", 1), (6, "A", 9)))
    flt = one("Dept", Op.EQUALS, "A")
    result = diff_tables(old, new, ["Id"], where=flt)
    shown = {(c.kind, c.key) for c in result.changes}
    assert shown == {
        (ChangeKind.MODIFIED, (1,)),  # still in A
        (ChangeKind.MODIFIED, (2,)),  # moved out of A: the old row matched
        (ChangeKind.ADDED, (6,)),
    }
    assert result.unchanged_rows == 0
    assert result.where == "Dept = 'A'"
    assert diff_tables(old, new, ["Id"]).where is None


def test_diff_filter_can_use_an_ignored_column() -> None:
    cols = ("Id", "Dept", "Pay")
    old = Table(cols, ((1, "A", 1), (2, "B", 1)))
    new = Table(cols, ((1, "A", 2), (2, "B", 2)))
    result = diff_tables(old, new, ["Id"], where=one("Dept", Op.EQUALS, "A"), ignore=["Dept"])
    assert {c.key for c in result.changes} == {(1,)}


def test_diff_filter_with_unknown_column_fails() -> None:
    table = Table(("Id", "X"), ((1, 1),))
    with pytest.raises(InputError, match="Nope"):
        diff_tables(table, table, ["Id"], where=one("Nope", Op.EMPTY))
