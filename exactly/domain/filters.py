"""Row filters built from simple conditions, without a query language.

A filter is a chain of conditions on columns, joined one after the other with
``AND`` or ``OR`` and without brackets: ``AND`` binds tighter than ``OR``, so
``A and B or C and D`` means ``(A and B) or (C and D)``. Every condition can be
negated, and so can the whole filter.

Text is compared without regard to case. A number in a cell is compared with
the number the user typed (a decimal comma is accepted). An empty cell matches
only the ``EMPTY`` test (or a negated condition). Pure logic: no files, no
widgets.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Callable as TypingCallable

from exactly.domain.models import CellValue
from exactly.errors import InputError

# Evaluated at runtime, so the typing form is required on Python 3.8.
RowTest = TypingCallable[["Sequence[CellValue]"], bool]


class Op(Enum):
    """What a condition tests."""

    EQUALS = "equals"
    GREATER = "greater"
    GREATER_EQUAL = "greater_equal"
    LESS = "less"
    LESS_EQUAL = "less_equal"
    IN = "in"
    RANGE = "range"
    CONTAINS = "contains"
    EMPTY = "empty"


class Join(Enum):
    """How a condition is joined to the one before it."""

    AND = "and"
    OR = "or"


_SYMBOLS = {
    Op.EQUALS: "=",
    Op.GREATER: ">",
    Op.GREATER_EQUAL: ">=",
    Op.LESS: "<",
    Op.LESS_EQUAL: "<=",
    Op.IN: "in",
    Op.RANGE: "in range",
    Op.CONTAINS: "contains",
    Op.EMPTY: "is empty",
}


@dataclass(frozen=True)
class Condition:
    """One test on one column.

    Attributes:
        column: Column name.
        op: The test.
        values: The operand(s) as text. One value for the comparisons and
            ``CONTAINS``; any number for ``IN`` (``None`` stands for an empty
            cell); ``(minimum, maximum)`` for ``RANGE`` where ``""`` leaves
            that side open (both limits are included); none for ``EMPTY``.
        negate: Turn the result around ("not").
    """

    column: str
    op: Op
    values: tuple[str | None, ...] = ()
    negate: bool = False

    def describe(self) -> str:
        """The condition as readable text."""
        if self.op is Op.EMPTY:
            body = f"{self.column} is empty"
        elif self.op is Op.IN:
            listed = ", ".join("(empty)" if v is None else repr(v) for v in self.values)
            body = f"{self.column} in ({listed})"
        elif self.op is Op.RANGE:
            low, high = (self.values + ("", ""))[:2]
            body = f"{self.column} in range {low or '…'} to {high or '…'}"
        else:
            value = self.values[0] if self.values else ""
            body = f"{self.column} {_SYMBOLS[self.op]} {value!r}"
        return f"NOT ({body})" if self.negate else body


@dataclass(frozen=True)
class Filter:
    """A chain of conditions.

    Attributes:
        conditions: The conditions in order.
        joins: How each condition after the first joins the one before it
            (one entry fewer than ``conditions``).
        negate: Turn the result of the whole filter around.
    """

    conditions: tuple[Condition, ...]
    joins: tuple[Join, ...] = ()
    negate: bool = False

    def __post_init__(self) -> None:
        """Check that every condition after the first has a join."""
        if self.conditions and len(self.joins) != len(self.conditions) - 1:
            raise ValueError("A filter needs one join between each two conditions.")

    @property
    def is_empty(self) -> bool:
        """Whether there is nothing to filter by."""
        return not self.conditions

    @property
    def columns(self) -> tuple[str, ...]:
        """The columns the filter refers to, each once, in order."""
        return tuple(dict.fromkeys(c.column for c in self.conditions))

    def describe(self) -> str:
        """The whole filter as one line of text."""
        if not self.conditions:
            return "no filter"
        parts = [self.conditions[0].describe()]
        for join, condition in zip(self.joins, self.conditions[1:]):
            parts.append(join.value.upper())
            parts.append(condition.describe())
        text = " ".join(parts)
        return f"NOT ({text})" if self.negate else text

    def unknown_columns(self, available: Sequence[str]) -> list[str]:
        """Columns of the filter that are not among ``available``."""
        return [c for c in self.columns if _resolve(c, available) is None]

    def compile(self, columns: Sequence[str], lenient: bool = False) -> RowTest:
        """Prepare the filter for rows with the given columns.

        Args:
            columns: The column names of the rows to be tested, in order.
            lenient: Treat a column that does not exist as always empty instead
                of failing (used when two versions have different columns).

        Returns:
            A function that says whether a row matches. An empty filter
            matches every row.

        Raises:
            InputError: If a column does not exist and ``lenient`` is false.
        """
        if not self.conditions:
            return lambda _row: True
        tests: list[RowTest] = []
        for condition in self.conditions:
            position = _resolve(condition.column, columns)
            if position is None and not lenient:
                available = ", ".join(f"'{c}'" for c in columns)
                raise InputError(
                    f"Filter column '{condition.column}' not found. Available columns: {available}."
                )
            tests.append(_condition_test(condition, position))
        groups = _split(tests, self.joins)
        negate = self.negate

        def matches(row: Sequence[CellValue]) -> bool:
            result = any(all(test(row) for test in group) for group in groups)
            return result != negate

        return matches


def canonical(value: CellValue) -> str | None:
    """A cell value as the text used by ``IN`` lists (``None`` for empty)."""
    if value is None:
        return None
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else repr(value)
    return value if value.strip() else None


def _split(tests: list[RowTest], joins: Sequence[Join]) -> list[list[RowTest]]:
    """Group the tests into runs joined by AND; the runs are joined by OR."""
    groups = [[tests[0]]]
    for join, test in zip(joins, tests[1:]):
        if join is Join.OR:
            groups.append([test])
        else:
            groups[-1].append(test)
    return groups


def _resolve(name: str, columns: Sequence[str]) -> int | None:
    """Index of a column: exact name first, else the only one ignoring case."""
    if name in columns:
        return list(columns).index(name)
    lowered = [i for i, c in enumerate(columns) if c.casefold() == name.casefold()]
    return lowered[0] if len(lowered) == 1 else None


def _condition_test(condition: Condition, position: int | None) -> RowTest:
    """Make the test of one condition for a column position."""
    check = _check(condition)
    negate = condition.negate

    def test(row: Sequence[CellValue]) -> bool:
        cell = None if position is None else row[position]
        return check(cell) != negate

    return test


def _check(condition: Condition) -> Callable[[CellValue], bool]:
    """The plain test of a condition, before any negation."""
    op = condition.op
    values = condition.values
    if op is Op.EMPTY:
        return lambda cell: canonical(cell) is None
    if op is Op.IN:
        wanted = set(values)
        return lambda cell: canonical(cell) in wanted
    if op is Op.CONTAINS:
        needle = (values[0] or "").casefold() if values else ""

        def contains(cell: CellValue) -> bool:
            text = canonical(cell)
            return text is not None and needle in text.casefold()

        return contains
    if op is Op.RANGE:
        low, high = (tuple(values) + ("", ""))[:2]

        def in_range(cell: CellValue) -> bool:
            if canonical(cell) is None:
                return False
            if low:
                order = _order(cell, low)
                if order is None or order < 0:
                    return False
            if high:
                order = _order(cell, high)
                if order is None or order > 0:
                    return False
            return True

        return in_range
    operand = (values[0] if values else "") or ""
    return lambda cell: _compare(op, cell, operand)


def _compare(op: Op, cell: CellValue, operand: str) -> bool:
    """Apply a comparison; an empty cell never matches."""
    if canonical(cell) is None:
        return False
    if op is Op.EQUALS:
        return _equal(cell, operand)
    order = _order(cell, operand)
    if order is None:
        return False
    if op is Op.GREATER:
        return order > 0
    if op is Op.GREATER_EQUAL:
        return order >= 0
    if op is Op.LESS:
        return order < 0
    return order <= 0


def _equal(cell: CellValue, operand: str) -> bool:
    """Equality: numbers as numbers, booleans as booleans, text ignoring case."""
    if isinstance(cell, bool):
        return _boolean(operand) is cell
    if isinstance(cell, (int, float)):
        number = _number(operand)
        return number is not None and float(cell) == number
    return str(cell).strip().casefold() == operand.strip().casefold()


def _order(cell: CellValue, operand: str) -> int | None:
    """Compare a cell with the typed operand: negative, zero, positive or ``None``."""
    if isinstance(cell, bool):
        flag = _boolean(operand)
        return None if flag is None else int(cell) - int(flag)
    if isinstance(cell, (int, float)):
        number = _number(operand)
        return None if number is None else _sign(float(cell) - number)
    text = str(cell).strip()
    left, right = _number(text), _number(operand)
    if right is not None:
        # A typed number is only compared with numbers, never with other text.
        return None if left is None else _sign(left - right)
    first, second = text.casefold(), operand.strip().casefold()
    return (first > second) - (first < second)


def _sign(value: float) -> int:
    """-1, 0 or 1."""
    return (value > 0) - (value < 0)


def _number(text: str) -> float | None:
    """A typed number (a decimal comma is accepted), or ``None``."""
    cleaned = text.strip().replace(" ", "")
    if cleaned.count(",") == 1 and "." not in cleaned:
        cleaned = cleaned.replace(",", ".")
    try:
        number = float(cleaned)
    except ValueError:
        return None
    return number if number == number and abs(number) != float("inf") else None


def _boolean(text: str) -> bool | None:
    """A typed truth value, or ``None``."""
    word = text.strip().casefold()
    if word in ("true", "yes", "1", "igen"):
        return True
    if word in ("false", "no", "0", "nem"):
        return False
    return None
