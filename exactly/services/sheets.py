"""Worksheets as versions: reading sheet names as dates, and finding sheets not stored yet."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from exactly.infrastructure.excel import list_sheets
from exactly.infrastructure.storage import SnapshotStore

FILE_MODE = "file"
SHEETS_MODE = "sheets"

_SHEET_DATE_FORMATS = (
    "%Y-%m-%d",
    "%Y.%m.%d",
    "%Y_%m_%d",
    "%Y%m%d",
    "%d.%m.%Y",
    "%Y-%m",
    "%Y.%m",
    "%Y_%m",
    "%Y%m",
    "%m.%Y",
    "%B %Y",
    "%b %Y",
    "%Y %B",
    "%B",
    "%b",
)


def sheet_date(name: str) -> datetime | None:
    """Read a worksheet name as a date (``2024-03``, ``Mar 2024``, ``2024.03.15``), if it is one."""
    text = name.strip().rstrip(".")
    for fmt in _SHEET_DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def order_sheets(names: Sequence[str]) -> list[str]:
    """Order worksheet names oldest first when all of them are dates, else keep their order."""
    dates = [sheet_date(n) for n in names]
    if len(names) > 1 and all(d is not None for d in dates):
        paired = sorted(zip(dates, range(len(names)), names), key=lambda t: (t[0], t[1]))
        return [name for _d, _i, name in paired]
    return list(names)


def stored_sheets(project: Path, dataset: str) -> set[str]:
    """The worksheets already stored as versions of a dataset."""
    with SnapshotStore(project) as store:
        if dataset not in store.dataset_names():
            return set()
        return {s.source.sheet for s in store.list_snapshots(dataset) if s.source.sheet}


def new_sheets(project: Path, dataset: str, workbook: Path) -> list[str]:
    """The worksheets of a workbook that are not stored yet, in the order to store them.

    Raises:
        InputError: If the workbook cannot be read.
        StorageError: If the project cannot be read.
    """
    stored = stored_sheets(project, dataset)
    return [name for name in order_sheets(list_sheets(workbook)) if name not in stored]


def dataset_mode(project: Path, dataset: str) -> str:
    """How a dataset was filled: ``"sheets"`` when its versions are sheets of one workbook.

    That is the case when two or more versions came from the same file content
    but from different sheets.
    """
    with SnapshotStore(project) as store:
        if dataset not in store.dataset_names():
            return FILE_MODE
        seen: dict[str, set[str | None]] = {}
        for info in store.list_snapshots(dataset):
            seen.setdefault(info.source.sha256, set()).add(info.source.sheet)
    return SHEETS_MODE if any(len(sheets) > 1 for sheets in seen.values()) else FILE_MODE
