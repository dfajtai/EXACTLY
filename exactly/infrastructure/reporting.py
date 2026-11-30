"""Report output: turns a DiffResult into text.

Pure formatting, no I/O. Writing the text somewhere is the caller's job.
"""

from __future__ import annotations

import json
from collections.abc import Sequence

from exactly.domain.models import (
    CellValue,
    Change,
    ChangeKind,
    DatasetLog,
    DiffResult,
    HistoryEntry,
    Key,
    RowHistory,
    SnapshotInfo,
)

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


def format_log(logs: Sequence[DatasetLog], details: bool = False) -> str:
    """Render datasets and their snapshots as a table per dataset.

    Args:
        logs: Datasets to show.
        details: Also list size, hashes and document properties of every
            snapshot.

    Returns:
        The listing, ending with a newline.
    """
    blocks = []
    for log in logs:
        header = f"Dataset '{log.name}' (key: {', '.join(log.key_columns)})"
        if not log.snapshots:
            blocks.append(f"{header}\n  no snapshots")
            continue
        rows = [
            (
                f"#{s.seq}",
                s.taken_at,
                str(s.row_count),
                s.label or "-",
                s.source.name,
                s.source.properties.last_modified_by or "-",
            )
            for s in log.snapshots
        ]
        titles = ("Snap", "Taken (UTC)", "Rows", "Label", "File", "Saved by")
        count = len(titles)
        widths = [max(len(titles[i]), *(len(r[i]) for r in rows)) for i in range(count)]
        lines = [header]
        for cells in [titles, *rows]:
            padded = [
                cells[i].rjust(widths[i]) if i in (0, 2) else cells[i].ljust(widths[i])
                for i in range(count)
            ]
            lines.append("  " + "  ".join(padded).rstrip())
        if details:
            for snapshot in log.snapshots:
                lines += ["", *_describe_snapshot(snapshot)]
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + "\n"


def _describe_snapshot(snapshot: SnapshotInfo) -> list[str]:
    """Detail lines for one snapshot. Blank properties are left out."""
    source = snapshot.source
    props = source.properties
    lines = [
        f"  #{snapshot.seq} details",
        f"    File:        {source.name}, {source.size} bytes, modified {source.modified_at}",
        f"    File SHA-256:    {source.sha256}",
        f"    Content SHA-256: {source.content_sha256}",
    ]
    optional = (
        ("Created by", _by_and_when(props.creator, props.created)),
        ("Saved by", _by_and_when(props.last_modified_by, props.modified)),
        ("Title", props.title),
        ("Keywords", props.keywords),
    )
    lines += [f"    {name + ':':<12} {value}" for name, value in optional if value]
    return lines


def _by_and_when(person: str | None, when: str | None) -> str | None:
    """Combine a person and a time, either of which may be missing."""
    parts = [part for part in (person, when) if part]
    return ", ".join(parts) if parts else None


def format_history(history: RowHistory) -> str:
    """Render the history of one row, oldest snapshot first.

    Args:
        history: The row's history.

    Returns:
        The report, ending with a newline.
    """
    shown = ", ".join(f"{k}={v}" for k, v in zip(history.key_columns, history.key_text))
    lines = [f"History of {shown} in dataset '{history.dataset}'"]
    for entry in history.entries:
        snapshot = entry.snapshot
        label = snapshot.label or "-"
        saved = _by_and_when(
            snapshot.source.properties.last_modified_by, snapshot.source.properties.modified
        )
        suffix = f"  (saved by {saved})" if saved else ""
        lines += [
            "",
            f"#{snapshot.seq}  {snapshot.taken_at}  {label}  {snapshot.source.name}{suffix}",
        ]
        lines += [f"    {text}" for text in _describe_entry(entry, history.key_columns)]
    return "\n".join(lines) + "\n"


def _describe_entry(entry: HistoryEntry, key_columns: tuple[str, ...]) -> list[str]:
    """Lines that say what happened to the row in one snapshot."""
    lines: list[str] = []
    for problem in entry.key_problems:
        reason = "empty" if problem.reason == "empty" else "duplicated"
        lines.append(f"! key {reason} in this snapshot; row excluded from the comparison")
    for change in entry.changes:
        if change.kind is ChangeKind.ADDED:
            values = [
                f"{name}={format_value(value)}"
                for name, value in change.row
                if name not in key_columns
            ]
            lines.append("+ appeared" + (": " + ", ".join(values) if values else ""))
        elif change.kind is ChangeKind.REMOVED:
            lines.append("- removed")
        else:
            lines.append(
                f"{change.column}: {format_value(change.old)} -> {format_value(change.new)}"
            )
    if not lines:
        lines.append("(unchanged)")
    return lines
