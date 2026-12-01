"""The changes of a version in a window of its own (modal)."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

from exactly.gui.changes import ChangeModel
from exactly.gui.changes_panel import ChangesPanel
from exactly.gui.common import fit, guarded


class ChangesDialog:
    """Show a comparison with its report buttons; returns when it is closed."""

    def __init__(
        self,
        parent: tk.Misc,
        title: str,
        model: ChangeModel,
        text_report: Callable[[], str],
        open_report: Callable[[], None],
        save_report: Callable[[], None],
    ) -> None:
        """Build and show the dialog.

        Args:
            parent: Window the dialog belongs to.
            title: What was compared, for example ``Version 3 of hr``.
            model: The rows to show.
            text_report: Makes the plain text report when it is wanted.
            open_report: Opens the HTML report in the browser.
            save_report: Saves the HTML report as a file.
        """
        win = tk.Toplevel(parent)
        win.title(title)
        fit(win, 980, 680)
        win.minsize(640, 420)
        body = ttk.Frame(win, padding=14)
        body.pack(fill="both", expand=True)

        buttons = ttk.Frame(body)
        buttons.pack(side="bottom", fill="x", pady=(10, 0))
        ttk.Button(buttons, text="Close", command=win.destroy).pack(side="right")
        ttk.Button(buttons, text="Open report in browser", command=guarded(open_report)).pack(
            side="left"
        )
        ttk.Button(buttons, text="Save report…", command=guarded(save_report)).pack(
            side="left", padx=6
        )

        panel = ChangesPanel(body)
        panel.frame.pack(fill="both", expand=True)
        panel.show(title, model, text_report)
        win.bind("<Escape>", lambda _e: win.destroy())
        win.transient(parent.winfo_toplevel())
        win.grab_set()
        win.wait_window()
