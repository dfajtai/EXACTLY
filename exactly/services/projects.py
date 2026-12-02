"""Use cases for the project index: which project files exist and what they hold."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from exactly.domain.catalog import ProjectRecord
from exactly.errors import ExactlyError
from exactly.infrastructure.catalog import CatalogStore
from exactly.services.snapshot import snapshot_log

logger = logging.getLogger(__name__)

_TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


@dataclass(frozen=True)
class ProjectSummary:
    """A listed project and what is in it now.

    Attributes:
        record: The catalog entry.
        status: ``ok``, ``missing`` (file gone) or ``unreadable`` (not a usable project).
        datasets: Names of the datasets in the project.
        versions: Number of stored snapshots over all datasets.
        latest: Newest saved-date of a stored workbook (UTC), if known.
    """

    record: ProjectRecord
    status: str
    datasets: tuple[str, ...] = ()
    versions: int = 0
    latest: str | None = None


def register_project(catalog_path: Path, project: Path, now: datetime | None = None) -> None:
    """List a project in the catalog, or mark it as just used.

    Raises:
        StorageError: If the catalog cannot be written.
    """
    moment = (now or datetime.now(timezone.utc)).strftime(_TIME_FORMAT)
    with CatalogStore(catalog_path, create=True) as catalog:
        catalog.register_project(str(project.resolve()), moment)


def list_projects(catalog_path: Path) -> list[ProjectSummary]:
    """Return the listed projects with their current contents.

    A project that cannot be read is listed with a status instead of failing
    the whole list. An absent catalog is an empty list.

    Raises:
        StorageError: If the catalog exists but cannot be used.
    """
    if not catalog_path.is_file():
        return []
    with CatalogStore(catalog_path) as catalog:
        records = catalog.projects()
    return [_summarize(record) for record in records]


def forget_project(catalog_path: Path, project: str) -> None:
    """Take a project off the list; the file and its history stay."""
    with CatalogStore(catalog_path) as catalog:
        catalog.forget_project(project)


def set_project_note(catalog_path: Path, project: str, note: str) -> None:
    """Change the note of a listed project."""
    with CatalogStore(catalog_path) as catalog:
        catalog.set_project_note(project, note or None)


def find_projects(folder: Path) -> list[Path]:
    """Find project files (``*.exactly``) in a folder and below it."""
    return sorted(p for p in folder.rglob("*.exactly") if p.is_file())


def _summarize(record: ProjectRecord) -> ProjectSummary:
    """Look into one project."""
    path = Path(record.path)
    if not path.is_file():
        return ProjectSummary(record, "missing")
    try:
        logs = snapshot_log(path, allow_empty=True)
    except ExactlyError as exc:
        logger.debug("Cannot read project %s: %s", path, exc)
        return ProjectSummary(record, "unreadable")
    snapshots = [info for log in logs for info in log.snapshots]
    dates = [info.source.modified_at for info in snapshots if info.source.modified_at]
    return ProjectSummary(
        record,
        "ok",
        datasets=tuple(log.name for log in logs),
        versions=len(snapshots),
        latest=max(dates) if dates else None,
    )
