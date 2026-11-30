"""Suggest a table definition from the values of a table.

The suggestion depends on the values only, so it is deterministic and easy to
test. It is a starting point for the user, who confirms or edits it; every
suggestion carries a reason and sample values. Pure logic, no I/O.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

from exactly.domain.definition import ColumnDef, ColumnRole, ColumnType
from exactly.domain.models import CellValue, Table

_DATE_TEXT = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DATETIME_TEXT = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?$")

# Whole numbers this long are identifiers (tax id, account number), not amounts.
IDENTIFIER_DIGITS = 10
_VOLATILE_MIN_ROWS = 3
_SAMPLE_COUNT = 3


@dataclass(frozen=True)
class ColumnSuggestion:
    """Suggested definition of one column.

    Attributes:
        column: The suggested type and role.
        confidence: Share of the non-empty values that fit the type (0 to 1).
        reason: One sentence that says why.
        samples: A few example values.
    """

    column: ColumnDef
    confidence: float
    reason: str
    samples: tuple[CellValue, ...]


@dataclass(frozen=True)
class TableSuggestion:
    """Suggested definitions for all columns of a table.

    Attributes:
        columns: One suggestion per column, in table order.
        key_candidates: Columns whose values are unique and never empty. The
            key is only filled in when there is exactly one candidate.
    """

    columns: tuple[ColumnSuggestion, ...]
    key_candidates: tuple[str, ...]


def suggest_table(table: Table) -> TableSuggestion:
    """Suggest a type and role for every column.

    Args:
        table: A table with normalized values.

    Returns:
        The suggestions and the key candidates.
    """
    candidates = tuple(name for index, name in enumerate(table.columns) if _is_unique(table, index))
    key = candidates[0] if len(candidates) == 1 else None

    suggestions: list[ColumnSuggestion] = []
    for index, name in enumerate(table.columns):
        values = [row[index] for row in table.rows if row[index] is not None]
        suggestion = _suggest_column(name, values)
        if name == key:
            suggestion = ColumnSuggestion(
                ColumnDef(name, suggestion.column.type, ColumnRole.KEY),
                suggestion.confidence,
                suggestion.reason + " The only column with unique, non-empty values: key.",
                suggestion.samples,
            )
        suggestions.append(suggestion)
    return TableSuggestion(tuple(suggestions), candidates)


def classify(value: CellValue) -> str:
    """Name the kind of a normalized, non-empty value."""
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "decimal"
    if value is not None and _DATE_TEXT.match(value):
        return "date"
    if value is not None and _DATETIME_TEXT.match(value):
        return "datetime"
    return "text"


def _suggest_column(name: str, values: list[CellValue]) -> ColumnSuggestion:
    """Suggest type and role for one column from its non-empty values."""
    samples = tuple(dict.fromkeys(values))[:_SAMPLE_COUNT]
    if not values:
        return ColumnSuggestion(ColumnDef(name), 1.0, "The column is empty.", samples)

    counts = Counter(classify(v) for v in values)
    kinds = set(counts)
    total = len(values)

    if kinds == {"integer"} and all(
        len(str(abs(int(_as_int(v))))) >= IDENTIFIER_DIGITS for v in values
    ):
        return ColumnSuggestion(
            ColumnDef(name, ColumnType.TEXT),
            1.0,
            f"Whole numbers of {IDENTIFIER_DIGITS}+ digits look like an identifier.",
            samples,
        )
    if len(kinds) == 1:
        kind = next(iter(kinds))
        column = ColumnDef(name, ColumnType(kind))
        reason = f"All {total} values are {kind}."
        if kind in ("date", "datetime") and total >= _VOLATILE_MIN_ROWS and len(set(values)) == 1:
            return ColumnSuggestion(
                ColumnDef(name, column.type, ColumnRole.IGNORE),
                1.0,
                f"Every row has the same {kind} ({values[0]}); looks like a 'today' column.",
                samples,
            )
        return ColumnSuggestion(column, 1.0, reason, samples)
    if kinds == {"integer", "decimal"}:
        return ColumnSuggestion(
            ColumnDef(name, ColumnType.DECIMAL), 1.0, "Whole and decimal numbers.", samples
        )
    if kinds == {"date", "datetime"}:
        return ColumnSuggestion(
            ColumnDef(name, ColumnType.DATETIME), 1.0, "Dates and date-times.", samples
        )

    kind, majority = counts.most_common(1)[0]
    listing = ", ".join(f"{n} {k}" for k, n in counts.most_common())
    return ColumnSuggestion(
        ColumnDef(name, ColumnType.MIXED),
        majority / total,
        f"Mixed values ({listing}); kept as is.",
        samples,
    )


def _is_unique(table: Table, index: int) -> bool:
    """Whether a column could be a key: text or whole numbers, filled and never repeated."""
    if not table.rows:
        return False
    values = [row[index] for row in table.rows]
    if None in values or len(set(values)) != len(values):
        return False
    # Dates, decimals and flags are not sensible keys even when they happen to be unique.
    return all(classify(v) in ("text", "integer") for v in values)


def _as_int(value: CellValue) -> int:
    """Narrow a value known to be an integer."""
    assert isinstance(value, int)
    return value
