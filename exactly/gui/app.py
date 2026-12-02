"""The main window: a project with its versions and what changed in each.

Only widgets and event wiring; the logic is in ``project``, ``workflow`` and
``editor``.
"""

from __future__ import annotations

import logging
import shutil
import tempfile
import tkinter as tk
import webbrowser
from collections.abc import Callable, Sequence
from pathlib import Path
from tkinter import filedialog, font, messagebox, simpledialog, ttk

from exactly import display_version
from exactly.domain.definition import TableDef
from exactly.domain.filters import Filter
from exactly.errors import ExactlyError, InputError
from exactly.gui.backup_dialog import BackupsDialog
from exactly.gui.catalog import ProjectIndex
from exactly.gui.catalog_panel import CatalogPanel
from exactly.gui.changes import ChangeModel, build_model
from exactly.gui.changes_dialog import ChangesDialog
from exactly.gui.chart_dialog import ChartDialog
from exactly.gui.common import STRIPE, TITLE, apply_style, guarded, local_text
from exactly.gui.dialogs import (
    DEFINITIONS,
    WORKBOOKS,
    AddRequest,
    AddVersionsDialog,
    DefinitionDialog,
)
from exactly.gui.editor import DefinitionEditor
from exactly.gui.log_panel import LogPanel
from exactly.gui.logbuffer import LogBuffer
from exactly.gui.project import ProjectView
from exactly.gui.search_dialog import SearchDialog
from exactly.gui.settings_dialog import SettingsDialog
from exactly.gui.tasks import Progress, run_blocking
from exactly.gui.workflow import AddResult, Status, Version, add_versions, plan_versions, summarize
from exactly.infrastructure.catalog import default_catalog_path
from exactly.infrastructure.reporting import format_text
from exactly.infrastructure.settings import load_settings, save_settings
from exactly.services.project import rename_snapshot, save_table_definition
from exactly.services.search import ColumnValues, column_values, search_snapshot
from exactly.services.series import collect_series, numeric_columns

logger = logging.getLogger(__name__)

_POLL_MILLISECONDS = 5000
_PROJECTS = [("EXACTLY projects", "*.exactly"), ("All files", "*.*")]
_HINT = (
    "Start with 'Add versions…': choose the saved copies of your workbook. They are "
    "ordered by date and stored as versions, so you can see what changed from one "
    "to the next.\n\nAlready have a project? Use 'Open project…'."
)


