"""Report output: turns a DiffResult into text.

Pure formatting, no I/O. Writing the text somewhere is the caller's job.
"""

from __future__ import annotations

import json

from exactly.domain.models import CellValue, Change, ChangeKind, DiffResult, Key

EMPTY = "<empty>"


def format_text(result: DiffResult, old_label: str, new_label: str) -> str:
    """Render a diff as plain text for the console or a ``.txt`` file.

    Args:
        result: The comparison to describe.
        old_label: Name shown for the old version, for example a file name.
        new_label: Name shown for the new version.

    Returns:
        The report, ending with a newline.
    """
    added = [c for c in result.changes if c.kind is ChangeKind.ADDED]
    removed = [c for c in result.changes if c.kind is ChangeKind.REMOVED]
    modified = [c for c in result.changes if c.kind is ChangeKind.MODIFIED]
    modified_rows = _group_by_key(modified)

    lines = [
        f"Comparing {old_label} -> {new_label}",
        f"Key: {', '.join(result.key_columns)}",
        "",
        (
            f"Summary: {len(added)} added, {len(removed)} removed, "
            f"{len(modified_rows)} modified rows ({len(modified)} cells), "
            f"{result.unchanged_rows} unchanged"
        ),
    ]

    if result.added_columns or result.removed_columns:
        lines += ["", "Columns:"]
        lines += [f"  + {name}" for name in result.added_columns]
        lines += [f"  - {name}" for name in result.removed_columns]

    if added:
        lines += ["", "Added rows:"]
        lines += [f"  + {_describe_row(result.key_columns, c)}" for c in added]

    if removed:
        lines += ["", "Removed rows:"]
        lines += [f"  - {_describe_row(result.key_columns, c)}" for c in removed]

    if modified_rows:
        lines += ["", "Modified rows:"]
        for key, cells in modified_rows:
            lines.append(f"  ~ {format_key(result.key_columns, key)}")
            lines += [
                f"      {c.column}: {format_value(c.old)} -> {format_value(c.new)}" for c in cells
            ]

    if result.key_problems:
        lines += ["", "Rows excluded from the comparison:"]
        for problem in result.key_problems:
            reason = "empty key" if problem.reason == "empty" else "duplicate key"
            lines.append(
                f"  ! {problem.side} file, data row {problem.row_number}: {reason}"
                f" ({format_key(result.key_columns, problem.key)})"
            )

    if not result.has_differences and not result.key_problems:
        lines += ["", "No differences."]

    return "\n".join(lines) + "\n"


def format_value(value: CellValue) -> str:
    """Show a cell value unambiguously: text in quotes, blanks as ``<empty>``."""
    if value is None:
        return EMPTY
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def format_key(key_columns: tuple[str, ...], key: Key) -> str:
    """Show a key as ``Column=value`` pairs."""
    return ", ".join(f"{name}={format_value(value)}" for name, value in zip(key_columns, key))


def _describe_row(key_columns: tuple[str, ...], change: Change) -> str:
    """One line for an added or removed row: its key, then its other cells."""
    others = [
        f"{name}={format_value(value)}" for name, value in change.row if name not in key_columns
    ]
    head = f"[{format_key(key_columns, change.key)}]"
    return f"{head} {', '.join(others)}" if others else head


def _group_by_key(changes: list[Change]) -> list[tuple[Key, list[Change]]]:
    """Group per-cell changes by row, keeping the order of first appearance."""
    groups: dict[Key, list[Change]] = {}
    for change in changes:
        groups.setdefault(change.key, []).append(change)
    return list(groups.items())
