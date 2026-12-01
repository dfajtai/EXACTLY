"""The backups window: copies of the project next to it, with restore."""

from __future__ import annotations

import os
import sys
import tkinter as tk
import webbrowser
from collections.abc import Callable
from pathlib import Path
from tkinter import messagebox, ttk

from exactly.errors import InputError
from exactly.gui.common import TITLE, fit, guarded
from exactly.gui.tasks import run_blocking
from exactly.services.backups import (
    BackupInfo,
    backup_now,
    check_project,
    delete_backup,
    list_backups,
    restore_backup,
)

_PROBLEM_COLOUR = "#fde2e2"


def size_text(size: int) -> str:
    """A file size as text (``850 KB``, ``12.3 MB``)."""
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit in ("B", "KB") else f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} B"


class BackupsDialog:
    """List, make, restore and delete the backup copies of a project."""

    def __init__(
        self,
        parent: tk.Misc,
        project: Path,
        keep: int,
        on_restored: Callable[[], None],
    ) -> None:
        """Build and show the dialog; returns when it is closed.

        Args:
            parent: Window the dialog belongs to.
            project: The project file.
            keep: How many backups to keep (from the settings).
            on_restored: Called after the project was replaced by a backup, so
                the window can read it again.
        """
        self.project = project
        self.keep = keep
        self._on_restored = on_restored
        self._parent = parent
        self._rows: list[BackupInfo] = []
        win = tk.Toplevel(parent)
        self.window = win
        win.title(f"Backups of {project.name}")
        fit(win, 820, 520)
        win.minsize(640, 380)
        body = ttk.Frame(win, padding=14)
        body.pack(fill="both", expand=True)

        bottom = ttk.Frame(body)
        bottom.pack(side="bottom", fill="x", pady=(10, 0))
        ttk.Button(bottom, text="Close", command=win.destroy).pack(side="right")
        ttk.Label(
            bottom,
            text=f"Kept next to the project as {project.name}.bak1 (newest) … "
            f"(up to {max(keep, 1)} in the settings).",
            style="Muted.TLabel",
        ).pack(side="left")

        ttk.Label(body, text="Backups", style="Title.TLabel").pack(anchor="w")
        self.state = ttk.Label(body, text="", style="Muted.TLabel", wraplength=760)
        self.state.pack(anchor="w", pady=(2, 8))

        actions = ttk.Frame(body)
        actions.pack(fill="x", pady=(0, 8))
        ttk.Button(
            actions, text="Back up now", style="Accent.TButton", command=guarded(self.back_up)
        ).pack(side="left")
        ttk.Button(actions, text="Restore…", command=guarded(self.restore)).pack(
            side="left", padx=6
        )
        ttk.Button(actions, text="Delete", command=guarded(self.delete)).pack(side="left")
        ttk.Button(actions, text="Check project", command=guarded(self.check)).pack(
            side="left", padx=6
        )
        ttk.Button(actions, text="Open folder", command=guarded(self.open_folder)).pack(side="left")

        frame = ttk.Frame(body)
        frame.pack(fill="both", expand=True)
        names = ("number", "made", "size", "versions", "status")
        self.tree = ttk.Treeview(frame, columns=names, show="headings", selectmode="browse")
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        for ident, title, width in (
            ("number", "#", 50),
            ("made", "Made", 170),
            ("size", "Size", 100),
            ("versions", "Versions in it", 110),
            ("status", "Status", 100),
        ):
            self.tree.heading(ident, text=title)
            self.tree.column(ident, width=width, anchor="w")
        self.tree.tag_configure("damaged", background=_PROBLEM_COLOUR)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        win.bind("<Escape>", lambda _e: win.destroy())

        self.refresh()
        win.transient(parent.winfo_toplevel())
        win.grab_set()
        win.wait_window()

    # --- list --------------------------------------------------------------

    def refresh(self) -> None:
        """Show the backups and the state of the project."""
        self._rows = run_blocking(
            self.window, "Checking the backups", lambda _p: list_backups(self.project)
        )
        self.tree.delete(*self.tree.get_children())
        for number, row in enumerate(self._rows):
            self.tree.insert(
                "",
                "end",
                iid=str(number),
                tags=("damaged",) if row.status != "ok" else (),
                values=(
                    row.number,
                    row.modified.strftime("%Y-%m-%d %H:%M"),
                    size_text(row.size),
                    row.snapshots if row.status == "ok" else "",
                    row.status,
                ),
            )
        size = self.project.stat().st_size if self.project.is_file() else 0
        self.state.configure(
            text=f"Project: {self.project}  ·  {size_text(size)}  ·  "
            + ("no backups yet." if not self._rows else f"{len(self._rows)} backup(s).")
        )

    def _selected(self) -> BackupInfo:
        """The selected backup, or an error."""
        selection = self.tree.selection()
        if not selection:
            raise InputError("Select a backup in the list first.")
        return self._rows[int(selection[0])]

    # --- actions -----------------------------------------------------------

    def back_up(self) -> None:
        """Make a backup copy now."""
        made = run_blocking(
            self.window, "Making a backup", lambda _p: backup_now(self.project, self.keep)
        )
        self.refresh()
        self.state.configure(text=f"Backup written: {made.name}")

    def restore(self) -> None:
        """Replace the project with the selected backup."""
        row = self._selected()
        if row.status != "ok":
            raise InputError("This backup is damaged and cannot be restored.")
        made = row.modified.strftime("%Y-%m-%d %H:%M")
        if not messagebox.askyesno(
            TITLE,
            f"Replace the project with backup {row.number} (made {made}, "
            f"{row.snapshots} version(s))?\n\nThe project as it is now is kept as "
            f"{self.project.name}.before-restore.",
            parent=self.window,
        ):
            return
        kept = run_blocking(
            self.window, "Restoring", lambda _p: restore_backup(self.project, row.number)
        )
        self._on_restored()
        self.refresh()
        messagebox.showinfo(
            TITLE, f"Restored. The previous project was kept as {kept.name}.", parent=self.window
        )

    def delete(self) -> None:
        """Delete the selected backup."""
        row = self._selected()
        if messagebox.askyesno(
            TITLE, f"Delete backup {row.number} ({row.path.name})?", parent=self.window
        ):
            delete_backup(self.project, row.number)
            self.refresh()

    def check(self) -> None:
        """Check that the project file is intact."""
        result = run_blocking(
            self.window, "Checking the project", lambda _p: check_project(self.project)
        )
        shown = messagebox.showinfo if result == "ok" else messagebox.showwarning
        shown(
            TITLE,
            "The project file is intact." if result == "ok" else f"Problem: {result}.",
            parent=self.window,
        )

    def open_folder(self) -> None:
        """Show the folder of the project in the file manager."""
        folder = self.project.parent
        if sys.platform == "win32":
            os.startfile(str(folder))  # type: ignore[attr-defined]  # Windows only
        else:
            webbrowser.open(folder.as_uri())
