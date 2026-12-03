"""Report output: turns results into text or HTML.

Pure formatting, no I/O. Writing the text somewhere is the caller's job.
"""

from __future__ import annotations

import html
import json
from collections.abc import Mapping, Sequence

from exactly.domain.catalog import CatalogEntry, EntryResult
from exactly.domain.definition import ColumnRole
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
from exactly.domain.suggest import TableSuggestion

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
        *(
            [f"Ignored columns: {', '.join(result.ignored_columns)}"]
            if result.ignored_columns
            else []
        ),
        *([f"Filter: {result.where}"] if result.where else []),
        *(
            [
                "Computed by formulas (results, not typed values): "
                + ", ".join(result.formula_columns)
            ]
            if result.formula_columns
            else []
        ),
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
        lines += [f"  + {_describe_row(result.key_columns, c, result.labels)}" for c in added]

    if removed:
        lines += ["", "Removed rows:"]
        lines += [f"  - {_describe_row(result.key_columns, c, result.labels)}" for c in removed]

    if modified_rows:
        lines += ["", "Modified rows:"]
        for key, cells in modified_rows:
            name = result.labels.get(key)
            lines.append(
                f"  ~ {format_key(result.key_columns, key)}" + (f"  ({name})" if name else "")
            )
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


_HTML_STYLE = """
:root { color-scheme: light dark; --add: #1a7f37; --del: #cf222e; --mod: #9a6700;
  --add-bg: #dafbe1; --del-bg: #ffebe9; --mod-bg: #fff8c5; --line: #d0d7de; --muted: #6e7781;
  --head: #f6f8fa; }
@media (prefers-color-scheme: dark) { :root { --add: #3fb950; --del: #f85149; --mod: #d29922;
  --add-bg: #12261e; --del-bg: #2d1214; --mod-bg: #2b2210; --line: #30363d; --muted: #8b949e;
  --head: #161b22; } }
body { font: 14px/1.5 system-ui, sans-serif; margin: 2rem auto; max-width: 70rem; padding: 0 1rem; }
h1 { font-size: 1.4rem; } h2 { font-size: 1.1rem; margin-top: 2rem; }
table { border-collapse: collapse; margin: .5rem 0; }
th, td { border: 1px solid var(--line); padding: .25rem .6rem; text-align: left;
vertical-align: top; }
th { background: var(--head); }
.key { font-weight: 600; } .muted { color: var(--muted); }
.add { background: var(--add-bg); } .del { background: var(--del-bg); }
.mod { background: var(--mod-bg); }
.old { color: var(--del); text-decoration: line-through; } .new { color: var(--add);
font-weight: 600; }
.summary span { margin-right: 1rem; font-weight: 600; }
.summary .a { color: var(--add); } .summary .r { color: var(--del); }
.summary .m { color: var(--mod); }
"""


