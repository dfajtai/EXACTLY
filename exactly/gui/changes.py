"""A comparison turned into rows for the changes view, without widgets."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass

from exactly.domain.models import CellValue, Change, ChangeKind, DiffResult, Key
from exactly.infrastructure.reporting import format_key, format_value

SUMMARY_VALUES = 4
FORMULA = "ƒ"  # marks columns computed by formulas


@dataclass(frozen=True)
class CellNode:
    """One cell of a changed row.

    Attributes:
        column: Column name.
        old: Previous value as text (empty for an added row).
        new: New value as text (empty for a removed row).
        computed: Whether the column holds formulas, so the values are results.
    """

    column: str
    old: str
    new: str
    computed: bool = False

    @property
    def label(self) -> str:
        """The column name, marked when the cells are computed by formulas."""
        return f"{self.column}  {FORMULA}" if self.computed else self.column


@dataclass(frozen=True)
class RowNode:
    """A changed row.

    Attributes:
        kind: Added, removed or modified.
        key: The key values as text.
        summary: A short description (the first values of an added or removed
            row, or the changed columns of a modified one).
        cells: The cells: all values of an added or removed row, only the
            changed cells of a modified one.
    """

    kind: ChangeKind
    key: str
    summary: str
    cells: tuple[CellNode, ...]


@dataclass(frozen=True)
class ChangeModel:
    """Everything the changes view shows.

    Attributes:
        key_columns: The columns that identify a row.
        rows: Changed rows in report order.
        added: Number of added rows.
        removed: Number of removed rows.
        modified: Number of modified rows.
        cells: Number of changed cells in modified rows.
        unchanged: Number of rows that did not change.
        added_columns: Columns that exist only in the new version.
        removed_columns: Columns that exist only in the old version.
        ignored_columns: Columns left out of the comparison on purpose.
        excluded: Rows left out because of an empty or duplicate key.
        where: Description of the row filter that was applied, if any.
        formula_columns: Compared columns computed by formulas (marked in the view).
    """

    key_columns: tuple[str, ...]
    rows: tuple[RowNode, ...]
    added: int
    removed: int
    modified: int
    cells: int
    unchanged: int
    added_columns: tuple[str, ...]
    removed_columns: tuple[str, ...]
    ignored_columns: tuple[str, ...]
    excluded: int
    where: str | None = None
    formula_columns: tuple[str, ...] = ()

    @property
    def has_differences(self) -> bool:
        """Whether anything differs, including columns added or removed."""
        return bool(self.rows or self.added_columns or self.removed_columns)


def build_model(result: DiffResult) -> ChangeModel:
    """Turn a comparison into rows for the view."""
    keys = result.key_columns
    rows: list[RowNode] = []
    modified_cells: dict[Key, list[Change]] = {}
    formulas = set(result.formula_columns)
    for change in result.changes:
        if change.kind is ChangeKind.MODIFIED:
            modified_cells.setdefault(change.key, []).append(change)
            continue
        added = change.kind is ChangeKind.ADDED
        cells = tuple(
            CellNode(
                column,
                "" if added else _cell_text(value),
                _cell_text(value) if added else "",
                column in formulas,
            )
            for column, value in change.row
        )
        summary = ", ".join(f"{c.column}={c.new or c.old}" for c in cells if c.column not in keys)
        rows.append(RowNode(change.kind, format_key(keys, change.key), _shorten(summary), cells))
    for key, changes in modified_cells.items():
        cells = tuple(
            CellNode(str(c.column), _cell_text(c.old), _cell_text(c.new), str(c.column) in formulas)
            for c in changes
        )
        rows.append(
            RowNode(
                ChangeKind.MODIFIED,
                format_key(keys, key),
                _shorten(", ".join(c.label for c in cells)),
                cells,
            )
        )
    order = {ChangeKind.ADDED: 0, ChangeKind.REMOVED: 1, ChangeKind.MODIFIED: 2}
    rows.sort(key=lambda r: order[r.kind])
    return ChangeModel(
        key_columns=keys,
        rows=tuple(rows),
        added=sum(1 for r in rows if r.kind is ChangeKind.ADDED),
        removed=sum(1 for r in rows if r.kind is ChangeKind.REMOVED),
        modified=sum(1 for r in rows if r.kind is ChangeKind.MODIFIED),
        cells=sum(len(r.cells) for r in rows if r.kind is ChangeKind.MODIFIED),
        unchanged=result.unchanged_rows,
        added_columns=result.added_columns,
        removed_columns=result.removed_columns,
        ignored_columns=result.ignored_columns,
        excluded=len(result.key_problems),
        where=result.where,
        formula_columns=result.formula_columns,
    )


def select_rows(
    model: ChangeModel,
    kinds: Collection[ChangeKind],
    text: str = "",
    limit: int = 1500,
) -> tuple[list[RowNode], int]:
    """Pick the rows to show.

    Args:
        model: The comparison.
        kinds: Which kinds of change to include.
        text: If not empty, only rows whose key, columns or values contain it
            (ignoring case).
        limit: How many rows to return at most.

    Returns:
        The rows to show (at most ``limit``) and how many rows matched in all.
    """
    needle = text.strip().lower()
    matched = [
        row for row in model.rows if row.kind in kinds and (not needle or _matches(row, needle))
    ]
    return matched[:limit], len(matched)


def _matches(row: RowNode, needle: str) -> bool:
    """Whether a row contains the text anywhere."""
    if needle in row.key.lower():
        return True
    return any(
        needle in cell.column.lower() or needle in cell.old.lower() or needle in cell.new.lower()
        for cell in row.cells
    )


def _cell_text(value: CellValue) -> str:
    """A cell value as text for a table (no quotes around text)."""
    text = format_value(value)
    return text[1:-1] if len(text) >= 2 and text[0] == text[-1] == '"' else text


def _shorten(text: str, width: int = 120) -> str:
    """Cut a long description."""
    return text if len(text) <= width else text[: width - 1] + "…"
