"""The catalog tab: the index of projects and the workbooks tracked in them."""

from __future__ import annotations

import tkinter as tk
import webbrowser
from collections.abc import Callable
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Literal

from exactly.domain.catalog import CatalogEntry, EntryResult
from exactly.errors import InputError
from exactly.gui.catalog import ProjectIndex
from exactly.gui.common import TITLE, guarded, local_text
from exactly.gui.dialogs import WORKBOOKS
from exactly.gui.tasks import run_blocking
from exactly.infrastructure.reporting import format_batch
from exactly.services.projects import ProjectSummary

_PROJECTS = [("EXACTLY projects", "*.exactly"), ("All files", "*.*")]
_PROJECT_COLOURS = {"missing": "#fde2e2", "unreadable": "#fff4cc"}
_TRACKED_COLOURS = {"changed": "#fff4cc", "new": "#e6f2ff", "missing": "#fde2e2"}


class CatalogPanel:
    """Widgets of the catalog tab."""

    def __init__(
        self,
        parent: tk.Misc,
        index: ProjectIndex,
        say: Callable[[str], None],
        open_project: Callable[[Path], None],
        add_sheets: Callable[[CatalogEntry], None] | None = None,
        purge: Callable[[CatalogEntry], None] | None = None,
        stored: Callable[[], None] | None = None,
    ) -> None:
        """Build the tab.

        Args:
            parent: The tab frame.
            index: The catalog to show.
            say: Shows a message in the status line (and the log).
            open_project: Called with a project path to show it in the versions tab.
            add_sheets: Called with a tracked entry to track more sheets of its workbook.
            purge: Called with a tracked entry to delete its dataset's versions from the project.
            stored: Called after "Check and update" ran, so an open project can show the
                versions that were stored.
        """
        self.parent = parent
        self.index = index
        self._say = say
        self._open_project = open_project
        self._add_sheets = add_sheets
        self._purge = purge
        self._stored = stored
        self._projects: list[ProjectSummary] = []
        self._tracked: list[CatalogEntry] = []

        top = ttk.Frame(parent, padding=(14, 12, 14, 6))
        top.pack(fill="x")
        ttk.Button(
            top,
            text="Check and update all",
            style="Accent.TButton",
            command=guarded(lambda: self.update_all()),
        ).pack(side="left")
        ttk.Button(top, text="Add project…", command=guarded(self.add_project)).pack(
            side="left", padx=8
        )
        ttk.Button(top, text="Find projects in folder…", command=guarded(self.add_folder)).pack(
            side="left"
        )
        ttk.Button(top, text="Refresh", command=guarded(self.refresh)).pack(side="left", padx=8)
        self.path_label = ttk.Label(top, text=str(index.path), style="Muted.TLabel")
        self.path_label.pack(side="left", padx=12)

        panes = ttk.PanedWindow(parent, orient="vertical")
        panes.pack(fill="both", expand=True, padx=14, pady=6)
        panes.add(self._build_projects(panes), weight=3)
        panes.add(self._build_tracked(panes), weight=2)
        self.refresh()

    # --- construction ------------------------------------------------------

    def _tree(
        self,
        parent: tk.Misc,
        columns: tuple[tuple[str, str, int], ...],
        mode: Literal["browse", "extended"],
    ) -> ttk.Treeview:
        """Create a list with a scroll bar and the given ``(id, title, width)`` columns."""
        frame = ttk.Frame(parent)
        frame.pack(fill="both", expand=True)
        tree = ttk.Treeview(
            frame, columns=[c[0] for c in columns], show="headings", selectmode=mode, height=6
        )
        scroll = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        for ident, title, width in columns:
            tree.heading(ident, text=title)
            tree.column(ident, width=width, anchor="w")
        tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        return tree

    def _context_menu(
        self, tree: ttk.Treeview, items: tuple[tuple[str, Callable[[], None]], ...]
    ) -> None:
        """Open a menu with the actions of a list on the right mouse button."""
        menu = tk.Menu(tree, tearoff=False)
        for text, action in items:
            menu.add_command(label=text, command=guarded(action))

        def popup(event: tk.Event) -> None:  # type: ignore[type-arg]
            row = tree.identify_row(event.y)
            if row and row not in tree.selection():
                tree.selection_set(row)
            if row:
                try:
                    menu.tk_popup(event.x_root, event.y_root)
                finally:
                    menu.grab_release()

        tree.bind("<Button-3>", popup)

    def _build_projects(self, parent: tk.Misc) -> ttk.Frame:
        """The list of projects with its buttons."""
        box = ttk.Frame(parent)
        ttk.Label(box, text="Projects", style="Title.TLabel").pack(anchor="w")
        buttons = ttk.Frame(box)  # packed before the list so it is never cut off
        buttons.pack(side="bottom", fill="x", pady=(6, 0))
        self.projects_tree = self._tree(
            box,
            (
                ("project", "Project", 170),
                ("datasets", "Datasets", 140),
                ("versions", "Versions", 84),
                ("latest", "Latest file", 130),
                ("opened", "Last used", 130),
                ("note", "Note", 150),
                ("status", "Status", 80),
                ("folder", "Folder", 300),
            ),
            "browse",
        )
        for tag, colour in _PROJECT_COLOURS.items():
            self.projects_tree.tag_configure(tag, background=colour)
        self.projects_tree.bind("<<TreeviewSelect>>", lambda _e: self._show_tracked())
        self.projects_tree.bind("<Double-1>", lambda _e: guarded(self.open_selected)())
        self.projects_tree.bind("<Delete>", lambda _e: guarded(self.forget)())
        self._context_menu(
            self.projects_tree,
            (
                ("Open project", self.open_selected),
                ("Note…", self.edit_note),
                ("Remove from list…", self.forget),
            ),
        )
        for text, action in (
            ("Open project", self.open_selected),
            ("Note…", self.edit_note),
            ("Remove from list…", self.forget),
        ):
            ttk.Button(buttons, text=text, command=guarded(action)).pack(side="left", padx=(0, 6))
        return box

    def _build_tracked(self, parent: tk.Misc) -> ttk.Frame:
        """The tracked workbooks of the selected project with their buttons."""
        box = ttk.Frame(parent, padding=(0, 10, 0, 0))
        self.tracked_title = ttk.Label(box, text="Tracked workbooks", style="Title.TLabel")
        self.tracked_title.pack(anchor="w")
        ttk.Label(
            box,
            text="yellow: changed since the last update · blue: not stored yet · "
            "red: file missing · grey: switched off",
            style="Muted.TLabel",
        ).pack(side="bottom", anchor="w", pady=(4, 0))
        buttons = ttk.Frame(box)  # packed before the list so it is never cut off
        buttons.pack(side="bottom", fill="x", pady=(6, 0))
        self.tracked_tree = self._tree(
            box,
            (
                ("name", "Workbook", 150),
                ("dataset", "Dataset", 130),
                ("sheet", "Sheet", 100),
                ("status", "Status", 80),
                ("path", "File", 280),
                ("last", "Last #", 72),
                ("checked", "Checked", 130),
                ("note", "Note", 150),
            ),
            "extended",
        )
        for tag, colour in _TRACKED_COLOURS.items():
            self.tracked_tree.tag_configure(tag, background=colour)
        self.tracked_tree.tag_configure("disabled", foreground="#9ca3af")
        self.tracked_tree.bind("<Delete>", lambda _e: guarded(self.untrack)())
        self._context_menu(
            self.tracked_tree,
            (
                ("Check and update", lambda: self.update_all(selected_project=True)),
                ("Enable / disable", self.toggle),
                ("Stop tracking…", self.untrack),
                ("Unfollow and delete versions…", self.unfollow_and_delete),
            ),
        )
        first = ttk.Frame(buttons)
        first.pack(fill="x")
        second = ttk.Frame(buttons)
        second.pack(fill="x", pady=(6, 0))
        for row, text, action in (
            (first, "Track workbook…", self.track),
            (first, "Track another sheet…", self.track_sheets),
            (first, "Check and update", lambda: self.update_all(selected_project=True)),
            (first, "Make reports…", self.reports),
            (second, "Enable / disable", self.toggle),
            (second, "Stop tracking…", self.untrack),
            (second, "Unfollow and delete…", self.unfollow_and_delete),
        ):
            ttk.Button(row, text=text, command=guarded(action)).pack(side="left", padx=(0, 6))
        return box

    # --- lists -------------------------------------------------------------

    def use_catalog(self, path: Path) -> None:
        """Switch to another catalog file."""
        self.index.path = path
        self.path_label.configure(text=str(path))
        self.refresh()

    def refresh(self) -> None:
        """Show the projects and the tracked workbooks of the selected one."""
        selected = self._selected_path()
        self._projects = self.index.summaries()
        tree = self.projects_tree
        tree.delete(*tree.get_children())
        for number, row in enumerate(self._projects):
            path = Path(row.record.path)
            tree.insert(
                "",
                "end",
                iid=str(number),
                tags=(row.status,) if row.status in _PROJECT_COLOURS else (),
                values=(
                    path.name,
                    ", ".join(row.datasets),
                    row.versions if row.status == "ok" else "",
                    local_text(row.latest),
                    local_text(row.record.last_opened),
                    row.record.note or "",
                    row.status,
                    str(path.parent),
                ),
            )
            if row.record.path == selected:
                tree.selection_set(str(number))
        if selected is None and self._projects:
            tree.selection_set("0")  # the most recently used project: its workbooks show below
        self._show_tracked()

    def _selected_path(self) -> str | None:
        """Path of the selected project, if any."""
        selection = self.projects_tree.selection()
        if not selection or int(selection[0]) >= len(self._projects):
            return None
        return self._projects[int(selection[0])].record.path

    def _one_project(self) -> ProjectSummary:
        """The selected project, or an error."""
        selection = self.projects_tree.selection()
        if not selection:
            raise InputError("Select a project in the list first.")
        return self._projects[int(selection[0])]

    def _show_tracked(self) -> None:
        """Fill the lower list with the selected project's workbooks."""
        path = self._selected_path()
        tree = self.tracked_tree
        tree.delete(*tree.get_children())
        self._tracked = []
        if path is None:
            self.tracked_title.configure(text="Tracked workbooks")
            return
        self.tracked_title.configure(text=f"Tracked workbooks of {Path(path).name}")
        for entry, state in self.index.tracked(path):
            number = len(self._tracked)
            self._tracked.append(entry)
            tags = (state,) if state in _TRACKED_COLOURS else ()
            if not entry.enabled:
                tags = (*tags, "disabled")
            tree.insert(
                "",
                "end",
                iid=str(number),
                tags=tags,
                values=(
                    entry.name,
                    entry.dataset or "",
                    self.index.sheet_of(entry),
                    state,
                    entry.source_path,
                    entry.last_snapshot or "",
                    local_text(entry.last_checked),
                    entry.note or "",
                ),
            )

    def _selected_entries(self) -> list[CatalogEntry]:
        """The selected tracked workbooks."""
        return [self._tracked[int(i)] for i in sorted(self.tracked_tree.selection(), key=int)]

    # --- project actions ---------------------------------------------------

    def open_selected(self) -> None:
        """Show the selected project in the versions tab."""
        row = self._one_project()
        if row.status != "ok":
            raise InputError(f"This project cannot be opened ({row.status}).")
        self._open_project(Path(row.record.path))

    def add_project(self) -> None:
        """List an existing project file."""
        chosen = filedialog.askopenfilename(title="Add a project", filetypes=_PROJECTS)
        if chosen:
            self.index.register(Path(chosen))
            self.refresh()
            self._say(f"Added {Path(chosen).name} to the catalog.")

    def add_folder(self) -> None:
        """List all project files found in a folder and below it."""
        chosen = filedialog.askdirectory(title="Folder to search for projects")
        if chosen:
            count = self.index.add_folder(Path(chosen))
            self.refresh()
            self._say(f"Found {count} project file(s) in {chosen}.")

    def edit_note(self) -> None:
        """Change the note of the selected project."""
        row = self._one_project()
        note = simpledialog.askstring(TITLE, "Note:", initialvalue=row.record.note or "")
        if note is not None:
            self.index.set_note(row.record.path, note)
            self.refresh()
            self._say(f"Note of {Path(row.record.path).name} saved.")

    def forget(self) -> None:
        """Take the selected project off the list."""
        row = self._one_project()
        name = Path(row.record.path).name
        question = (
            f"Remove {name} from the catalog list?\n\n"
            "Only the list entry goes. Nothing is deleted from disk: the project file and "
            "all its versions stay, and you can add it to the list again."
        )
        if messagebox.askyesno(TITLE, question, default="no"):
            self.index.forget(row.record.path)
            self.refresh()
            self._say(f"Removed {name} from the list. The file and its versions stay.")

    # --- tracked workbook actions -----------------------------------------

    def track(self) -> None:
        """Track a workbook for the selected project."""
        row = self._one_project()
        if row.status != "ok":
            raise InputError(f"This project cannot be used ({row.status}).")
        dataset = row.datasets[0] if len(row.datasets) == 1 else None
        if dataset is None:
            dataset = simpledialog.askstring(
                TITLE, f"Which dataset? ({', '.join(row.datasets)})", initialvalue=row.datasets[0]
            )
            if not dataset:
                return
        chosen = filedialog.askopenfilename(
            title="Workbook to track (the file that is saved over time)", filetypes=WORKBOOKS
        )
        if not chosen:
            return
        entry = run_blocking(
            self.parent,
            "Adding the workbook",
            lambda _p: self.index.track(Path(row.record.path), Path(chosen), dataset),
        )
        self.refresh()
        self._say("Already tracked." if entry is None else f"Tracking {entry.name} for {dataset}.")

    def track_sheets(self) -> None:
        """Track more sheets of the selected workbook, each as a table of its own."""
        chosen = self._selected_entries()
        if len(chosen) != 1:
            raise InputError("Select one tracked workbook first.")
        if self._add_sheets is None:
            raise InputError("This is not available here.")
        self._add_sheets(chosen[0])
        self.refresh()

    def update_all(self, selected_project: bool = False) -> None:
        """Check the tracked workbooks and store a version for each changed one."""
        ids: tuple[int, ...] = ()
        if selected_project:
            ids = tuple(e.id for e in (self._selected_entries() or self._tracked))
            if not ids:
                raise InputError("This project has no tracked workbooks yet.")
        results = run_blocking(
            self.parent, "Checking and updating", lambda _p: self.index.update(ids)
        )
        self.refresh()
        if self._stored is not None:
            self._stored()
        self._summary(results)
        updated = sum(1 for r in results if r.status == "updated")
        self._say(f"Updated {updated} of {len(results)} tracked workbooks.")

    def reports(self) -> None:
        """Write a report of the latest change of the (selected or all) workbooks."""
        folder = filedialog.askdirectory(title="Folder for the reports")
        if not folder:
            return
        ids = tuple(e.id for e in (self._selected_entries() or self._tracked))
        if not ids:
            raise InputError("This project has no tracked workbooks yet.")
        results = run_blocking(
            self.parent, "Writing reports", lambda _p: self.index.reports(Path(folder), ids)
        )
        written = [r.output for r in results if r.output]
        self._summary(results)
        if len(written) == 1:
            webbrowser.open(Path(written[0]).as_uri())
        self._say(f"Wrote {len(written)} reports to {folder}.")

    def toggle(self) -> None:
        """Switch the selected workbooks on or off for updates."""
        selected = self._selected_entries()
        if not selected:
            raise InputError("Select a tracked workbook first.")
        for entry in selected:
            self.index.set_enabled(entry.id, not entry.enabled)
        self.refresh()
        self._say(f"Switched {len(selected)} tracked workbook(s) on or off.")

    def unfollow_and_delete(self) -> None:
        """Delete the versions of the selected workbook's dataset (asks, backs up first)."""
        chosen = self._selected_entries()
        if len(chosen) != 1:
            raise InputError("Select one tracked workbook first.")
        if self._purge is None:
            raise InputError("This is not available here.")
        self._purge(chosen[0])
        self.refresh()

    def untrack(self) -> None:
        """Stop tracking the selected workbooks."""
        selected = self._selected_entries()
        if not selected:
            raise InputError("Select a tracked workbook first.")
        names = ", ".join(e.name for e in selected)
        question = (
            f"Stop tracking {names}?\n\n"
            "Only the following ends. Nothing is deleted from disk: the workbook and the "
            "stored versions stay, and you can track it again."
        )
        if messagebox.askyesno(TITLE, question, default="no"):
            for entry in selected:
                self.index.untrack(entry.id)
            self.refresh()
            self._say(f"Stopped tracking {names}. The files and stored versions stay.")

    @staticmethod
    def _summary(results: list[EntryResult]) -> None:
        """Tell the user what a batch run did."""
        failed = any(r.status == "failed" for r in results)
        (messagebox.showwarning if failed else messagebox.showinfo)(TITLE, format_batch(results))
