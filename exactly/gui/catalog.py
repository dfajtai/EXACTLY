"""State and actions of the catalog tab, without any widgets."""

from __future__ import annotations

from pathlib import Path

from exactly.domain.catalog import CatalogEntry, EntryResult
from exactly.domain.definition import Definition, TableDef
from exactly.infrastructure.catalog import CatalogStore, default_catalog_path
from exactly.infrastructure.definition_io import save_definition
from exactly.services.batch import compare_entries, update_entries
from exactly.services.catalog import add_entry, list_entries, remove_entry


class CatalogView:
    """The catalog of tracked workbooks, as the window uses it."""

    def __init__(self, path: Path | None = None) -> None:
        """Use a catalog file (the default location if none is given)."""
        self.path = path or default_catalog_path()

    def rows(self) -> list[tuple[CatalogEntry, str]]:
        """Every entry with its cheap status; empty if there is no catalog yet.

        Raises:
            StorageError: If the catalog exists but cannot be used.
        """
        if not self.path.is_file():
            return []
        return list_entries(self.path)

    def add_workbook(self, source: Path, project: Path, table: TableDef) -> CatalogEntry:
        """Track a workbook with the definition just made for it.

        The definition is saved next to the project file as
        ``<table id>.definition.json`` so batch runs can read the workbook
        the same way every time.

        Raises:
            InputError: If the workbook is unusable or already tracked.
            StorageError: If the catalog cannot be written.
        """
        definition = project.parent / f"{table.id}.definition.json"
        save_definition(Definition(name=table.id, tables=(table,)), definition)
        return add_entry(
            self.path, source, project, definition=definition, table=table.id, dataset=table.id
        )

    def update(self, ids: tuple[int, ...] = ()) -> list[EntryResult]:
        """Snapshot every changed workbook (the given entries, or all)."""
        return update_entries(self.path, ids)

    def reports(self, folder: Path, ids: tuple[int, ...] = ()) -> list[EntryResult]:
        """Write a report of the latest change per entry into a folder."""
        return compare_entries(self.path, folder, ids)

    def set_enabled(self, entry_id: int, enabled: bool) -> None:
        """Include or exclude an entry from batch runs."""
        with CatalogStore(self.path) as catalog:
            catalog.update(entry_id, enabled=enabled)

    def set_note(self, entry_id: int, note: str) -> None:
        """Change the free text of an entry."""
        with CatalogStore(self.path) as catalog:
            catalog.update(entry_id, note=note or None)

    def remove(self, entry_id: int) -> None:
        """Stop tracking a workbook (files and history stay)."""
        remove_entry(self.path, entry_id)
