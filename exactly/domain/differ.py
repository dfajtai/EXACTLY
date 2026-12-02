"""Key-based comparison of two tables.

Rows are matched by the values of the key columns, never by position, so
inserted or re-sorted rows are not reported as changes. Pure logic: no files,
no console, no logging configuration.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Collection, Sequence

from exactly.domain.filters import Filter
from exactly.domain.models import (
    CellValue,
    Change,
    ChangeKind,
    DiffResult,
    Key,
    KeyProblem,
    Table,
)
from exactly.errors import InputError

# Excel stores doubles; arithmetic noise such as 0.1 + 0.2 - 0.3 is not a change.
DEFAULT_REL_TOL = 1e-9
DEFAULT_ABS_TOL = 1e-12


def diff_tables(
    old: Table,
    new: Table,
    key_columns: Sequence[str],
    rel_tol: float = DEFAULT_REL_TOL,
    abs_tol: float = DEFAULT_ABS_TOL,
    where: Filter | None = None,
    ignore: Collection[str] = (),
) -> DiffResult:
    """Compare two tables and describe what changed.

    Only columns present in both tables are compared cell by cell. Columns
    present in one table only are reported as schema changes. Key values are
    compared exactly, so ``1`` and ``"1"`` are different keys.

    Rows whose key is blank, and rows whose key occurs more than once on
    either side, are excluded from both sides and listed in
    ``DiffResult.key_problems``. They are never silently merged.

    Args:
        old: The older table.
        new: The newer table.
        key_columns: Column names that together identify a row.
        rel_tol: Relative tolerance for comparing numbers.
        abs_tol: Absolute tolerance for comparing numbers close to zero.
        where: Only report rows that match this filter. An added row is judged
            by its new values, a removed row by its old values and a modified
            row by either version, so a row that moved out of the filter is
            still shown. Rows that do not match are not counted as unchanged.
        ignore: Columns left out of the comparison (they may still be used
            by the filter).

    Returns:
        The differences. Changes are ordered by the row order of ``new``
        (added and modified rows), followed by removed rows in the order of
        ``old``. Modified cells follow the column order of ``new``.

    Raises:
        InputError: If no key column is given, a key column is repeated, a
            key column is missing from either table, or the filter refers to
            a column that neither table has.
    """
    keys = check_key_columns(key_columns)
    active = where if where is not None and not where.is_empty else None
    old_test = new_test = None
    if active is not None:
        missing = active.unknown_columns(old.columns + new.columns)
        if missing:
            listed = ", ".join(f"'{c}'" for c in missing)
            raise InputError(f"Filter column not found in either file: {listed}.")
        old_test = active.compile(old.columns, lenient=True)
        new_test = active.compile(new.columns, lenient=True)
    old_index, old_problems = index_rows(old, keys, "old")
    new_index, new_problems = index_rows(new, keys, "new")

    unusable = _keys_with_problems(old_problems) | _keys_with_problems(new_problems)
    for key in unusable:
        old_index.pop(key, None)
        new_index.pop(key, None)

    old_pos = {name: i for i, name in enumerate(old.columns)}
    new_pos = {name: i for i, name in enumerate(new.columns)}
    skipped = set(ignore)
    shared = tuple(n for n in new.columns if n in old_pos and n not in skipped)

    changes: list[Change] = []
    unchanged = 0
    for key, new_row in new_index.items():
        old_row = old_index.get(key)
        if new_test is not None and old_test is not None:
            shown = new_test(new_row) or (old_row is not None and old_test(old_row))
            if not shown:
                continue
        if old_row is None:
            changes.append(
                Change(ChangeKind.ADDED, key, row=_pairs(new.columns, new_row)),
            )
            continue
        cell_changes = [
            Change(
                ChangeKind.MODIFIED,
                key,
                column=name,
                old=old_row[old_pos[name]],
                new=new_row[new_pos[name]],
            )
            for name in shared
            if not values_equal(old_row[old_pos[name]], new_row[new_pos[name]], rel_tol, abs_tol)
        ]
        if cell_changes:
            changes.extend(cell_changes)
        else:
            unchanged += 1

    for key, old_row in old_index.items():
        if key not in new_index:
            if old_test is not None and not old_test(old_row):
                continue
            changes.append(
                Change(ChangeKind.REMOVED, key, row=_pairs(old.columns, old_row)),
            )

    return DiffResult(
        key_columns=keys,
        changes=tuple(changes),
        added_columns=tuple(n for n in new.columns if n not in old_pos and n not in skipped),
        removed_columns=tuple(n for n in old.columns if n not in new_pos and n not in skipped),
        key_problems=tuple(old_problems + new_problems),
        unchanged_rows=unchanged,
        where=active.describe() if active is not None else None,
    )


def values_equal(
    left: CellValue,
    right: CellValue,
    rel_tol: float = DEFAULT_REL_TOL,
    abs_tol: float = DEFAULT_ABS_TOL,
) -> bool:
    """Compare two normalized cell values.

    ``None`` equals only ``None``. Booleans equal only booleans (``True`` is
    not ``1``). Numbers are compared with tolerance. Everything else is
    compared exactly.

    Args:
        left: First value.
        right: Second value.
        rel_tol: Relative tolerance for numbers.
        abs_tol: Absolute tolerance for numbers.

    Returns:
        ``True`` if the values count as the same.
    """
    if left is None or right is None:
        return left is right
    if isinstance(left, bool) or isinstance(right, bool):
        return isinstance(left, bool) and isinstance(right, bool) and left == right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return left == right or math.isclose(left, right, rel_tol=rel_tol, abs_tol=abs_tol)
    return left == right


def check_key_columns(key_columns: Sequence[str]) -> tuple[str, ...]:
    """Validate a list of key column names.

    Args:
        key_columns: Names given by the user.

    Returns:
        The names as a tuple.

    Raises:
        InputError: If the list is empty or contains a name twice.
    """
    keys = tuple(key_columns)
    if not keys:
        raise InputError("At least one key column is required.")
    repeated = sorted({name for name in keys if keys.count(name) > 1})
    if repeated:
        listed = ", ".join(f"'{name}'" for name in repeated)
        raise InputError(f"Key column given more than once: {listed}.")
    return keys


def key_positions(table: Table, key_columns: tuple[str, ...], side: str) -> list[int]:
    """Find the column index of every key column.

    Args:
        table: The table that must contain the key columns.
        key_columns: Key column names.
        side: ``"old"`` or ``"new"``, used in the error message.

    Returns:
        Column indexes in the order of ``key_columns``.

    Raises:
        InputError: If a key column is missing, listing the available ones.
    """
    positions: list[int] = []
    for name in key_columns:
        if name not in table.columns:
            available = ", ".join(f"'{c}'" for c in table.columns)
            raise InputError(
                f"Key column '{name}' not found in the {side} file. Available columns: {available}."
            )
        positions.append(table.columns.index(name))
    return positions


def index_rows(
    table: Table, key_columns: tuple[str, ...], side: str
) -> tuple[dict[Key, tuple[CellValue, ...]], list[KeyProblem]]:
    """Map key to row and collect rows with unusable keys.

    Args:
        table: The table to index.
        key_columns: Key column names.
        side: ``"old"`` or ``"new"``.

    Returns:
        The index, in table order, containing only rows with a usable key
        (a duplicated key is kept once here and removed by the caller), and
        the list of problems found.

    Raises:
        InputError: If a key column is missing.
    """
    positions = key_positions(table, key_columns, side)

    keyed = [(tuple(row[p] for p in positions), row) for row in table.rows]
    counts = Counter(key for key, _ in keyed if None not in key)

    index: dict[Key, tuple[CellValue, ...]] = {}
    problems: list[KeyProblem] = []
    for number, (key, row) in enumerate(keyed, start=1):
        if None in key:
            problems.append(KeyProblem(side, number, key, "empty"))
        elif counts[key] > 1:
            problems.append(KeyProblem(side, number, key, "duplicate"))
            index.setdefault(key, row)
        else:
            index[key] = row
    return index, problems


def _keys_with_problems(problems: list[KeyProblem]) -> set[Key]:
    """Keys that must be excluded from both sides."""
    return {p.key for p in problems if p.reason == "duplicate"}


def _pairs(
    columns: tuple[str, ...], row: tuple[CellValue, ...]
) -> tuple[tuple[str, CellValue], ...]:
    """Pair column names with the values of one row."""
    return tuple(zip(columns, row))
