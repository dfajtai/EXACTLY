"""Use case: follow one row through all snapshots of a dataset."""

from __future__ import annotations

import itertools
import logging
from collections.abc import Sequence
from pathlib import Path

from exactly.domain.differ import diff_tables
from exactly.domain.models import CellValue, HistoryEntry, Key, RowHistory, Table
from exactly.domain.normalize import normalize_cell
from exactly.errors import InputError
from exactly.infrastructure.storage import SnapshotStore

logger = logging.getLogger(__name__)


def row_history(db_path: Path, dataset: str | None, key_values: Sequence[str]) -> RowHistory:
    """Describe what happened to one row, snapshot by snapshot.

    The key is given as text. Because stored values are typed, ``10042`` is
    looked up both as the number 10042 and as the text ``"10042"``.

    Only value changes of columns present in both neighbouring snapshots are
    reported; added or removed columns are not part of a row's history.

    Args:
        db_path: An existing snapshot database.
        dataset: Dataset name, or ``None`` if the database holds only one.
        key_values: One value per key column, in key column order.

    Returns:
        The row's history, oldest snapshot first.

    Raises:
        InputError: If the number of values does not match the key, or the
            row occurs in no snapshot.
        StorageError: If the database cannot be read.
    """
    with SnapshotStore(db_path) as store:
        name = store.resolve_dataset(dataset)
        keys = store.key_columns(name) or ()
        if len(key_values) != len(keys):
            raise InputError(
                f"Dataset '{name}' has {len(keys)} key column(s) "
                f"({', '.join(keys)}), but {len(key_values)} value(s) were given."
            )
        candidates = key_candidates(key_values)
        snapshots = store.list_snapshots(name)
        if not snapshots:
            raise InputError(f"Dataset '{name}' has no snapshots.")

        entries: list[HistoryEntry] = []
        previous = Table(columns=snapshots[0].columns, rows=())
        previous_present = False
        for info in snapshots:
            rows = store.find_rows(name, info.seq, candidates)
            current = Table(columns=info.columns, rows=tuple(rows))
            present = bool(rows)
            if present or previous_present:
                result = diff_tables(previous, current, keys)
                entries.append(HistoryEntry(info, present, result.changes, result.key_problems))
            previous, previous_present = current, present

    if not entries:
        shown = ", ".join(f"{k}={v}" for k, v in zip(keys, key_values))
        raise InputError(f"No row with key {shown} found in any snapshot of dataset '{name}'.")
    logger.info("Found %d history entries for %s in '%s'", len(entries), tuple(key_values), name)
    return RowHistory(name, keys, tuple(key_values), tuple(entries))


def key_candidates(key_values: Sequence[str]) -> list[Key]:
    """Turn typed-in key text into every typed key it could stand for.

    Each part becomes its normalized text, and also an int or float when it
    parses as one, so it matches whichever type Excel stored.

    Args:
        key_values: One text per key column.

    Returns:
        Distinct candidate keys.
    """
    per_part = [_value_candidates(text) for text in key_values]
    candidates: list[Key] = []
    for combo in itertools.product(*per_part):
        if combo not in candidates:
            candidates.append(combo)
    return candidates


def _value_candidates(text: str) -> list[CellValue]:
    """Return the distinct typed readings of one key part."""
    readings: list[CellValue] = [normalize_cell(text)]
    for convert in (int, float):
        try:
            readings.append(normalize_cell(convert(text)))
        except ValueError:
            continue
    unique: list[CellValue] = []
    for value in readings:
        if value is not None and value not in unique:
            unique.append(value)
    return unique
