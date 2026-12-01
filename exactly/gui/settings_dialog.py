"""The settings dialog: general behaviour of the program."""

from __future__ import annotations

import os
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk

from exactly.gui.common import fit, guarded
from exactly.infrastructure.catalog import CATALOG_ENV, default_catalog_path
from exactly.infrastructure.settings import (
    MAX_BACKUPS,
    Settings,
    settings_from_values,
    settings_path,
)


class SettingsDialog:
    """Edit the general settings; ``result`` is the new settings, or ``None`` if cancelled."""

    def __init__(self, parent: tk.Misc, current: Settings) -> None:
        """Build and show the dialog; returns when it is closed.

        Args:
            parent: Window the dialog belongs to.
            current: The settings to start from.
        """
        self.result: Settings | None = None
        win = tk.Toplevel(parent)
        self.window = win
        win.title("Settings")
        fit(win, 720, 440)
        win.minsize(560, 360)
        body = ttk.Frame(win, padding=16)
        body.pack(fill="both", expand=True)

        buttons = ttk.Frame(body)
        buttons.pack(side="bottom", fill="x", pady=(14, 0))
        ttk.Button(buttons, text="Defaults", command=lambda: self._fill(Settings())).pack(
            side="left"
        )
        ttk.Button(buttons, text="Cancel", command=win.destroy).pack(side="right")
        ttk.Button(buttons, text="Save", style="Accent.TButton", command=guarded(self._save)).pack(
            side="right", padx=6
        )

        ttk.Label(body, text="Settings", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            body,
            text=f"Saved in {settings_path()}",
            style="Muted.TLabel",
        ).pack(anchor="w", pady=(2, 12))

        ttk.Label(body, text="Catalog file (the list of projects)", style="Bold.TLabel").pack(
            anchor="w"
        )
        row = ttk.Frame(body)
        row.pack(fill="x", pady=(2, 0))
        self.catalog_var = tk.StringVar()
        ttk.Entry(row, textvariable=self.catalog_var).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Browse…", command=guarded(self._browse)).pack(side="left", padx=6)
        hint = f"Empty: {default_catalog_path({})}"
        if os.environ.get(CATALOG_ENV):
            hint = f"{CATALOG_ENV} is set and overrides this: {os.environ[CATALOG_ENV]}"
        ttk.Label(body, text=hint, style="Muted.TLabel", wraplength=660).pack(anchor="w")

        backups = ttk.Frame(body)
        backups.pack(fill="x", pady=(14, 0))
        ttk.Label(backups, text="Backup copies of a project file", style="Bold.TLabel").pack(
            side="left"
        )
        self.backups_var = tk.StringVar()
        ttk.Spinbox(backups, from_=0, to=MAX_BACKUPS, textvariable=self.backups_var, width=5).pack(
            side="left", padx=8
        )
        ttk.Label(
            body,
            text="Kept when a project file is rewritten or upgraded (0 = none).",
            style="Muted.TLabel",
        ).pack(anchor="w")

        self.author_var = tk.BooleanVar()
        ttk.Checkbutton(
            body,
            text="Store the author names found in workbooks (personal data)",
            variable=self.author_var,
        ).pack(anchor="w", pady=(14, 0))
        self.time_var = tk.BooleanVar()
        ttk.Checkbutton(
            body,
            text="Put the time into the automatic version label (not only the date)",
            variable=self.time_var,
        ).pack(anchor="w", pady=(6, 0))

        self.before_var = tk.BooleanVar()
        ttk.Checkbutton(
            body,
            text="Make a backup copy of the project before storing new versions",
            variable=self.before_var,
        ).pack(anchor="w", pady=(6, 0))

        win.bind("<Escape>", lambda _e: win.destroy())
        self._fill(current)
        win.transient(parent)  # type: ignore[call-overload]
        win.grab_set()
        win.wait_window()

    def _fill(self, settings: Settings) -> None:
        """Show settings in the widgets."""
        self.catalog_var.set(settings.catalog_path or "")
        self.backups_var.set(str(settings.backups_keep))
        self.author_var.set(settings.include_author)
        self.time_var.set(settings.label_with_time)
        self.before_var.set(settings.backup_before_store)

    def _browse(self) -> None:
        """Choose where the catalog file lives."""
        current = self.catalog_var.get().strip()
        chosen = filedialog.asksaveasfilename(
            parent=self.window,
            title="Catalog file (an existing one is used)",
            defaultextension=".db",
            filetypes=[("Catalog", "*.db"), ("All files", "*.*")],
            initialdir=str(Path(current).parent) if current else None,
            initialfile=Path(current).name if current else "catalog.db",
            confirmoverwrite=False,
        )
        if chosen:
            self.catalog_var.set(chosen)

    def _save(self) -> None:
        """Check the values and close."""
        self.result = settings_from_values(
            self.catalog_var.get(),
            self.backups_var.get(),
            bool(self.author_var.get()),
            bool(self.time_var.get()),
            bool(self.before_var.get()),
        )
        self.window.destroy()
