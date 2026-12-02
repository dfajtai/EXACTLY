"""The changes of a version in a window of its own (modal)."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable, Sequence
from tkinter import messagebox, ttk

from exactly.domain.filters import Filter
from exactly.errors import ExactlyError
from exactly.gui.changes import ChangeModel
from exactly.gui.changes_panel import ChangesPanel
from exactly.gui.common import TITLE, fit, guarded
from exactly.gui.filter_bar import FilterBar
from exactly.gui.filter_dialog import Choices


class ChangesDialog:
    """Show a comparison with its report buttons; returns when it is closed."""

    def __init__(
        self,
        parent: tk.Misc,
        title: str,
        load: Callable[[Filter | None], tuple[ChangeModel, Callable[[], str]]],
        open_report: Callable[[Filter | None], None],
        save_report: Callable[[Filter | None], None],
        columns: Sequence[str],
        choices: Choices,
    ) -> None:
        """Build and show the dialog.

        Args:
            parent: Window the dialog belongs to.
            title: What was compared, for example ``Version 3 of hr``.
            load: Compares the versions (only the rows of the filter, if one is
                given) and returns the rows to show and a function that makes
                the plain text report when it is wanted.
            open_report: Opens the HTML report in the browser.
            save_report: Saves the HTML report as a file.
            columns: Column names the row filter can use.
            choices: Gives the values of a column for the filter's pick lists.
        """
        self._title = title
        self._load = load
        self.where: Filter | None = None
        win = tk.Toplevel(parent)
        win.title(title)
        fit(win, 980, 680)
        win.minsize(640, 420)
        body = ttk.Frame(win, padding=14)
        body.pack(fill="both", expand=True)

        buttons = ttk.Frame(body)
        buttons.pack(side="bottom", fill="x", pady=(10, 0))
        ttk.Button(buttons, text="Close", command=win.destroy).pack(side="right")
        ttk.Button(
            buttons,
            text="Open report in browser",
            command=guarded(lambda: open_report(self.where)),
        ).pack(side="left")
        ttk.Button(
            buttons, text="Save report…", command=guarded(lambda: save_report(self.where))
        ).pack(side="left", padx=6)

        self.bar = FilterBar(body, lambda: columns, choices, self._refilter)
        self.bar.frame.pack(fill="x", pady=(0, 8))
        self.panel = ChangesPanel(body)
        self.panel.frame.pack(fill="both", expand=True)
        win.bind("<Escape>", lambda _e: win.destroy())
        win.transient(parent.winfo_toplevel())
        win.grab_set()
        guarded(lambda: self._show(None))()
        win.wait_window()

    def _show(self, where: Filter | None) -> None:
        """Compare (with the filter) and show the result."""
        model, text_report = self._load(where)
        self.where = where
        self.panel.show(self._title, model, text_report)

    def _refilter(self, where: Filter | None) -> None:
        """Show the changes again for a new filter; keep the old one if that fails."""
        try:
            self._show(where)
        except ExactlyError as exc:
            messagebox.showerror(TITLE, str(exc))
            self.bar.set(self.where)