def format_html(result: DiffResult, old_label: str, new_label: str) -> str:
    """Render a diff as one self-contained HTML page.

    Changed cells are highlighted: old values struck through in red, new
    values in green. Added rows are green, removed rows red. The page has no
    scripts and no external resources, so it can be mailed or archived.

    Args:
        result: The comparison to describe.
        old_label: Name shown for the old version.
        new_label: Name shown for the new version.

    Returns:
        The complete HTML document, ending with a newline.
    """
    added = [c for c in result.changes if c.kind is ChangeKind.ADDED]
    removed = [c for c in result.changes if c.kind is ChangeKind.REMOVED]
    modified = [c for c in result.changes if c.kind is ChangeKind.MODIFIED]
    modified_rows = _group_by_key(modified)
    esc = html.escape
    title = f"{old_label} \u2192 {new_label}"

    body = [
        f"<h1>{esc(title)}</h1>",
        f"<p class='muted'>Key: {esc(', '.join(result.key_columns))}"
        + (
            f"<br>Ignored columns: {esc(', '.join(result.ignored_columns))}"
            if result.ignored_columns
            else ""
        )
        + (
            f"<br>Computed by formulas (results, not typed values): "
            f"{esc(', '.join(result.formula_columns))}"
            if result.formula_columns
            else ""
        )
        + "</p>",
        "<p class='summary'>"
        f"<span class='a'>{len(added)} added</span>"
        f"<span class='r'>{len(removed)} removed</span>"
        f"<span class='m'>{len(modified_rows)} modified rows ({len(modified)} cells)</span>"
        f"<span class='muted'>{result.unchanged_rows} unchanged</span></p>",
    ]

    if result.added_columns or result.removed_columns:
        items = [f"<li class='add'>+ {esc(n)}</li>" for n in result.added_columns]
        items += [f"<li class='del'>- {esc(n)}</li>" for n in result.removed_columns]
        body += ["<h2>Columns</h2>", f"<ul>{''.join(items)}</ul>"]

    if added:
        body += [
            "<h2>Added rows</h2>",
            _html_rows(added, "add", result.key_columns, result.labels),
        ]
    if removed:
        body += [
            "<h2>Removed rows</h2>",
            _html_rows(removed, "del", result.key_columns, result.labels),
        ]
    if modified_rows:
        body += [
            "<h2>Modified rows</h2>",
            _html_modified(modified_rows, result.key_columns, result.labels),
        ]

    if result.key_problems:
        items = []
        for problem in result.key_problems:
            reason = "empty key" if problem.reason == "empty" else "duplicate key"
            text = (
                f"{problem.side} file, data row {problem.row_number}: {reason} "
                f"({format_key(result.key_columns, problem.key)})"
            )
            items.append(f"<li>{esc(text)}</li>")
        body += ["<h2>Rows excluded from the comparison</h2>", f"<ul>{''.join(items)}</ul>"]

    if not result.has_differences and not result.key_problems:
        body.append("<p>No differences.</p>")

    return (
        "<!DOCTYPE html>\n<html lang='en'>\n<head>\n<meta charset='utf-8'>\n"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>\n"
        f"<title>{esc(title)}</title>\n<style>{_HTML_STYLE}</style>\n</head>\n<body>\n"
        + "\n".join(body)
        + "\n</body>\n</html>\n"
    )


def _html_value(value: CellValue) -> str:
    """Escaped cell value; blanks are shown as a muted ``<empty>``."""
    if value is None:
        return f"<span class='muted'>{html.escape(EMPTY)}</span>"
    return html.escape(format_value(value))


def _html_rows(
    changes: list[Change],
    css: str,
    key_columns: tuple[str, ...],
    labels: Mapping[Key, str] | None = None,
) -> str:
    """Table of whole rows (added or removed), key columns first, then the name if any."""
    names: list[str] = list(key_columns)
    for change in changes:
        names += [n for n, _ in change.row if n not in names]
    named = bool(labels)
    head = ("<th>Name</th>" if named else "") + "".join(f"<th>{html.escape(n)}</th>" for n in names)
    lines = []
    for change in changes:
        values = dict(change.row)
        cells = "".join(
            f"<td class='{'key' if n in key_columns else ''}'>{_html_value(values.get(n))}</td>"
            for n in names
        )
        name = f"<td>{html.escape((labels or {}).get(change.key, ''))}</td>" if named else ""
        lines.append(f"<tr class='{css}'>{name}{cells}</tr>")
    return f"<table><tr>{head}</tr>{''.join(lines)}</table>"


def _html_modified(
    rows: list[tuple[Key, list[Change]]],
    key_columns: tuple[str, ...],
    labels: Mapping[Key, str] | None = None,
) -> str:
    """Table of modified rows: key columns, the name if any, every column that changed."""
    changed: list[str] = []
    for _, cells in rows:
        changed += [c.column for c in cells if c.column and c.column not in changed]
    names = [*key_columns, *changed]
    named = bool(labels)
    head = ("<th>Name</th>" if named else "") + "".join(f"<th>{html.escape(n)}</th>" for n in names)
    lines = []
    for key, cells in rows:
        by_column = {c.column: c for c in cells}
        parts = [f"<td>{html.escape((labels or {}).get(key, ''))}</td>"] if named else []
        parts += [f"<td class='key'>{_html_value(value)}</td>" for value in key]
        for name in changed:
            change = by_column.get(name)
            if change is None:
                parts.append("<td class='muted'>&nbsp;</td>")
            else:
                parts.append(
                    f"<td class='mod'><span class='old'>{_html_value(change.old)}</span> "
                    f"&rarr; <span class='new'>{_html_value(change.new)}</span></td>"
                )
        lines.append(f"<tr>{''.join(parts)}</tr>")
    return f"<table><tr>{head}</tr>{''.join(lines)}</table>"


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


