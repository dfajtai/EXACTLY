"""Adding several versions of a workbook at once, without any widgets."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from enum import Enum
from pathlib import Path

from exactly.domain.definition import TableDef
from exactly.errors import DuplicateSnapshotError, ExactlyError, InputError, LockedError
from exactly.infrastructure.storage import DEFAULT_BACKUPS
from exactly.services.backups import backup_now
from exactly.services.snapshot import take_snapshot

DATE_FORMAT = "%Y-%m-%d"
DATE_TIME_FORMAT = "%Y-%m-%d %H:%M"


@dataclass(frozen=True)
class Version:
    """One workbook that is going to become a snapshot.

    Attributes:
        path: The workbook.
        modified: Local time the file was last saved.
        label: Text stored with the snapshot; the date by default.
        sheet: The worksheet to read. ``None`` means the one the definition
            names (or the first); it is set when the sheets of one workbook
            are the versions.
    """

    path: Path
    modified: datetime
    label: str
    sheet: str | None = None


class Status(Enum):
    """What happened to one version."""

    STORED = "stored"
    UNCHANGED = "unchanged"
    FAILED = "failed"


@dataclass(frozen=True)
class AddResult:
    """Outcome of adding one version.

    Attributes:
        version: The version that was processed.
        status: Stored, skipped because the data was already there, or failed.
        message: Short description for the user.
    """

    version: Version
    status: Status
    message: str


def plan_versions(paths: Sequence[Path], with_time: bool = False) -> list[Version]:
    """Order workbooks by the date they were saved and label them with it.

    The label is the date; if two files share a date, the time is added to
    those labels so they stay distinguishable. With ``with_time`` every label
    has the time.

    Raises:
        InputError: If a file cannot be inspected.
    """
    stamped: list[tuple[datetime, Path]] = []
    for path in paths:
        try:
            moment = datetime.fromtimestamp(path.stat().st_mtime)
        except OSError as exc:
            raise InputError(f"Cannot read '{path}': {exc.strerror or exc}.") from exc
        stamped.append((moment, path))
    stamped.sort(key=lambda item: (item[0], item[1].name.lower()))
    days = [moment.strftime(DATE_FORMAT) for moment, _ in stamped]
    return [
        Version(
            path,
            moment,
            moment.strftime(DATE_TIME_FORMAT if with_time or days.count(day) > 1 else DATE_FORMAT),
        )
        for (moment, path), day in zip(stamped, days)
    ]


def sort_by_date(versions: Sequence[Version]) -> list[Version]:
    """Return the versions oldest first (ties by file name)."""
    return sorted(versions, key=lambda v: (v.modified, v.path.name.lower()))


def with_label(version: Version, label: str) -> Version:
    """Return the version with another label."""
    return replace(version, label=label.strip())


def add_versions(
    project: Path,
    table: TableDef,
    dataset: str,
    versions: Sequence[Version],
    backups_keep: int = DEFAULT_BACKUPS,
    include_author: bool = True,
    backup_first: bool = False,
    progress: Callable[[int, int, Version], None] | None = None,
) -> list[AddResult]:
    """Store the versions one after another as snapshots of a dataset.

    A file whose data is already stored is skipped, and a file that fails does
    not stop the others.

    Args:
        project: Project file; created if it does not exist.
        table: Definition used for every version.
        dataset: Dataset the snapshots belong to.
        versions: Versions in the order they should be stored.
        backups_keep: Backup copies to keep if the project has to be upgraded.
        include_author: Store the author names found in the workbooks.
        backup_first: Make a backup copy of an existing project before storing.
        progress: Called before each version with ``(index, total, version)``.

    Returns:
        One result per version, in the same order.

    Raises:
        LockedError: If another work session holds the project lock.
    """
    if backup_first and project.is_file():
        backup_now(project, backups_keep)
    results: list[AddResult] = []
    for index, version in enumerate(versions):
        if progress is not None:
            progress(index, len(versions), version)
        try:
            info = take_snapshot(
                db_path=project,
                file_path=version.path,
                key_columns=(),
                dataset=dataset,
                sheet=version.sheet,
                label=version.label or None,
                definition=table,
                backups_keep=backups_keep,
                include_author=include_author,
            )
        except DuplicateSnapshotError:
            results.append(AddResult(version, Status.UNCHANGED, "same data as before"))
        except LockedError:
            raise
        except ExactlyError as exc:
            results.append(AddResult(version, Status.FAILED, str(exc)))
        else:
            results.append(AddResult(version, Status.STORED, f"#{info.seq}, {info.row_count} rows"))
    return results


def _name(version: Version) -> str:
    """A version as ``file.xlsx`` or ``file.xlsx > sheet``."""
    return version.path.name + (f" › {version.sheet}" if version.sheet else "")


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


def plan_sheet_versions(path: Path, sheets: Sequence[str]) -> list[Version]:
    """Make one version of each chosen worksheet of a workbook.

    The label is the worksheet's name. The sheets are ordered by their names
    when those are dates, otherwise as given (the order in the file).

    Raises:
        InputError: If the file cannot be inspected.
    """
    try:
        moment = datetime.fromtimestamp(path.stat().st_mtime)
    except OSError as exc:
        raise InputError(f"Cannot read '{path}': {exc.strerror or exc}.") from exc
    return [Version(path, moment, name, sheet=name) for name in order_sheets(sheets)]


def summarize(results: Sequence[AddResult]) -> str:
    """Describe the results, one line per version and a total."""
    lines = [f"{_name(r.version)}: {r.status.value} ({r.message})" for r in results]
    stored = sum(1 for r in results if r.status is Status.STORED)
    skipped = sum(1 for r in results if r.status is Status.UNCHANGED)
    failed = sum(1 for r in results if r.status is Status.FAILED)
    lines.append("")
    lines.append(f"{stored} stored, {skipped} unchanged, {failed} failed.")
    return "\n".join(lines)
