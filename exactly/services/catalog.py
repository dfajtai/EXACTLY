"""Use cases for managing catalog entries (the registrations of workbooks)."""

from __future__ import annotations

import logging
from pathlib import Path

from exactly.domain.catalog import CatalogEntry
from exactly.errors import InputError
from exactly.infrastructure.catalog import CatalogStore
from exactly.infrastructure.definition_io import load_definition
from exactly.infrastructure.files import file_facts

logger = logging.getLogger(__name__)


def add_entry(
    catalog_path: Path,
    source: Path,
    project: Path,
    definition: Path | None = None,
    table: str | None = None,
    key_columns: tuple[str, ...] = (),
    name: str | None = None,
    dataset: str | None = None,
    note: str | None = None,
    mode: str = "file",
) -> CatalogEntry:
    """Register a workbook. The first ``update`` takes its first snapshot.

    Args:
        catalog_path: The catalog; created if missing.
        source: The workbook; must exist.
        project: The project (database) file for its snapshots.
        definition: Definition file telling how to read it.
        table: Table id inside the definition.
        key_columns: Key columns; needed unless the definition or an existing
            dataset provides them.
        name: Display name; defaults to the file name.
        dataset: Dataset name in the project.
        note: Free text.
        mode: ``"file"`` or ``"sheets"`` (the sheets of the workbook are the versions).

    Returns:
        The new entry.

    Raises:
        InputError: If the workbook or definition is unusable, the workbook is
            already registered, or a new project has no key.
        StorageError: If the catalog cannot be written.
    """
    file_facts(source)  # raises InputError if it cannot be read
    if not source.is_file():
        raise InputError(f"'{source}' is not a file.")
    table_def = None
    if definition is not None:
        table_def = load_definition(definition).table(table)
    if not key_columns and not (table_def and table_def.key_columns) and not project.is_file():
        raise InputError("A new project needs --key COLUMN or a definition with key columns.")
    entry = CatalogEntry(
        id=0,
        name=name or source.name,
        source_path=str(source.resolve()),
        project_path=str(project.resolve()),
        definition_path=str(definition.resolve()) if definition else None,
        table_id=table_def.id if table_def else None,
        key_columns=key_columns,
        dataset=dataset,
        note=note,
        mode=mode,
    )
    with CatalogStore(catalog_path, create=True) as catalog:
        return catalog.add(entry)


def edit_entry(
    catalog_path: Path,
    entry_id: int,
    *,
    name: str | None = None,
    source: Path | None = None,
    project: Path | None = None,
    definition: Path | None = None,
    enabled: bool | None = None,
    note: str | None = None,
) -> CatalogEntry:
    """Change an entry; only the given fields change.

    Moving ``source`` forgets what was last seen, so the next ``update``
    looks at the file again.

    Raises:
        InputError: If the entry or definition is unusable.
        StorageError: If the catalog cannot be written.
    """
    fields: dict[str, object] = {}
    if name is not None:
        fields["name"] = name
    if source is not None:
        fields.update(
            source_path=str(source.resolve()),
            size=None,
            modified_at=None,
            sha256=None,
            owner=None,
        )
    if project is not None:
        fields["project_path"] = str(project.resolve())
    if definition is not None:
        fields["definition_path"] = str(load_and_check(definition).resolve())
    if enabled is not None:
        fields["enabled"] = enabled
    if note is not None:
        fields["note"] = note
    with CatalogStore(catalog_path) as catalog:
        return catalog.update(entry_id, **fields)


def load_and_check(definition: Path) -> Path:
    """Make sure a definition file is valid; return its path."""
    load_definition(definition)
    return definition


def remove_entry(catalog_path: Path, entry_id: int) -> CatalogEntry:
    """Remove a registration. Files and project history stay untouched."""
    with CatalogStore(catalog_path) as catalog:
        entry = catalog.get(entry_id)
        catalog.remove(entry_id)
    return entry


def list_entries(catalog_path: Path) -> list[tuple[CatalogEntry, str]]:
    """Return every entry with its status.

    Status is ``missing`` (file gone), ``disabled``, ``new`` (never
    snapshotted), ``changed`` (size or time differ from the last look) or
    ``unchanged``. Only size and time are checked; nothing is hashed.
    """
    with CatalogStore(catalog_path) as catalog:
        entries = catalog.list()
    return [(entry, _status(entry)) for entry in entries]


def _status(entry: CatalogEntry) -> str:
    """Cheap status of one entry."""
    source = Path(entry.source_path)
    if not source.is_file():
        return "missing"
    if not entry.enabled:
        return "disabled"
    if entry.last_snapshot is None:
        return "new"
    size, modified_at = file_facts(source)
    return "unchanged" if (size, modified_at) == (entry.size, entry.modified_at) else "changed"
