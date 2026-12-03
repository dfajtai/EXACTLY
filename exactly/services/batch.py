"""Batch use cases over the catalog: ``update`` and ``compare`` for many workbooks.

A batch run is a loop with error isolation around the existing services. One
entry never stops the others; its problem is reported in its result.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path

from exactly.domain.catalog import CatalogEntry, EntryResult
from exactly.errors import DuplicateSnapshotError, ExactlyError, InputError
from exactly.infrastructure.catalog import CatalogStore
from exactly.infrastructure.definition_io import load_definition
from exactly.infrastructure.files import file_facts, file_owner, sha256_of
from exactly.infrastructure.reporting import format_html, format_text
from exactly.infrastructure.storage import DEFAULT_BACKUPS, SnapshotStore
from exactly.services.compare import compare_snapshots
from exactly.services.sheets import SHEETS_MODE, new_sheets
from exactly.services.snapshot import take_snapshot

logger = logging.getLogger(__name__)

_TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
_SETTLE_SECONDS = 2


def update_entries(
    catalog_path: Path,
    ids: Sequence[int] = (),
    dry_run: bool = False,
    include_author: bool = True,
    backups_keep: int = DEFAULT_BACKUPS,
    break_lock: bool = False,
) -> list[EntryResult]:
    """Take a snapshot for every selected workbook that changed.

    The cheap check comes first: size and modification time equal to what was
    last seen means unchanged. Otherwise the file is hashed; the same hash
    also means unchanged. A changed file whose data equals the latest
    snapshot is reported as unchanged too.

    Args:
        catalog_path: An existing catalog.
        ids: Entries to process. Empty means every entry.
        dry_run: Only report what would happen; write nothing.
        include_author: Keep author names stored in the files.
        backups_keep: Backup copies a project upgrade keeps.
        break_lock: Take project locks even if another session holds them.

    Returns:
        One result per processed entry, in catalog order.

    Raises:
        InputError: If the catalog is missing or an id is unknown.
        StorageError: If the catalog cannot be used.
    """
    results: list[EntryResult] = []
    with CatalogStore(catalog_path) as catalog:
        for entry in _select(catalog, ids):
            try:
                results.append(
                    _update_one(catalog, entry, dry_run, include_author, backups_keep, break_lock)
                )
            except ExactlyError as exc:
                logger.warning("Entry %d (%s) failed: %s", entry.id, entry.name, exc)
                results.append(EntryResult(entry.id, entry.name, "failed", str(exc)))
    return results


def compare_entries(
    catalog_path: Path,
    output_dir: Path,
    ids: Sequence[int] = (),
    html: bool = True,
) -> list[EntryResult]:
    """Write a report of the latest change for every selected entry.

    Compares the newest snapshot of each entry's dataset with the one before
    it and writes one report file per entry.

    Args:
        catalog_path: An existing catalog.
        output_dir: Folder for the reports; created if needed.
        ids: Entries to process. Empty means every entry.
        html: HTML reports; text if false.

    Returns:
        One result per processed entry, in catalog order.

    Raises:
        InputError: If the catalog is missing, an id is unknown or the output
            folder cannot be created.
        StorageError: If the catalog cannot be used.
    """
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise InputError(f"Cannot create '{output_dir}': {exc.strerror or exc}.") from exc
    results: list[EntryResult] = []
    with CatalogStore(catalog_path) as catalog:
        for entry in _select(catalog, ids):
            try:
                results.append(_compare_one(entry, output_dir, html))
            except ExactlyError as exc:
                logger.warning("Entry %d (%s) failed: %s", entry.id, entry.name, exc)
                results.append(EntryResult(entry.id, entry.name, "failed", str(exc)))
    return results


def _select(catalog: CatalogStore, ids: Sequence[int]) -> list[CatalogEntry]:
    """Entries to process: the given ids, or all."""
    if not ids:
        return catalog.list()
    return [catalog.get(entry_id) for entry_id in dict.fromkeys(ids)]


def _update_one(
    catalog: CatalogStore,
    entry: CatalogEntry,
    dry_run: bool,
    include_author: bool,
    backups_keep: int,
    break_lock: bool,
) -> EntryResult:
    """Process one entry; raises ``ExactlyError`` for its problems."""
    if not entry.enabled:
        return EntryResult(entry.id, entry.name, "skipped", "disabled")
    source = Path(entry.source_path)
    if not source.is_file():
        raise InputError(f"Workbook '{source}' is missing.")

    size, modified_at = file_facts(source)
    now = _now()
    if _looks_unchanged(entry, size, modified_at):
        if not dry_run:
            catalog.update(entry.id, last_checked=now)
        return EntryResult(entry.id, entry.name, "unchanged", "size and time as before")

    digest = sha256_of(source)
    if digest == entry.sha256 and entry.last_snapshot is not None:
        if not dry_run:
            catalog.update(entry.id, size=size, modified_at=modified_at, last_checked=now)
        return EntryResult(entry.id, entry.name, "unchanged", "same content as before")
    if entry.mode == SHEETS_MODE:
        return _update_sheets(
            catalog,
            entry,
            source,
            (size, modified_at, digest, now),
            dry_run,
            include_author,
            backups_keep,
            break_lock,
        )
    if dry_run:
        return EntryResult(entry.id, entry.name, "would-update", "file changed")

    seen = {
        "size": size,
        "modified_at": modified_at,
        "sha256": digest,
        "owner": file_owner(source) if include_author else None,
        "last_checked": now,
    }
    table_def = None
    if entry.definition_path:
        table_def = load_definition(Path(entry.definition_path)).table(entry.table_id)
    try:
        info = take_snapshot(
            db_path=Path(entry.project_path),
            file_path=source,
            key_columns=entry.key_columns,
            dataset=entry.dataset,
            label=_saved_day(source),
            include_author=include_author,
            definition=table_def,
            backups_keep=backups_keep,
            break_lock=break_lock,
        )
    except DuplicateSnapshotError as exc:
        name = entry.dataset or (table_def.id if table_def else source.stem)
        latest = _latest_seq(Path(entry.project_path), name)
        extra: dict[str, object] = {}
        if entry.last_snapshot is None and latest is not None:
            extra = {"dataset": name, "last_snapshot": latest}
        catalog.update(entry.id, **seen, **extra)
        return EntryResult(entry.id, entry.name, "unchanged", str(exc))
    catalog.update(entry.id, dataset=info.dataset, last_snapshot=info.seq, **seen)
    return EntryResult(entry.id, entry.name, "updated", f"snapshot #{info.seq} of '{info.dataset}'")


def _saved_day(source: Path) -> str | None:
    """The day the workbook was saved, as the label of its new version (like "Add versions")."""
    try:
        return datetime.fromtimestamp(source.stat().st_mtime).strftime("%Y-%m-%d")
    except OSError:
        return None


def _update_sheets(
    catalog: CatalogStore,
    entry: CatalogEntry,
    source: Path,
    seen_file: tuple[int, str, str, str],
    dry_run: bool,
    include_author: bool,
    backups_keep: int,
    break_lock: bool,
) -> EntryResult:
    """Store the worksheets that are not versions yet (the sheets are the versions)."""
    size, modified_at, digest, now = seen_file
    project = Path(entry.project_path)
    table_def = None
    if entry.definition_path:
        table_def = load_definition(Path(entry.definition_path)).table(entry.table_id)
    name = entry.dataset or (table_def.id if table_def else source.stem)
    fresh = new_sheets(project, name, source)
    if dry_run:
        status = "would-update" if fresh else "unchanged"
        return EntryResult(entry.id, entry.name, status, f"{len(fresh)} new sheets")
    stored: list[str] = []
    for sheet in fresh:
        try:
            take_snapshot(
                db_path=project,
                file_path=source,
                key_columns=entry.key_columns,
                sheet=sheet,
                dataset=name,
                label=sheet,
                include_author=include_author,
                definition=table_def,
                backups_keep=backups_keep,
                break_lock=break_lock,
            )
        except DuplicateSnapshotError:
            logger.info("Sheet '%s' has the same data as the latest version; skipped", sheet)
        else:
            stored.append(sheet)
    latest = _latest_seq(project, name)
    owner = file_owner(source) if include_author else None
    catalog.update(
        entry.id,
        dataset=name,
        size=size,
        modified_at=modified_at,
        sha256=digest,
        owner=owner,
        last_checked=now,
        last_snapshot=latest,
    )
    if not stored:
        return EntryResult(entry.id, entry.name, "unchanged", "no new sheets")
    return EntryResult(
        entry.id, entry.name, "updated", f"{len(stored)} new sheets: {', '.join(stored)}"
    )


def _latest_seq(project: Path, dataset: str) -> int | None:
    """Number of the newest snapshot of a dataset, or ``None`` if there is none."""
    with SnapshotStore(project) as store:
        if dataset not in store.dataset_names():
            return None
        snapshots = store.list_snapshots(dataset)
    return snapshots[-1].seq if snapshots else None


def _compare_one(entry: CatalogEntry, output_dir: Path, html: bool) -> EntryResult:
    """Write the report for one entry; raises ``ExactlyError`` for its problems."""
    if entry.dataset is None:
        return EntryResult(entry.id, entry.name, "skipped", "no snapshot taken yet")
    project = Path(entry.project_path)
    with SnapshotStore(project) as store:
        seqs = [info.seq for info in store.list_snapshots(entry.dataset)]
    if len(seqs) < 2:
        return EntryResult(entry.id, entry.name, "skipped", "needs at least two snapshots")
    older, newer = seqs[-2], seqs[-1]
    _, result = compare_snapshots(project, entry.dataset, older, newer)
    render = format_html if html else format_text
    report = render(result, f"{entry.dataset} #{older}", f"{entry.dataset} #{newer}")
    target = output_dir / f"{_safe(entry.name)}_{older}-{newer}.{'html' if html else 'txt'}"
    try:
        target.write_text(report, encoding="utf-8")
    except OSError as exc:
        raise InputError(f"Cannot write '{target}': {exc.strerror or exc}.") from exc
    status = "changed" if result.has_differences else "same"
    return EntryResult(
        entry.id,
        entry.name,
        status,
        f"#{older} -> #{newer}, {len(result.changes)} changes",
        has_differences=result.has_differences,
        output=str(target),
    )


def _looks_unchanged(entry: CatalogEntry, size: int, modified_at: str) -> bool:
    """The cheap check: same size and time as last seen, and the time was settled then.

    Times have a resolution of one second, so an edit right after the last
    look could keep the same time. Only a file that was already older than
    ``_SETTLE_SECONDS`` when it was last checked is trusted without hashing.
    """
    if entry.last_snapshot is None or (size, modified_at) != (entry.size, entry.modified_at):
        return False
    if entry.last_checked is None:
        return False
    checked = datetime.strptime(entry.last_checked, _TIME_FORMAT)
    modified = datetime.strptime(modified_at, _TIME_FORMAT)
    return (checked - modified).total_seconds() >= _SETTLE_SECONDS


def _safe(name: str) -> str:
    """Make a display name usable as part of a file name."""
    return re.sub(r"[^\w.-]+", "_", name, flags=re.UNICODE).strip("_") or "entry"


def _now() -> str:
    """Current UTC time as ``YYYY-MM-DDTHH:MM:SSZ``."""
    return datetime.now(timezone.utc).strftime(_TIME_FORMAT)
