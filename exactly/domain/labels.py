"""Readable names for rows: the values of chosen columns instead of a bare key.

A key such as ``E004`` says little to a reader; a label such as
``Dénes Tóth · Finance`` does. Pure logic, no I/O.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence

from exactly.domain.models import CellValue, Key, Table

SEPARATOR = " · "


def label_text(
    columns: Sequence[str], row: Sequence[CellValue], label_columns: Sequence[str]
) -> str:
    """The values of the label columns of one row, joined; empty values are skipped.

    Returns:
        The label, or an empty string if no label column has a value in the row.
    """
    parts: list[str] = []
    for name in label_columns:
        if name not in columns:
            continue
        value = row[columns.index(name)]
        if value is None or value == "":
            continue
        parts.append(str(value))
    return SEPARATOR.join(parts)


def display_name(key_text: str, label: str) -> str:
    """A row as ``label (key)``, or the key alone when there is no label."""
    return f"{label} ({key_text})" if label else key_text


def row_labels(
    table: Table,
    key_columns: Sequence[str],
    label_columns: Sequence[str],
    wanted: Collection[Key] | None = None,
) -> dict[Key, str]:
    """The label of each row by its key (rows with an empty label are left out).

    Args:
        table: The table to read.
        key_columns: The columns that make the key.
        label_columns: The columns that make the label.
        wanted: If given, only these keys are looked up.
    """
    if not label_columns or any(k not in table.columns for k in key_columns):
        return {}
    at = [table.columns.index(k) for k in key_columns]
    found: dict[Key, str] = {}
    for row in table.rows:
        key = tuple(row[i] for i in at)
        if wanted is not None and key not in wanted:
            continue
        text = label_text(table.columns, row, label_columns)
        if text:
            found[key] = text
    return found
