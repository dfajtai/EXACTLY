"""Use case: the values of one column over all versions, per row key.

This is the data behind the time chart: for every key (for example every
person) the value of a chosen numeric column in each stored version.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from exactly.domain.filters import Filter
from exactly.domain.labels import display_name, row_labels
from exactly.domain.models import CellValue, SnapshotInfo
from exactly.errors import InputError
from exactly.infrastructure.definition_io import definition_from_json
from exactly.infrastructure.storage import SnapshotStore

logger = logging.getLogger(__name__)

_SAMPLE_ROWS = 300
_NUMERIC_SHARE = 0.8


@dataclass(frozen=True)
class VersionPoint:
    """One stored version on the time axis.

    Attributes:
        seq: Snapshot number.
        label: The version's name, if it has one.
        when: Local time the workbook was saved (falls back to the time the
            snapshot was stored).
    """

    seq: int
    label: str | None
    when: datetime


@dataclass(frozen=True)
class KeySeries:
    """The values of one key over all versions.

    Attributes:
        key: The key values as text, for example ``A0000001`` or ``Smith / 2``.
        values: One value per version (same order as ``SeriesData.versions``);
            ``None`` where the key is absent or the cell is not a number.
        label: Readable name of the row (the values of the label columns), or ``""``.
    """

    key: str
    values: tuple[float | None, ...]
    label: str = ""

    @property
    def name(self) -> str:
        """How the key is listed and drawn: the label with the key, or the key alone."""
        return display_name(self.key, self.label)


@dataclass(frozen=True)
class SeriesData:
    """Everything the chart needs.

    Attributes:
        dataset: Dataset name.
        column: The charted column.
        key_columns: The key column names.
        versions: The versions in order.
        series: One entry per key that appears in any version.
    """

    dataset: str
    column: str
    key_columns: tuple[str, ...]
    versions: tuple[VersionPoint, ...]
    series: tuple[KeySeries, ...]


def numeric_columns(db_path: Path, dataset: str | None = None) -> list[str]:
    """Columns of a dataset that hold numbers (judged on the newest version).

    The key columns are left out.

    Raises:
        InputError: If the dataset does not exist or has no snapshots.
        StorageError: If the project cannot be read.
    """
    with SnapshotStore(db_path) as store:
        name = store.resolve_dataset(dataset)
        snapshots = store.list_snapshots(name)
        if not snapshots:
            raise InputError(f"Dataset '{name}' has no snapshots.")
        newest = snapshots[-1]
        keys = set(store.key_columns(name) or ())
        sample = store.sample_rows(name, newest.seq, _SAMPLE_ROWS)
    found = []
    for position, column in enumerate(newest.columns):
        if column in keys:
            continue
        values = [row[position] for row in sample if row[position] not in (None, "")]
        numbers = [v for v in values if _number(v) is not None]
        if numbers and len(numbers) >= _NUMERIC_SHARE * len(values):
            found.append(column)
    return found


def collect_series(
    db_path: Path, dataset: str | None, column: str, where: Filter | None = None
) -> SeriesData:
    """Read one column over all versions of a dataset.

    With a filter only the keys that match it in at least one version are
    kept (their values in every version are still shown).

    Raises:
        InputError: If the dataset or column does not exist, or there are no
            snapshots.
        StorageError: If the project cannot be read.
    """
    with SnapshotStore(db_path) as store:
        name = store.resolve_dataset(dataset)
        keys = store.key_columns(name) or ()
        infos = [i for i in store.list_snapshots(name) if column in i.columns]
        if not infos:
            raise InputError(f"No version of '{name}' has a column '{column}'.")
        versions = tuple(
            VersionPoint(i.seq, i.label, _when(i.source.modified_at, i.taken_at)) for i in infos
        )
        if where is not None and not where.is_empty:
            per_version, matching = _filtered_columns(store, name, infos, keys, column, where)
        else:
            per_version = [store.column_by_key(name, i.seq, column) for i in infos]
            matching = None
        current = store.current_definition(name)
        label_columns = definition_from_json(current).tables[0].label_columns if current else ()
        order: dict[tuple[CellValue, ...], None] = {}
        for values in per_version:
            for key in values:
                if matching is None or key in matching:
                    order.setdefault(key, None)
        labels = _labels(store, name, infos, keys, label_columns, set(order))
    series = tuple(
        KeySeries(
            _key_text(key),
            tuple(_number(values.get(key)) for values in per_version),
            labels.get(key, ""),
        )
        for key in order
    )
    logger.debug("Collected %d series of '%s' over %d versions", len(series), column, len(infos))
    return SeriesData(name, column, tuple(keys), versions, series)


def _labels(
    store: SnapshotStore,
    name: str,
    infos: list[SnapshotInfo],
    keys: Sequence[str],
    label_columns: Sequence[str],
    wanted: set[tuple[CellValue, ...]],
) -> dict[tuple[CellValue, ...], str]:
    """Readable names of the keys: from the newest version, older ones for keys that left."""
    labels: dict[tuple[CellValue, ...], str] = {}
    if not label_columns:
        return labels
    for info in reversed(infos):
        if len(labels) >= len(wanted):
            break
        table = store.load_table(name, info.seq)
        for key, text in row_labels(table, keys, label_columns, wanted).items():
            labels.setdefault(key, text)
    return labels


def _filtered_columns(
    store: SnapshotStore,
    name: str,
    infos: list[SnapshotInfo],
    keys: Sequence[str],
    column: str,
    where: Filter,
) -> tuple[list[dict[tuple[CellValue, ...], CellValue]], set[tuple[CellValue, ...]]]:
    """Read the column of every version and the keys that match the filter somewhere."""
    per_version: list[dict[tuple[CellValue, ...], CellValue]] = []
    matching: set[tuple[CellValue, ...]] = set()
    for info in infos:
        table = store.load_table(name, info.seq)
        test = where.compile(table.columns, lenient=True)
        key_at = [table.columns.index(k) for k in keys if k in table.columns]
        value_at = table.columns.index(column)
        values: dict[tuple[CellValue, ...], CellValue] = {}
        for row in table.rows:
            key = tuple(row[i] for i in key_at)
            if not key or any(part is None or part == "" for part in key):
                continue
            values[key] = row[value_at]
            if test(row):
                matching.add(key)
        per_version.append(values)
    return per_version, matching


def _number(value: CellValue) -> float | None:
    """The value as a number, or ``None`` if it is not one (booleans are not numbers)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _key_text(key: tuple[CellValue, ...]) -> str:
    """A key as readable text."""
    return " / ".join(str(part) for part in key)


def _when(modified_at: str | None, taken_at: str) -> datetime:
    """Local time of a version: when the workbook was saved, else when it was stored."""
    from datetime import timezone

    text = modified_at or taken_at
    try:
        moment = datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return datetime.now()
    return moment.astimezone().replace(tzinfo=None)
