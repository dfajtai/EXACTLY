"""Use case: compare two Excel files, or two stored snapshots."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from exactly.domain.definition import CellRange, TableDef
from exactly.domain.differ import diff_tables
from exactly.domain.filters import Filter
from exactly.domain.labels import row_labels
from exactly.domain.models import DiffResult, Table
from exactly.errors import InputError
from exactly.infrastructure.definition_io import definition_from_json
from exactly.infrastructure.excel import read_table
from exactly.infrastructure.storage import SnapshotStore
from exactly.services.definitions import Layout, apply_to_table, resolve_layout

logger = logging.getLogger(__name__)


def compare_files(
    old_path: Path,
    new_path: Path,
    key_columns: Sequence[str],
    sheet: str | None = None,
    header_row: int | None = None,
    cell_range: CellRange | None = None,
    definition: TableDef | None = None,
    where: Filter | None = None,
) -> DiffResult:
    """Read two workbooks and compare the selected worksheet.

    With a definition, both files are read the way it says (sheet, range),
    values are converted to the defined types, excluded columns are dropped
    and ignored columns are left out of the comparison. The key comes from
    the definition unless ``key_columns`` is given.

    Args:
        old_path: The older workbook.
        new_path: The newer workbook.
        key_columns: Column names that together identify a row. May be empty
            if the definition has key columns.
        sheet: Worksheet name used in both files. Defaults to the first sheet.
        header_row: 1-based header row used in both files.
        cell_range: Part of the sheet that holds the table.
        definition: Table definition to apply, if any.
        where: Only report rows that match this filter.

    Returns:
        The differences between the two tables.

    Raises:
        InputError: If a file, a key column or the definition is unusable.
    """
    keys = tuple(key_columns) or (definition.key_columns if definition else ())
    if not keys:
        raise InputError("Comparing two files needs at least one --key COLUMN or a definition.")
    layout = resolve_layout(definition, sheet, header_row, cell_range)
    old = _read(old_path, layout, definition)
    new = _read(new_path, layout, definition)

    ignored = definition.ignored_columns if definition else ()
    result = _diff(old, new, keys, ignored, where)
    result = _with_formulas(result, new, old.formula_columns + new.formula_columns)
    result = _with_display(result, old, new, definition)

    logger.info(
        "Compared %s and %s: %d changed cells or rows, %d unchanged rows",
        old_path,
        new_path,
        len(result.changes),
        result.unchanged_rows,
    )
    if result.key_problems:
        logger.warning(
            "%d rows were excluded because their key is empty or duplicated.",
            len(result.key_problems),
        )
    return result


def compare_snapshots(
    db_path: Path,
    dataset: str | None,
    first: int,
    second: int,
    definition: TableDef | None = None,
    where: Filter | None = None,
) -> tuple[str, DiffResult]:
    """Compare two stored snapshots of one dataset.

    Args:
        db_path: An existing snapshot database.
        dataset: Dataset name, or ``None`` if the database holds only one.
        first: Number of the older snapshot.
        second: Number of the newer snapshot.
        definition: If given, its ignored columns are left out of the
            comparison. Without it, the definition stored with the newer
            snapshot is used. Stored values are not converted again.
        where: Only report rows that match this filter.

    Returns:
        The dataset name and the differences, using the dataset's key.

    Raises:
        InputError: If the database, dataset or a snapshot number is unknown.
        StorageError: If the database cannot be read.
    """
    with SnapshotStore(db_path) as store:
        name = store.resolve_dataset(dataset)
        keys = store.key_columns(name) or ()
        old = store.load_table(name, first)
        new = store.load_table(name, second)
        old_text = store.definition_json(name, first)
        formulas = (
            store.get_snapshot(name, first).source.formula_columns
            + store.get_snapshot(name, second).source.formula_columns
        )
        new_text = store.definition_json(name, second)
        current_text = store.current_definition(name)
    if old_text != new_text:
        logger.warning(
            "Snapshots #%d and #%d of '%s' were taken with different definitions; "
            "types or key columns may differ.",
            first,
            second,
            name,
        )
    shown = definition
    if definition is None and new_text is not None:
        definition = definition_from_json(new_text).tables[0]
    if shown is None and current_text is not None:
        shown = definition_from_json(current_text).tables[0]  # display settings: the current ones
    ignored = definition.ignored_columns if definition else ()
    result = _diff(old, new, keys, ignored, where)
    result = _with_formulas(result, new, formulas)
    result = _with_display(result, old, new, shown)
    logger.info(
        "Compared snapshots #%d and #%d of '%s': %d changed cells or rows",
        first,
        second,
        name,
        len(result.changes),
    )
    return name, result


def _read(path: Path, layout: Layout, definition: TableDef | None) -> Table:
    """Read one workbook and apply the definition, if any."""
    table = read_table(
        path,
        sheet=layout.sheet,
        header_row=layout.header_row,
        cell_range=layout.cell_range,
        detect_formulas=True,
    )
    return apply_to_table(table, definition).table if definition else table


def _with_formulas(result: DiffResult, new: Table, formulas: Sequence[str]) -> DiffResult:
    """Note which compared columns hold formulas (in the order of the newer table)."""
    wanted = set(formulas) - set(result.ignored_columns)
    ordered = [c for c in new.columns if c in wanted]
    return replace(result, formula_columns=tuple(ordered + sorted(wanted - set(ordered))))


def _with_display(
    result: DiffResult, old: Table, new: Table, definition: TableDef | None
) -> DiffResult:
    """Add how people see the rows: readable names (newer version first) and search settings."""
    if definition is None:
        return result
    result = replace(result, unsearchable_columns=definition.unsearchable_columns)
    if not definition.label_columns:
        return result
    wanted = {change.key for change in result.changes}
    labels = row_labels(old, result.key_columns, definition.label_columns, wanted)
    labels.update(row_labels(new, result.key_columns, definition.label_columns, wanted))
    return replace(result, labels=labels)


def _diff(
    old: Table,
    new: Table,
    keys: Sequence[str],
    ignored: tuple[str, ...],
    where: Filter | None = None,
) -> DiffResult:
    """Compare two tables, leaving out the ignored columns."""
    result = diff_tables(old, new, keys, where=where, ignore=ignored)
    if not ignored:
        return result
    shown = tuple(n for n in ignored if n in old.columns or n in new.columns)
    return replace(result, ignored_columns=shown)
