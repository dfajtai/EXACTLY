"""The About window: icon, name, motto, version and where things live."""

from __future__ import annotations

import platform
import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from tkinter import font, ttk

from exactly import display_version
from exactly.gui.about_text import MOTTO, NAME, PARTS, SUMMARY, about_details
from exactly.gui.common import ACCENT, MUTED, TITLE, fit
from exactly.gui.icon_data import ICONS


class AboutDialog:
    """A friendly window with the program's name, motto and version."""

    def __init__(
        self,
        parent: tk.Misc,
        catalog: Path,
        settings: Path,
        quick_start: Callable[[], None] | None = None,
    ) -> None:
        """Build and show the window; returns when it is closed.

        Args:
            parent: Window the dialog belongs to.
            catalog: Where the catalog file is, shown for support.
            settings: Where the settings file is.
            quick_start: Opens the quick start help (a button, when given).
        """
        self._details = about_details(
            display_version(), catalog, settings, str(parent.tk.call("info", "patchlevel"))
        )
        win = tk.Toplevel(parent)
        self.window = win
        win.title(f"About {TITLE}")
        fit(win, 560, 600)
        win.minsize(480, 540)
        win.resizable(False, False)
        body = ttk.Frame(win, padding=(28, 24, 28, 18))
        body.pack(fill="both", expand=True)

        buttons = ttk.Frame(body)
        buttons.pack(side="bottom", fill="x", pady=(18, 0))
        ttk.Button(buttons, text="Close", command=win.destroy).pack(side="right")
        ttk.Button(buttons, text="Copy details", command=self._copy).pack(side="right", padx=8)
        if quick_start is not None:
            ttk.Button(buttons, text="Quick start", command=quick_start).pack(side="left")

        base = font.nametofont("TkDefaultFont")
        self._big = base.copy()
        self._big.configure(size=base.cget("size") + 14, weight="bold")
        self._italic = base.copy()
        self._italic.configure(size=base.cget("size") + 2, slant="italic")
        self._bold = base.copy()
        self._bold.configure(weight="bold")

        self._icon = tk.PhotoImage(data=ICONS[128])
        ttk.Label(body, image=self._icon).pack(pady=(0, 8))
        ttk.Label(body, text=TITLE, font=self._big).pack()
        tk.Label(
            body,
            text=MOTTO,
            font=self._italic,
            foreground=ACCENT,
            background=ttk.Style(win).lookup("TFrame", "background") or win.cget("background"),
        ).pack(pady=(2, 10))
        self._acronym(body)
        ttk.Separator(body).pack(fill="x", pady=16)
        ttk.Label(
            body,
            text=f"Version  {display_version()}",
            font=self._bold,
        ).pack()
        ttk.Label(
            body,
            text=f"Python {platform.python_version()}  ·  Tk {parent.tk.call('info', 'patchlevel')}"
            f"  ·  {platform.system()}",
            foreground=MUTED,
        ).pack(pady=(2, 0))
        ttk.Separator(body).pack(fill="x", pady=16)
        ttk.Label(body, text=SUMMARY, wraplength=480, justify="center").pack()
        ttk.Label(
            body,
            text=f"Catalog: {catalog}",
            foreground=MUTED,
            wraplength=480,
            justify="center",
        ).pack(pady=(14, 0))

        win.bind("<Escape>", lambda _e: win.destroy())
        win.transient(parent.winfo_toplevel())
        win.grab_set()
        win.wait_window()

    def _acronym(self, parent: ttk.Frame) -> None:
        """The long name with the letters that spell EXACTLY in bold."""
        background = ttk.Style(self.window).lookup("TFrame", "background") or "#dcdad5"
        box = tk.Text(
            parent,
            height=1,
            width=len(NAME) + 2,
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            background=background,
            foreground="#111827",
            cursor="arrow",
            wrap="none",
        )
        box.tag_configure("bold", font=self._bold, foreground=ACCENT)
        box.tag_configure("center", justify="center")
        for text, letters in PARTS:
            box.insert("end", text, ("bold",) if letters else ())
        box.tag_add("center", "1.0", "end")
        box.configure(state="disabled")
        box.pack()

    def _copy(self) -> None:
        """Put the details on the clipboard."""
        self.window.clipboard_clear()
        self.window.clipboard_append(self._details)
