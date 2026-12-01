"""The main window: a project with its versions and what changed in each.

Only widgets and event wiring; the logic is in ``project``, ``workflow`` and
``editor``.
"""

from __future__ import annotations

import logging
import shutil
import sys
import tempfile
import tkinter as tk
import webbrowser
from collections.abc import Sequence
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from exactly import display_version
from exactly.domain.definition import TableDef
from exactly.errors import ExactlyError, InputError
from exactly.gui.catalog import ProjectIndex
from exactly.gui.catalog_panel import CatalogPanel
from exactly.gui.common import STRIPE, TITLE, apply_style, guarded, local_text
from exactly.gui.dialogs import (
    DEFINITIONS,
    WORKBOOKS,
    AddRequest,
    AddVersionsDialog,
    DefinitionDialog,
)
from exactly.gui.editor import DefinitionEditor
from exactly.gui.project import ProjectView
from exactly.gui.settings_dialog import SettingsDialog
from exactly.gui.tasks import Progress, run_blocking
from exactly.gui.workflow import AddResult, Status, Version, add_versions, plan_versions, summarize
from exactly.infrastructure.catalog import default_catalog_path
from exactly.infrastructure.settings import load_settings, save_settings

logger = logging.getLogger(__name__)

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
        self._pending: dict[str, TableDef] = {}
        root.title(f"{TITLE} {display_version()}")
        root.geometry("1180x720")
        root.minsize(900, 520)
        apply_style(root)
        self.status = tk.StringVar(value="Ready.")
        ttk.Label(root, textvariable=self.status, style="Muted.TLabel", padding=(14, 4)).pack(
            side="bottom", fill="x"
        )
        self.tabs = ttk.Notebook(root)
        self.tabs.pack(fill="both", expand=True)
        versions = ttk.Frame(self.tabs)
        catalog = ttk.Frame(self.tabs)
        self._catalog_tab = catalog
        self.tabs.add(versions, text="  Versions  ")
        self.tabs.add(catalog, text="  Catalog  ")
        self._build_toolbar(versions)
        self._build_body(versions)
        self.catalog = CatalogPanel(catalog, ProjectIndex(), self.status, self._show_project)
        self.tabs.bind("<<NotebookTabChanged>>", lambda _e: guarded(self._tab_changed)())
        root.bind("<Control-o>", lambda _e: guarded(self.open_project)())
        root.bind("<Control-a>", lambda _e: guarded(self.add_versions)())
        self._show_text(_HINT, "")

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
        ttk.Button(bar, text="Settings…", command=guarded(self.open_settings)).pack(side="right")
        self.project_label = ttk.Label(bar, text="No project open", style="Muted.TLabel")
        self.project_label.pack(side="left", padx=12)

    def _build_body(self, parent: tk.Misc) -> None:
        """Create the version list and the changes pane."""
        panes = ttk.PanedWindow(parent, orient="horizontal")
        panes.pack(fill="both", expand=True, padx=14, pady=6)

        left = ttk.Frame(panes)
        names = ("dataset", "seq", "saved", "file", "rows", "label")
        self.tree = ttk.Treeview(left, columns=names, show="headings", selectmode="extended")
        scroll = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        for ident, title, width in (
            ("dataset", "Dataset", 110),
            ("seq", "#", 36),
            ("saved", "File saved", 130),
            ("file", "File", 160),
            ("rows", "Rows", 56),
            ("label", "Label", 120),
        ):
            self.tree.heading(ident, text=title)
            self.tree.column(ident, width=width, anchor="w")
        self.tree.tag_configure("stripe", background=STRIPE)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", lambda _e: guarded(self._show_changes)())
        panes.add(left, weight=5)

        right = ttk.Frame(panes, padding=(12, 0, 0, 0))
        self.heading = ttk.Label(right, text="Changes", style="Title.TLabel")
        self.heading.pack(anchor="w")
        self.summary = ttk.Label(right, text="", style="Bold.TLabel")
        self.summary.pack(anchor="w", pady=(2, 6))
        box = ttk.Frame(right)
        box.pack(fill="both", expand=True)
        self.text = tk.Text(box, wrap="none", state="disabled", relief="flat", borderwidth=0)
        self.text.configure(font=("Consolas" if sys.platform == "win32" else "monospace", 10))
        vertical = ttk.Scrollbar(box, orient="vertical", command=self.text.yview)
        horizontal = ttk.Scrollbar(right, orient="horizontal", command=self.text.xview)
        self.text.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.text.pack(side="left", fill="both", expand=True)
        vertical.pack(side="right", fill="y")
        horizontal.pack(fill="x")
        buttons = ttk.Frame(right)
        buttons.pack(fill="x", pady=(8, 0))
        self.report_button = ttk.Button(
            buttons, text="Open report in browser", command=guarded(self.show_report)
        )
        self.report_button.pack(side="left")
        ttk.Button(buttons, text="Save report…", command=guarded(self.save_report)).pack(
            side="left", padx=6
        )
        ttk.Button(
            buttons, text="Export definition…", command=guarded(self.export_definition)
        ).pack(side="left")
        panes.add(right, weight=4)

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
        self.status.set(f"Opened {path.name}")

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
        self.status.set("Settings saved.")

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
            self.status.set(f"Catalog not updated: {exc}")

    def _refresh_list(self, select: tuple[str, int] | None = None) -> None:
        """Show the project's versions; optionally select one."""
        path = self.project.path
        self.project_label.configure(text=str(path) if path else "No project open")
        self.tree.delete(*self.tree.get_children())
        self._rows = []
        for index, info in enumerate(self.project.snapshots()):
            self._rows.append((info.dataset, info.seq))
            self.tree.insert(
                "",
                "end",
                iid=str(index),
                tags=("stripe",) if index % 2 else (),
                values=(
                    info.dataset,
                    info.seq,
                    local_text(info.source.modified_at),
                    info.source.name,
                    info.row_count,
                    info.label or "",
                ),
            )
        target = self._rows.index(select) if select in self._rows else len(self._rows) - 1
        if target >= 0:
            self.tree.selection_set(str(target))
            self.tree.see(str(target))
        else:
            self._show_text(_HINT, "")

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
            stored = self._pending.get(request.dataset)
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
            stored = self._pending.get(dataset) or self.project.stored_definition(dataset)
            if stored is not None:
                editor.apply_table_definition(stored)
            editor.table_id = dataset

        run_blocking(self.root, "Reading the workbook", load)
        if DefinitionDialog(self.root, editor).accepted:
            self._pending[dataset] = editor.table_definition()
            self.status.set(f"Definition of '{dataset}' changed; it applies to the next versions.")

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
        self._refresh_list(select=newest)
        failed = any(r.status is Status.FAILED for r in results)
        shown = messagebox.showwarning if failed else messagebox.showinfo
        shown(TITLE, summarize(results))
        self.status.set(f"Stored {len(stored)} of {len(results)} versions.")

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

    def _show_changes(self) -> None:
        """Show what changed in the selected version."""
        if not self.tree.selection():
            return
        try:
            dataset, first, second = self._pair()
        except InputError as exc:
            self._show_text(str(exc), "")
            return
        summary, text = run_blocking(
            self.root,
            "Comparing versions",
            lambda _progress: self.project.changes(dataset, first, second),
        )
        heading = (
            f"Version {second} of {dataset}"
            if first is None or first == second - 1
            else f"Version {first} → {second} of {dataset}"
        )
        self.heading.configure(text=heading)
        self._show_text(text or "Nothing to show.", summary)

    def _show_text(self, text: str, summary: str) -> None:
        """Put text into the read-only pane."""
        self.summary.configure(text=summary)
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("1.0", text)
        self.text.configure(state="disabled")

    def _report(self) -> str:
        """HTML report for the selection."""
        dataset, first, second = self._pair()
        if first is None:
            raise InputError("The first version has nothing to compare with.")
        return run_blocking(
            self.root,
            "Preparing the report",
            lambda _progress: self.project.report_html(dataset, first, second),
        )

    def show_report(self) -> None:
        """Open the HTML report for the selection in the browser."""
        report = self._report()
        with tempfile.NamedTemporaryFile(
            "w", suffix=".html", prefix="exactly-", delete=False, encoding="utf-8"
        ) as handle:
            handle.write(report)
        webbrowser.open(Path(handle.name).as_uri())

    def save_report(self) -> None:
        """Save the HTML report for the selection as a file."""
        report = self._report()
        chosen = filedialog.asksaveasfilename(
            title="Save report", defaultextension=".html", filetypes=[("HTML", "*.html")]
        )
        if chosen:
            Path(chosen).write_text(report, encoding="utf-8")
            self.status.set(f"Saved {chosen}")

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
            self.status.set(f"Saved {chosen}")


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
