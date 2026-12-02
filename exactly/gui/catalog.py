"""State and actions of the catalog tab (the index of projects), without widgets."""

from __future__ import annotations

from pathlib import Path

from exactly.domain.catalog import CatalogEntry, EntryResult
from exactly.errors import ExactlyError, InputError
from exactly.infrastructure.catalog import CatalogStore, default_catalog_path
from exactly.infrastructure.definition_io import load_definition
from exactly.infrastructure.excel import list_sheets
from exactly.services.batch import compare_entries, update_entries
from exactly.services.catalog import add_entry, edit_entry, list_entries, remove_entry
from exactly.services.project import export_definition
from exactly.services.projects import (
    ProjectSummary,
    find_projects,
    forget_project,
    list_projects,
    register_project,
    set_project_note,
)
from exactly.services.sheets import dataset_mode


class ProjectIndex:
    """The catalog: every project the user has worked with, and the workbooks tracked in them."""

    def __init__(self, path: Path | None = None) -> None:
        """Use a catalog file (the default location if none is given)."""
        self.path = path or default_catalog_path()

    def summaries(self) -> list[ProjectSummary]:
        """Listed projects with their contents, most recently used first."""
        return list_projects(self.path)

    def register(self, project: Path) -> None:
        """List a project, or mark it as just used."""
        register_project(self.path, project)

    def add_folder(self, folder: Path) -> int:
        """List every project file found in a folder and below it.

        Returns:
            How many project files were found.
        """
        found = find_projects(folder)
        for project in found:
            register_project(self.path, project)
        return len(found)

    def set_note(self, project: str, note: str) -> None:
        """Change the note of a listed project."""
        set_project_note(self.path, project, note)

    def forget(self, project: str) -> None:
        """Take a project off the list (file and history stay)."""
        forget_project(self.path, project)

    # --- tracked workbooks -------------------------------------------------

    def tracked(self, project: str) -> list[tuple[CatalogEntry, str]]:
        """The workbooks tracked for a project, each with its cheap status."""
        if not self.path.is_file():
            return []
        return [(e, state) for e, state in list_entries(self.path) if e.project_path == project]

    def sheet_of(self, entry: CatalogEntry) -> str:
        """The worksheet a tracked workbook is read from: the definition's, else the first.

        Returns:
            The sheet name, ``"(all sheets)"`` for a workbook whose sheets are the
            versions, or an empty text if it cannot be found out.
        """
        if entry.mode == "sheets":
            return "(all sheets)"
        try:
            if entry.definition_path:
                sheet = load_definition(Path(entry.definition_path)).table(entry.table_id).sheet
                if sheet:
                    return sheet
            return list_sheets(Path(entry.source_path))[0]
        except ExactlyError:
            return ""

    def untracked_sheets(self, entry: CatalogEntry) -> list[str]:
        """The worksheets of a tracked workbook that no entry of the project reads yet.

        Raises:
            InputError: If the workbook cannot be read.
        """
        taken = {
            self.sheet_of(other)
            for other, _state in self.tracked(entry.project_path)
            if other.source_path == entry.source_path
        }
        return [name for name in list_sheets(Path(entry.source_path)) if name not in taken]

    def track(
        self,
        project: Path,
        source: Path,
        dataset: str | None = None,
        mode: str = "file",
    ) -> CatalogEntry | None:
        """Track a workbook so batch updates can keep the project current.

        The definition stored with the project's latest snapshot is exported
        next to the project and used for every update. The workbook's current
        state is taken as already stored if the project holds the same data.

        Args:
            project: An existing project.
            source: The workbook to watch.
            dataset: Dataset it belongs to; defaults to the project's only one.
            mode: ``"sheets"`` if the sheets of the workbook are the versions (a change
                then adds the sheets not stored yet).

        Returns:
            The new entry, or ``None`` if the workbook was tracked already.

        Raises:
            InputError: If the project has no stored definition to reuse.
            StorageError: If the catalog or project cannot be used.
        """
        # one definition file per dataset, so several tables of one workbook do not clash
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in (dataset or ""))
        suffix = f".{safe}" if safe else ""
        definition = project.parent / f"{project.stem}{suffix}.definition.json"
        stored = export_definition(project, definition, dataset)
        table = stored.tables[0]
        try:
            entry = add_entry(
                self.path,
                source,
                project,
                definition=definition,
                table=table.id,
                dataset=dataset or table.id,
                mode=mode,
            )
        except InputError as exc:
            if "already registered" in str(exc):
                return None
            raise
        update_entries(self.path, (entry.id,))
        return entry

    def update(self, ids: tuple[int, ...] = ()) -> list[EntryResult]:
        """Snapshot every changed tracked workbook (the given entries, or all)."""
        if not self.path.is_file():
            return []
        return update_entries(self.path, ids)

    def reports(self, folder: Path, ids: tuple[int, ...] = ()) -> list[EntryResult]:
        """Write a report of the latest change per tracked workbook into a folder."""
        return compare_entries(self.path, folder, ids)

    def set_enabled(self, entry_id: int, enabled: bool) -> None:
        """Include or exclude a tracked workbook from batch runs."""
        with CatalogStore(self.path) as catalog:
            catalog.update(entry_id, enabled=enabled)

    def untrack(self, entry_id: int) -> None:
        """Stop tracking a workbook (the file and the stored versions stay)."""
        remove_entry(self.path, entry_id)

    # --- the current workbook ---------------------------------------------

    def current(self, project: str, dataset: str) -> tuple[CatalogEntry, str] | None:
        """The tracked (current) workbook of a dataset with its cheap status, if any."""
        for entry, state in self.tracked(project):
            if entry.dataset == dataset:
                return entry, state
        return None

    def set_current(self, project: Path, dataset: str, source: Path) -> CatalogEntry:
        """Make a workbook the current one of a dataset and bring it in sync.

        An existing current workbook is replaced; the new file is compared with
        the stored versions, and stored as a new version if its data is new.

        Raises:
            InputError: If the workbook is already tracked for something else.
            StorageError: If the catalog or project cannot be used.
        """
        existing = self.current(str(project.resolve()), dataset)
        if existing is None:
            entry = self.track(project, source, dataset, dataset_mode(project, dataset))
            if entry is None:
                raise InputError("This workbook is already tracked for another dataset.")
            return entry
        entry = edit_entry(self.path, existing[0].id, source=source)
        update_entries(self.path, (entry.id,))
        return entry