def _describe_row(
    key_columns: tuple[str, ...], change: Change, labels: Mapping[Key, str] | None = None
) -> str:
    """One line for an added or removed row: its key, its name if it has one, its other cells."""
    others = [
        f"{name}={format_value(value)}" for name, value in change.row if name not in key_columns
    ]
    head = f"[{format_key(key_columns, change.key)}]"
    name = (labels or {}).get(change.key)
    if name:
        head += f" ({name})"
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


def format_suggestion(suggestion: TableSuggestion, rows: int, saved_to: str) -> str:
    """Summarize a suggested definition: type, role and the reason per column.

    Args:
        suggestion: The suggestion to describe.
        rows: Number of data rows that were looked at.
        saved_to: Where the definition was saved, for the first line.

    Returns:
        The summary, ending with a newline.
    """
    columns = suggestion.columns
    titles = ("Column", "Type", "Role", "Why")
    table = [(s.column.name, s.column.type.value, s.column.role.value, s.reason) for s in columns]
    widths = [max(len(titles[i]), *(len(r[i]) for r in table)) for i in range(3)]
    lines = [f"Definition saved to {saved_to} ({len(columns)} columns, {rows} rows looked at)", ""]
    for cells in [titles, *table]:
        head = "  ".join(cells[i].ljust(widths[i]) for i in range(3))
        lines.append(f"  {head}  {cells[3]}")
    lines.append("")
    keys = [s.column.name for s in columns if s.column.role is ColumnRole.KEY]
    if keys:
        lines.append(f"Key: {', '.join(keys)}")
    elif suggestion.key_candidates:
        lines.append(
            "No key chosen. Columns with unique values: "
            + ", ".join(suggestion.key_candidates)
            + '. Set "role": "key" on the right one.'
        )
    else:
        lines.append("No key chosen: no column has unique, non-empty values. Use a composite key.")
    lines.append("Review the file, then use it with --definition.")
    return "\n".join(lines) + "\n"


def format_catalog(rows: Sequence[tuple[CatalogEntry, str]]) -> str:
    """List catalog entries with their status."""
    if not rows:
        return "The catalog is empty.\n"
    lines = []
    for entry, status in rows:
        lines.append(f"{entry.id:>3}  {status:<9}  {entry.name}")
        lines.append(f"       file:    {entry.source_path}")
        lines.append(f"       project: {entry.project_path}")
        if entry.definition_path:
            lines.append(f"       definition: {entry.definition_path}")
        seen = [
            f"{label} {value}"
            for label, value in (
                ("dataset", entry.dataset),
                ("snapshot", entry.last_snapshot),
                ("owner", entry.owner),
                ("checked", entry.last_checked),
            )
            if value is not None
        ]
        if seen:
            lines.append(f"       {', '.join(seen)}")
        if entry.note:
            lines.append(f"       note: {entry.note}")
    return "\n".join(lines) + "\n"


def format_batch(results: Sequence[EntryResult]) -> str:
    """Summarize a batch run: one line per entry, then counts by status."""
    if not results:
        return "No catalog entries to process.\n"
    lines = [f"{r.entry_id:>3}  {r.status:<12}  {r.name}  {r.message}".rstrip() for r in results]
    counts: dict[str, int] = {}
    for result in results:
        counts[result.status] = counts.get(result.status, 0) + 1
    lines.append("")
    lines.append("Summary: " + ", ".join(f"{n} {status}" for status, n in sorted(counts.items())))
    return "\n".join(lines) + "\n"