class App:
    """Main window."""

    def __init__(self, root: tk.Tk) -> None:
        """Build the window.

        Args:
            root: The Tk root window.
        """
        self.root = root
        self.project = ProjectView()
        self.settings = load_settings()
        self._rows: list[tuple[str, int]] = []
        self._pending: dict[tuple[str, str], TableDef] = {}
        root.title(f"{TITLE} {display_version()}")
        root.geometry("1180x720")
        root.minsize(900, 520)
        apply_style(root)
        self.log_buffer = LogBuffer()
        package_logger = logging.getLogger("exactly")
        package_logger.setLevel(
            logging.DEBUG
        )  # the log tab filters; console handlers have their own level
        package_logger.addHandler(self.log_buffer)
        root.bind("<Destroy>", lambda e: self._detach_log() if e.widget is root else None)
        self.status = tk.StringVar(value="Ready.")
        footer = ttk.Frame(root)
        footer.pack(side="bottom", fill="x")
        self.saved_label = ttk.Label(footer, text="", padding=(14, 4))
        self.saved_label.pack(side="right")
        ttk.Label(footer, textvariable=self.status, style="Muted.TLabel", padding=(14, 4)).pack(
            side="left", fill="x"
        )
        self.tabs = ttk.Notebook(root)
        self.tabs.pack(fill="both", expand=True)
        versions = ttk.Frame(self.tabs)
        catalog = ttk.Frame(self.tabs)
        self._catalog_tab = catalog
        self.tabs.add(versions, text="  Versions  ")
        self.tabs.add(catalog, text="  Catalog  ")
        log = ttk.Frame(self.tabs)
        self.tabs.add(log, text="  Log  ")
        self._build_toolbar(versions)
        self._build_body(versions)
        self.catalog = CatalogPanel(catalog, ProjectIndex(), self._say, self._show_project)
        self.log_panel = LogPanel(log, self.log_buffer)
        self.tabs.bind("<<NotebookTabChanged>>", lambda _e: guarded(self._tab_changed)())
        root.bind("<Control-o>", lambda _e: guarded(self.open_project)())
        root.bind("<Control-a>", lambda _e: guarded(self.add_versions)())
        root.bind("<Control-s>", lambda _e: guarded(self.save)())
        root.protocol("WM_DELETE_WINDOW", self._close)
        self._update_saved()
        root.after(_POLL_MILLISECONDS, self._poll_current)
        logger.info("EXACTLY %s started", display_version())

    # --- saving ------------------------------------------------------------

    def _key(self, dataset: str) -> tuple[str, str]:
        """Key of a definition that is waiting to be saved: the project and the dataset."""
        return (str(self.project.path or ""), dataset)

    def _update_saved(self) -> None:
        """Show whether anything is waiting to be saved."""
        waiting = [dataset for _project, dataset in self._pending]
        if waiting:
            self.saved_label.configure(
                text="● Not saved: definition of " + ", ".join(f"'{d}'" for d in waiting),
                style="Modified.TLabel",
            )
            self.root.title(f"* {TITLE} {display_version()}")
            self.save_button.state(["!disabled"])
        else:
            self.saved_label.configure(text="✓ Everything is saved", style="Added.TLabel")
            self.root.title(f"{TITLE} {display_version()}")
            self.save_button.state(["disabled"])

    def save(self) -> None:
        """Save the definitions that were changed but not yet stored in their project."""
        if not self._pending:
            self._say("Nothing to save: everything is already in the project.")
            return
        pending = dict(self._pending)

        def work(progress: Progress) -> None:
            for (project, dataset), table in pending.items():
                progress(f"Saving the definition of '{dataset}'", None)
                save_table_definition(Path(project), dataset, table)

        run_blocking(self.root, "Saving", work)
        for key in pending:
            self._pending.pop(key, None)
        self._update_saved()
        self._say("Saved. The next versions use the new definition.")

    def _close(self) -> None:
        """Close the window; ask first if something is not saved."""
        if self._pending:
            answer = messagebox.askyesnocancel(
                TITLE, "The definition was changed and is not saved.\nSave it before closing?"
            )
            if answer is None:
                return
            if answer:
                guarded(self.save)()
                if self._pending:  # saving failed: stay
                    return
        self.root.destroy()

    def _detach_log(self) -> None:
        """Stop collecting log entries when the window goes away."""
        logging.getLogger("exactly").removeHandler(self.log_buffer)

    def _say(self, text: str) -> None:
        """Show a message in the status line and keep it in the log."""
        self.status.set(text)
        logger.info("%s", text)

    # --- construction ------------------------------------------------------

    def _build_toolbar(self, parent: tk.Misc) -> None:
        """Create the row of main buttons."""
        bar = ttk.Frame(parent, padding=(14, 12, 14, 6))
        bar.pack(fill="x")
        ttk.Button(
            bar, text="Add versions…", style="Accent.TButton", command=guarded(self.add_versions)
        ).pack(side="left")
        ttk.Button(bar, text="Open project…", command=guarded(self.open_project)).pack(
            side="left", padx=8
        )
        ttk.Button(bar, text="Definition…", command=guarded(self.edit_definition)).pack(side="left")
        self.save_button = ttk.Button(bar, text="Save", command=guarded(self.save))
        self.save_button.pack(side="left", padx=8)
        ttk.Button(bar, text="Settings…", command=guarded(self.open_settings)).pack(side="right")
        self.project_label = ttk.Label(bar, text="No project open", style="Muted.TLabel")
        self.project_label.pack(side="left", padx=12)

    def _build_body(self, parent: tk.Misc) -> None:
        """Create the current-workbook bar, the version list and its buttons."""
        bar = ttk.Frame(parent, padding=(14, 0, 14, 4))
        bar.pack(fill="x")
        ttk.Button(bar, text="Update now", command=guarded(self.update_current)).pack(side="right")
        ttk.Button(bar, text="Set current…", command=guarded(self.set_current)).pack(
            side="right", padx=6
        )
        ttk.Label(bar, text="Current workbook", style="Bold.TLabel").pack(side="left")
        self.current_label = ttk.Label(bar, text="", style="Muted.TLabel")
        self.current_label.pack(side="left", padx=10)

        box = ttk.Frame(parent)
        box.pack(fill="both", expand=True, padx=14, pady=6)
        self.hint = ttk.Label(box, text=_HINT, style="Muted.TLabel", wraplength=760)
        self.hint.pack(anchor="w", pady=(4, 8))
        frame = ttk.Frame(box)
        frame.pack(fill="both", expand=True)
        names = ("dataset", "seq", "saved", "file", "rows", "label", "state")
        self.tree = ttk.Treeview(frame, columns=names, show="headings", selectmode="extended")
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        for ident, title, width in (
            ("dataset", "Dataset", 130),
            ("seq", "#", 40),
            ("saved", "File saved", 140),
            ("file", "File", 260),
            ("rows", "Rows", 70),
            ("label", "Name", 200),
            ("state", "", 80),
        ):
            self.tree.heading(ident, text=title)
            self.tree.column(ident, width=width, anchor="w")
        self.tree.tag_configure("stripe", background=STRIPE)
        self.tree.tag_configure("current", font=self._bold_font())
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", lambda _e: guarded(self.show_changes)())
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._refresh_current())

        buttons = ttk.Frame(box)
        buttons.pack(fill="x", pady=(8, 0))
        ttk.Button(
            buttons,
            text="Show changes…",
            style="Accent.TButton",
            command=guarded(self.show_changes),
        ).pack(side="left")
        ttk.Button(buttons, text="Rename…", command=guarded(self.rename)).pack(side="left", padx=6)
        ttk.Button(buttons, text="Search…", command=guarded(self.open_search)).pack(side="left")
        ttk.Button(buttons, text="Chart…", command=guarded(self.open_chart)).pack(
            side="left", padx=6
        )
        ttk.Button(buttons, text="Backups…", command=guarded(self.open_backups)).pack(side="left")
        ttk.Button(
            buttons, text="Export definition…", command=guarded(self.export_definition)
        ).pack(side="left", padx=6)
        ttk.Label(
            buttons,
            text="Double-click a version to see what changed in it.",
            style="Muted.TLabel",
        ).pack(side="left", padx=12)

    @staticmethod
    def _bold_font() -> font.Font:
        """The default font in bold."""
        bold = font.nametofont("TkDefaultFont").copy()
        bold.configure(weight="bold")
        return bold

    def _tab_changed(self) -> None:
        """Refresh the catalog when its tab is shown."""
        if self.tabs.select() == str(self._catalog_tab):
            self.catalog.refresh()

    def _show_project(self, path: Path) -> None:
        """Open a project and switch to the versions tab."""
        self.open_project(path)
        self.tabs.select(0)

    # --- projects ----------------------------------------------------------

    def open_project(self, path: Path | None = None) -> None:
        """Ask for a project file (unless given) and list its versions."""
        if path is None:
            chosen = filedialog.askopenfilename(title="Open project", filetypes=_PROJECTS)
            if not chosen:
                return
            path = Path(chosen)
        self.project.open_project(path)
        self._remember(path)
        self._refresh_list()
        self._say(f"Opened {path.name}")

    def _track_newest(self, project: Path, request: AddRequest) -> None:
        """Track the newest workbook of a batch so the catalog can watch it."""
        newest = request.versions[-1].path
        try:
            run_blocking(
                self.root,
                "Adding the workbook to the catalog",
                lambda _progress: self.catalog.index.track(project, newest, request.dataset),
            )
            self.catalog.refresh()
        except ExactlyError as exc:
            logger.warning("Could not track %s: %s", newest, exc)

    def open_settings(self) -> None:
        """Show the settings and apply what was changed."""
        old = self.settings
        result = SettingsDialog(self.root, old).result
        if result is None or result == old:
            return
        save_settings(result)
        self.settings = result
        new_path = default_catalog_path()
        if new_path != self.catalog.index.path:
            self._move_catalog(self.catalog.index.path, new_path)
            self.catalog.use_catalog(new_path)
        self._say("Settings saved.")

    def _move_catalog(self, old: Path, new: Path) -> None:
        """Offer to copy the catalog to its new place."""
        if (
            old.is_file()
            and not new.exists()
            and messagebox.askyesno(TITLE, f"Copy the existing catalog to\n{new} ?")
        ):
            try:
                new.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(old, new)
            except OSError as exc:
                raise InputError(f"Cannot copy the catalog: {exc.strerror or exc}.") from exc

    def _remember(self, project: Path) -> None:
        """List the project in the catalog; a catalog problem must not block the work."""
        try:
            self.catalog.index.register(project)
            self.catalog.refresh()
        except ExactlyError as exc:
            logger.warning("Could not update the catalog: %s", exc)
            self._say(f"Catalog not updated: {exc}")

    def _refresh_list(self, select: tuple[str, int] | None = None) -> None:
        """Show the project's versions; optionally select one."""
        path = self.project.path
        self.project_label.configure(text=str(path) if path else "No project open")
        self.tree.delete(*self.tree.get_children())
        self._rows = []
        snapshots = self.project.snapshots()
        newest = {info.dataset: info.seq for info in snapshots}
        for index, info in enumerate(snapshots):
            self._rows.append((info.dataset, info.seq))
            is_current = newest[info.dataset] == info.seq
            tags = ["stripe"] if index % 2 else []
            if is_current:
                tags.append("current")
            self.tree.insert(
                "",
                "end",
                iid=str(index),
                tags=tuple(tags),
                values=(
                    info.dataset,
                    info.seq,
                    local_text(info.source.modified_at),
                    info.source.name,
                    info.row_count,
                    info.label or "",
                    "● current" if is_current else "",
                ),
            )
        if self._rows:
            self.hint.pack_forget()
            target = self._rows.index(select) if select in self._rows else len(self._rows) - 1
            self.tree.selection_set(str(target))
            self.tree.see(str(target))
        else:
            self.hint.pack(anchor="w", pady=(4, 8), before=self.tree.master)
        self._refresh_current()

    def _chosen_project(self, first_file: Path) -> Path:
        """The open project, or ask where a new one should be saved."""
        if self.project.path is not None:
            return self.project.path
        chosen = filedialog.asksaveasfilename(
            title="Where should the project be saved? (an existing one is added to)",
            defaultextension=".exactly",
            filetypes=_PROJECTS,
            initialdir=str(first_file.parent),
            initialfile="project.exactly",
            confirmoverwrite=False,
        )
        if not chosen:
            raise _CancelledError
        path = Path(chosen)
        if path.is_file():
            self.project.open_project(path)
        return path

    # --- adding versions ---------------------------------------------------

    def add_versions(self, paths: Sequence[Path] | None = None) -> None:
        """Choose workbooks (unless given), order them by date and store them.

        Args:
            paths: Workbooks to add; ask the user when not given.
        """
        if paths is None:
            chosen = filedialog.askopenfilenames(
                title="Choose the workbook versions", filetypes=WORKBOOKS
            )
            if not chosen:
                return
            paths = [Path(p) for p in chosen]
        versions = plan_versions(paths, self.settings.label_with_time)
        try:
            project = self._chosen_project(versions[0].path)
        except _CancelledError:
            return
        dialog = AddVersionsDialog(
            self.root, versions, self.project.datasets(), versions[0].path.parent
        )
        request = dialog.result
        if request is None:
            return
        editor = self._definition_for(request)
        if editor is None:
            return
        self._store(project, request, editor)

    def _definition_for(self, request: AddRequest) -> DefinitionEditor | None:
        """Prepare the definition for the new versions, asking if needed.

        Returns:
            An editor holding the definition, or ``None`` if the user cancelled.
        """
        first = request.versions[0].path
        editor = DefinitionEditor()

        def load(progress: Progress) -> TableDef | None:
            progress(f"Reading {first.name}", None)
            editor.open_workbook(first)
            editor.table_id = request.dataset
            stored = self._pending.get(self._key(request.dataset))
            if stored is None and request.dataset in self.project.datasets():
                stored = self.project.stored_definition(request.dataset)
            if stored is not None:
                editor.apply_table_definition(stored)
                editor.table_id = request.dataset
            return stored

        stored = run_blocking(self.root, "Reading the workbook", load)
        if (stored is None or request.review) and not DefinitionDialog(self.root, editor).accepted:
            return None
        return editor

    def edit_definition(self) -> None:
        """Change the column definition used for the next versions of a dataset."""
        datasets = self.project.datasets()
        selected = self._selection()
        if not datasets:
            raise InputError("Open a project or add versions first.")
        if selected:
            dataset = selected[0][0]
        elif len(datasets) == 1:
            dataset = datasets[0]
        else:
            raise InputError("Select a version of the dataset first.")
        chosen = filedialog.askopenfilename(
            title=f"Choose any workbook of '{dataset}' to show its columns", filetypes=WORKBOOKS
        )
        if not chosen:
            return
        editor = DefinitionEditor()
        workbook = Path(chosen)

        def load(progress: Progress) -> None:
            progress(f"Reading {workbook.name}", None)
            editor.open_workbook(workbook)
            stored = self._pending.get(self._key(dataset)) or self.project.stored_definition(
                dataset
            )
            if stored is not None:
                editor.apply_table_definition(stored)
            editor.table_id = dataset

        run_blocking(self.root, "Reading the workbook", load)
        if DefinitionDialog(self.root, editor).accepted:
            self._pending[self._key(dataset)] = editor.table_definition()
            self._update_saved()
            self._say(f"Definition of '{dataset}' changed; save it or add versions.")

    def _store(self, project: Path, request: AddRequest, editor: DefinitionEditor) -> None:
        """Store the versions and show how it went."""

        def work(progress: Progress) -> list[AddResult]:
            def report(index: int, total: int, version: Version) -> None:
                progress(f"Storing {index + 1} of {total}: {version.path.name}", index / total)

            return add_versions(
                project,
                editor.table_definition(),
                request.dataset,
                request.versions,
                backups_keep=self.settings.backups_keep,
                include_author=self.settings.include_author,
                backup_first=self.settings.backup_before_store,
                progress=report,
            )

        results = run_blocking(self.root, "Storing versions", work)
        self.project.open_project(project)
        self._remember(project)
        if any(r.status is not Status.FAILED for r in results):
            self._track_newest(project, request)
        stored = [r for r in results if r.status is Status.STORED]
        newest = None
        if stored:
            infos = [i for i in self.project.snapshots() if i.dataset == request.dataset]
            newest = (request.dataset, infos[-1].seq)
        self._pending.pop(self._key(request.dataset), None)  # stored with the versions
        self._update_saved()
        self._refresh_list(select=newest)
        failed = any(r.status is Status.FAILED for r in results)
        shown = messagebox.showwarning if failed else messagebox.showinfo
        shown(TITLE, summarize(results))
        self._say(f"Stored {len(stored)} of {len(results)} versions.")

    # --- changes -----------------------------------------------------------

    def _selection(self) -> list[tuple[str, int]]:
        """The selected versions as ``(dataset, number)``, in list order."""
        return [self._rows[i] for i in sorted(int(x) for x in self.tree.selection())]

    def _pair(self) -> tuple[str, int | None, int]:
        """What to compare: one version with the one before it, or two chosen.

        Raises:
            InputError: If the selection does not describe a comparison.
        """
        selected = self._selection()
        if len(selected) == 1:
            dataset, seq = selected[0]
            return dataset, (seq - 1 if seq > 1 else None), seq
        if len(selected) == 2 and selected[0][0] == selected[1][0]:
            return selected[0][0], selected[0][1], selected[1][1]
        raise InputError("Select one version, or two versions of the same dataset.")

    def show_changes(self) -> None:
        """Open a window with what changed in the selected version (or between two)."""
        dataset, first, second = self._pair()
        project = self.project.path
        if first is None or project is None:
            raise InputError("The first version has nothing to compare with.")
        heading = (
            f"Version {second} of {dataset}"
            if first == second - 1
            else f"Version {first} → {second} of {dataset}"
        )

        def load(where: Filter | None) -> tuple[ChangeModel, Callable[[], str]]:
            name, result = run_blocking(
                self.root,
                "Comparing versions",
                lambda _progress: self.project.diff(dataset, first, second, where),
            )
            model = run_blocking(self.root, "Preparing the view", lambda _p: build_model(result))

            def text_report() -> str:
                return run_blocking(
                    self.root,
                    "Preparing the text report",
                    lambda _p: format_text(result, f"{name} #{first}", f"{name} #{second}"),
                )

            return model, text_report

        ChangesDialog(
            self.root,
            heading,
            load,
            lambda where: self.show_report(where),
            lambda where: self.save_report(where),
            self._columns_of(dataset, (first, second)),
            self._choices_for(project, dataset, [first, second]),
        )

    def _columns_of(self, dataset: str, seqs: Sequence[int]) -> list[str]:
        """The column names of some versions of a dataset (all of them, in order)."""
        names: dict[str, None] = {}
        for info in self.project.snapshots():
            if info.dataset == dataset and info.seq in seqs:
                names.update(dict.fromkeys(info.columns))
        return list(names)

    def _choices_for(
        self, project: Path, dataset: str, seqs: Sequence[int]
    ) -> Callable[[str], ColumnValues]:
        """A function that lists the values of a column for the filter pick lists."""

        def choices(column: str) -> ColumnValues:
            return run_blocking(
                self.root,
                f"Reading the values of {column}",
                lambda _p: column_values(project, dataset, seqs, column),
            )

        return choices

    def open_search(self) -> None:
        """Open the window that finds rows of a version with a filter."""
        project = self.project.path
        selected = self._selection()
        dataset = self._current_dataset()
        if project is None or dataset is None:
            raise InputError("Open a project and select a version of the dataset first.")
        infos = [i for i in self.project.snapshots() if i.dataset == dataset]
        if not infos:
            raise InputError(f"'{dataset}' has no versions.")
        start = selected[0][1] if selected else infos[-1].seq
        SearchDialog(
            self.root,
            dataset,
            infos,
            start,
            lambda seq, where: run_blocking(
                self.root,
                "Searching",
                lambda _p: search_snapshot(project, dataset, seq, where),
            ),
            lambda seq: self._choices_for(project, dataset, [seq]),
        )

    def open_backups(self) -> None:
        """Open the window with the backup copies of the project."""
        project = self.project.path
        if project is None:
            raise InputError("Open a project first.")
        BackupsDialog(self.root, project, self.settings.backups_keep, self._project_replaced)

    def _project_replaced(self) -> None:
        """Read the project again after it was replaced by a backup."""
        project = self.project.path
        if project is not None:
            self.project.open_project(project)
            self._refresh_list()
            self.catalog.refresh()
            self._say(f"{project.name} was restored from a backup.")

    def open_chart(self) -> None:
        """Open the time chart of a numeric column of the selected dataset."""
        project = self.project.path
        dataset = self._current_dataset()
        if project is None or dataset is None:
            raise InputError("Open a project and select a version of the dataset first.")
        columns = run_blocking(
            self.root, "Looking for numeric columns", lambda _p: numeric_columns(project, dataset)
        )
        if not columns:
            raise InputError(f"'{dataset}' has no numeric column to chart.")
        seqs = [i.seq for i in self.project.snapshots() if i.dataset == dataset]
        ChartDialog(
            self.root,
            dataset,
            columns,
            lambda column, where: collect_series(project, dataset, column, where),
            self._columns_of(dataset, seqs[-1:]),
            self._choices_for(project, dataset, seqs[-1:]),
        )

    def rename(self) -> None:
        """Give the selected version another name."""
        project = self.project.path
        selected = self._selection()
        if project is None or len(selected) != 1:
            raise InputError("Select exactly one version.")
        dataset, seq = selected[0]
        current = next(
            (
                i.label or ""
                for i in self.project.snapshots()
                if (i.dataset, i.seq) == (dataset, seq)
            ),
            "",
        )
        name = simpledialog.askstring(
            TITLE, f"Name of version {seq} of '{dataset}':", initialvalue=current
        )
        if name is None:
            return
        rename_snapshot(project, dataset, seq, name)
        self.project.open_project(project)
        self._refresh_list(select=(dataset, seq))
        self._say(f"Version {seq} of '{dataset}' renamed.")

    # --- the current workbook ----------------------------------------------

    def _current_dataset(self) -> str | None:
        """The dataset the current-workbook bar is about."""
        selected = self._selection()
        if selected:
            return selected[0][0]
        datasets = self.project.datasets()
        return datasets[0] if len(datasets) == 1 else None

    def _refresh_current(self) -> None:
        """Show the state of the current workbook of the selected dataset."""
        project = self.project.path
        dataset = self._current_dataset() if project else None
        if project is None or dataset is None:
            self.current_label.configure(text="open a project first", style="Muted.TLabel")
            return
        try:
            found = self.catalog.index.current(str(project.resolve()), dataset)
        except ExactlyError as exc:
            logger.debug("Cannot read the catalog: %s", exc)
            found = None
        if found is None:
            self.current_label.configure(
                text=f"none for '{dataset}'. 'Set current…' picks the file you work in.",
                style="Muted.TLabel",
            )
            return
        entry, state = found
        texts = {
            "unchanged": ("up to date", "Added.TLabel"),
            "changed": ("changed since the last version: press Update now", "Modified.TLabel"),
            "new": ("not stored yet: press Update now", "Modified.TLabel"),
            "missing": ("the file is missing", "Removed.TLabel"),
            "disabled": ("switched off in the catalog", "Muted.TLabel"),
        }
        note, style = texts.get(state, (state, "Muted.TLabel"))
        where = Path(entry.source_path)
        self.current_label.configure(
            text=f"{where.name} ({where.parent.name or where.parent})  ·  {note}", style=style
        )

    def _poll_current(self) -> None:
        """Look at the current workbook now and then (a cheap size and time check)."""
        try:
            self._refresh_current()
        finally:
            self.root.after(_POLL_MILLISECONDS, self._poll_current)

    def set_current(self) -> None:
        """Choose the workbook that is worked in; later versions come from it."""
        project = self.project.path
        dataset = self._current_dataset()
        if project is None or dataset is None:
            raise InputError("Open a project and select a version of the dataset first.")
        chosen = filedialog.askopenfilename(
            title=f"The workbook you keep working in for '{dataset}'", filetypes=WORKBOOKS
        )
        if not chosen:
            return
        source = Path(chosen)
        run_blocking(
            self.root,
            "Setting the current workbook",
            lambda _p: self.catalog.index.set_current(project, dataset, source),
        )
        self.catalog.refresh()
        self.project.open_project(project)
        self._refresh_list()
        self._say(f"'{source.name}' is now the current workbook of '{dataset}'.")

    def update_current(self) -> None:
        """Store the current workbook as a new version if it has changed."""
        project = self.project.path
        dataset = self._current_dataset()
        found = (
            self.catalog.index.current(str(project.resolve()), dataset)
            if project and dataset
            else None
        )
        if project is None or dataset is None or found is None:
            raise InputError("There is no current workbook. Use 'Set current…' first.")
        entry = found[0]
        results = run_blocking(
            self.root,
            "Checking the current workbook",
            lambda _p: self.catalog.index.update((entry.id,)),
        )
        self.project.open_project(project)
        self._refresh_list()
        self.catalog.refresh()
        self._say(f"{entry.name}: {results[0].status} ({results[0].message})")

    def _report(self, where: Filter | None = None) -> str:
        """HTML report for the selection (only the rows of a filter, if given)."""
        dataset, first, second = self._pair()
        if first is None:
            raise InputError("The first version has nothing to compare with.")
        return run_blocking(
            self.root,
            "Preparing the report",
            lambda _progress: self.project.report_html(dataset, first, second, where),
        )

    def show_report(self, where: Filter | None = None) -> None:
        """Open the HTML report for the selection in the browser."""
        report = self._report(where)
        with tempfile.NamedTemporaryFile(
            "w", suffix=".html", prefix="exactly-", delete=False, encoding="utf-8"
        ) as handle:
            handle.write(report)
        webbrowser.open(Path(handle.name).as_uri())

    def save_report(self, where: Filter | None = None) -> None:
        """Save the HTML report for the selection as a file."""
        report = self._report(where)
        chosen = filedialog.asksaveasfilename(
            title="Save report", defaultextension=".html", filetypes=[("HTML", "*.html")]
        )
        if chosen:
            Path(chosen).write_text(report, encoding="utf-8")
            self._say(f"Saved {chosen}")

    def export_definition(self) -> None:
        """Save the definition stored with the selected version."""
        selected = self._selection()
        if len(selected) != 1:
            raise InputError("Select exactly one version.")
        chosen = filedialog.asksaveasfilename(
            title="Export definition", defaultextension=".json", filetypes=DEFINITIONS
        )
        if chosen:
            self.project.export_definition(selected[0][0], selected[0][1], Path(chosen))
            self._say(f"Saved {chosen}")


class _CancelledError(Exception):
    """The user closed a chooser; nothing to report."""


def run_gui(workbook: Path | None = None, project: Path | None = None) -> None:
    """Open the window and run until it is closed.

    Args:
        workbook: Workbooks to add at start (opens the "add versions" list).
        project: A project to open at start.

    Raises:
        InputError: If no display is available.
    """
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        raise InputError(f"Cannot open a window: {exc}.") from exc
    app = App(root)
    if project is not None:
        guarded(lambda: app.open_project(project))()
    if workbook is not None:
        guarded(lambda: app.add_versions([workbook]))()
    root.mainloop()
