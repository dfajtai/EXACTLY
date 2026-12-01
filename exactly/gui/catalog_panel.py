"""The catalog tab: tracked workbooks, with one-click update and reports."""

from __future__ import annotations

import tkinter as tk
import webbrowser
from collections.abc import Callable
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from exactly.domain.catalog import CatalogEntry
from exactly.errors import InputError
from exactly.gui.catalog import CatalogView
from exactly.gui.common import TITLE, guarded, local_text
from exactly.gui.dialogs import WORKBOOKS, DefinitionDialog
from exactly.gui.editor import DefinitionEditor
from exactly.infrastructure.reporting import format_batch

_PROJECTS = [("EXACTLY projects", "*.exactly"), ("All files", "*.*")]
_ROW_TAGS = {"changed": "#fff4cc", "new": "#e6f2ff", "missing": "#fde2e2"}


class CatalogPanel:
    """Widgets of the catalog tab."""

    def __init__(
        self,
        parent: tk.Misc,
        view: CatalogView,
        status: tk.StringVar,
        open_project: Callable[[Path], None],
    ) -> None:
        """Build the tab.

        Args:
            parent: The tab frame.
            view: The catalog to show.
            status: Status line shared with the main window.
            open_project: Called with a project path to show it in the versions tab.
        """
        self.parent = parent
        self.view = view
        self.status = status
        self._open_project = open_project
        self._entries: list[CatalogEntry] = []

        top = ttk.Frame(parent, padding=(14, 12, 14, 6))
        top.pack(fill="x")
        ttk.Button(
            top, text="Add workbook…", style="Accent.TButton", command=guarded(self.add)
        ).pack(side="left")
        ttk.Button(top, text="Update all", command=guarded(lambda: self.update(False))).pack(
            side="left", padx=8
        )
        ttk.Button(top, text="Update selected", command=guarded(lambda: self.update(True))).pack(
            side="left"
        )
        ttk.Button(top, text="Make reports…", command=guarded(self.reports)).pack(
            side="left", padx=8
        )
        ttk.Button(top, text="Refresh", command=guarded(self.refresh)).pack(side="left")
        ttk.Label(top, text=str(view.path), style="Muted.TLabel").pack(side="left", padx=12)

        frame = ttk.Frame(parent)
        frame.pack(fill="both", expand=True, padx=14, pady=6)
        names = ("name", "status", "workbook", "project", "snapshot", "checked", "note")
        self.tree = ttk.Treeview(frame, columns=names, show="headings", selectmode="extended")
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        for ident, title, width in (
            ("name", "Name", 170),
            ("status", "Status", 90),
            ("workbook", "Workbook", 300),
            ("project", "Project", 240),
            ("snapshot", "Last #", 60),
            ("checked", "Checked", 130),
            ("note", "Note", 160),
        ):
            self.tree.heading(ident, text=title)
            self.tree.column(ident, width=width, anchor="w")
        for tag, colour in _ROW_TAGS.items():
            self.tree.tag_configure(tag, background=colour)
        self.tree.tag_configure("disabled", foreground="#9ca3af")
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", lambda _e: guarded(self.show_project)())

        bottom = ttk.Frame(parent, padding=(14, 0, 14, 8))
        bottom.pack(fill="x")
        for text, action in (
            ("Open project", self.show_project),
            ("Enable / disable", self.toggle),
            ("Note…", self.edit_note),
            ("Remove", self.remove),
        ):
            ttk.Button(bottom, text=text, command=guarded(action)).pack(side="left", padx=(0, 6))
        ttk.Label(
            bottom,
            text="yellow: changed since last update · blue: not stored yet · red: file missing",
            style="Muted.TLabel",
        ).pack(side="left", padx=10)
        self.refresh()

    # --- list --------------------------------------------------------------

    def refresh(self) -> None:
        """Show the catalog's entries and their status."""
        rows = self.view.rows()
        self._entries = [entry for entry, _ in rows]
        self.tree.delete(*self.tree.get_children())
        for index, (entry, state) in enumerate(rows):
            tags = (state,) if state in _ROW_TAGS else ()
            if not entry.enabled:
                tags = (*tags, "disabled")
            self.tree.insert(
                "",
                "end",
                iid=str(index),
                tags=tags,
                values=(
                    entry.name,
                    state,
                    entry.source_path,
                    entry.project_path,
                    entry.last_snapshot or "",
                    local_text(entry.last_checked),
                    entry.note or "",
                ),
            )

    def _selected(self) -> list[CatalogEntry]:
        """The selected entries."""
        return [self._entries[int(i)] for i in sorted(self.tree.selection(), key=int)]

    def _one(self) -> CatalogEntry:
        """Exactly one selected entry, or an error."""
        selected = self._selected()
        if len(selected) != 1:
            raise InputError("Select exactly one workbook in the list.")
        return selected[0]

    # --- actions -----------------------------------------------------------

    def add(self) -> None:
        """Track a workbook: choose it, a project for its versions and its columns."""
        chosen = filedialog.askopenfilename(title="Workbook to track", filetypes=WORKBOOKS)
        if not chosen:
            return
        source = Path(chosen)
        project = filedialog.asksaveasfilename(
            title="Project file for its versions (an existing one is added to)",
            defaultextension=".exactly",
            filetypes=_PROJECTS,
            initialdir=str(source.parent),
            initialfile=f"{source.stem}.exactly",
            confirmoverwrite=False,
        )
        if not project:
            return
        editor = DefinitionEditor()
        editor.open_workbook(source)
        if not DefinitionDialog(self.parent, editor).accepted:
            return
        entry = self.view.add_workbook(source, Path(project), editor.table_definition())
        self.refresh()
        self.status.set(f"Tracking {entry.name}. 'Update all' stores its first version.")

    def update(self, only_selected: bool) -> None:
        """Snapshot the changed workbooks and show what happened."""
        ids = tuple(e.id for e in self._selected()) if only_selected else ()
        if only_selected and not ids:
            raise InputError("Select the workbooks to update first.")
        results = self.view.update(ids)
        self.refresh()
        failed = any(r.status == "failed" for r in results)
        (messagebox.showwarning if failed else messagebox.showinfo)(TITLE, format_batch(results))
        updated = sum(1 for r in results if r.status == "updated")
        self.status.set(f"Updated {updated} of {len(results)} workbooks.")

    def reports(self) -> None:
        """Write a report of the latest change of the (selected or all) workbooks."""
        folder = filedialog.askdirectory(title="Folder for the reports")
        if not folder:
            return
        selected = tuple(e.id for e in self._selected())
        results = self.view.reports(Path(folder), selected)
        written = [r.output for r in results if r.output]
        failed = any(r.status == "failed" for r in results)
        (messagebox.showwarning if failed else messagebox.showinfo)(TITLE, format_batch(results))
        if len(written) == 1:
            webbrowser.open(Path(written[0]).as_uri())
        self.status.set(f"Wrote {len(written)} reports to {folder}.")

    def show_project(self) -> None:
        """Show the selected workbook's project in the versions tab."""
        self._open_project(Path(self._one().project_path))

    def toggle(self) -> None:
        """Include or exclude the selected workbooks from updates."""
        selected = self._selected()
        if not selected:
            raise InputError("Select a workbook first.")
        for entry in selected:
            self.view.set_enabled(entry.id, not entry.enabled)
        self.refresh()

    def edit_note(self) -> None:
        """Change the note of the selected workbook."""
        entry = self._one()
        note = simpledialog.askstring(TITLE, "Note:", initialvalue=entry.note or "")
        if note is not None:
            self.view.set_note(entry.id, note)
            self.refresh()

    def remove(self) -> None:
        """Stop tracking the selected workbooks (files and history stay)."""
        selected = self._selected()
        if not selected:
            raise InputError("Select a workbook first.")
        names = ", ".join(e.name for e in selected)
        if messagebox.askyesno(TITLE, f"Stop tracking {names}?\nFiles and stored versions stay."):
            for entry in selected:
                self.view.remove(entry.id)
            self.refresh()
