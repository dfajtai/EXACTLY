"""Pieces shared by the windows: title, error handling, look and feel."""

from __future__ import annotations

import contextlib
import logging
import sys
import tkinter as tk
from collections.abc import Callable
from datetime import datetime, timezone
from tkinter import font, messagebox, ttk

from exactly.errors import ExactlyError

logger = logging.getLogger(__name__)

TITLE = "EXACTLY"

ACCENT = "#1f6feb"
MUTED = "#6b7280"
KEY_ROW = "#fff4cc"
STRIPE = "#f5f7fa"
WARNING = "#a05000"


_error_reporter: Callable[[str], None] | None = None


def set_error_reporter(reporter: Callable[[str], None] | None) -> None:
    """Let the status bar (or nobody) know about every error ``guarded`` shows."""
    global _error_reporter
    _error_reporter = reporter


def _report_error(message: str) -> None:
    """Pass an error to the reporter; it must never hide the real error."""
    if _error_reporter is not None:
        with contextlib.suppress(Exception):  # a status bar problem must not hide the message box
            _error_reporter(message)


def guarded(action: Callable[[], None]) -> Callable[[], None]:
    """Wrap an event handler so errors become a message box, never a crash."""

    def run() -> None:
        try:
            action()
        except ExactlyError as exc:
            logger.debug("Action failed", exc_info=True)
            _report_error(str(exc))
            messagebox.showerror(TITLE, str(exc))
        except Exception:  # last line of defense: keep the window alive
            logger.exception("Unexpected error in the GUI")
            _report_error("Unexpected error. This is a bug.")
            messagebox.showerror(
                TITLE,
                "Unexpected error. This is a bug. Run with --log-file to capture details.",
            )

    return run


def apply_style(root: tk.Tk) -> None:
    """Give the widgets a cleaner, roomier look using only built-in themes."""
    style = ttk.Style(root)
    names = style.theme_names()
    if sys.platform == "win32" and "vista" in names:
        style.theme_use("vista")
    elif "clam" in names:
        style.theme_use("clam")
    family = "Segoe UI" if sys.platform == "win32" else None
    for name, size in (
        ("TkDefaultFont", 10),
        ("TkTextFont", 10),
        ("TkMenuFont", 10),
        ("TkHeadingFont", 10),
    ):
        named = font.nametofont(name)
        named.configure(size=size)
        if family:
            named.configure(family=family)
    base = font.nametofont("TkDefaultFont")
    bold = base.copy()
    bold.configure(weight="bold")
    big = base.copy()
    big.configure(size=base.cget("size") + 4, weight="bold")
    root.option_add("*Font", base)
    style.configure("Treeview", rowheight=26)
    style.configure("Treeview.Heading", font=bold, padding=(6, 4))
    style.configure("TButton", padding=(10, 5))
    style.configure("Accent.TButton", font=bold)
    style.configure("Title.TLabel", font=big)
    style.configure("Bold.TLabel", font=bold)
    style.configure("Muted.TLabel", foreground=MUTED)
    style.configure("Accent.TLabel", foreground=ACCENT, font=bold)
    style.configure("Warning.TLabel", foreground=WARNING)
    style.configure("Added.TLabel", foreground="#15803d", font=bold)
    style.configure("Removed.TLabel", foreground="#b91c1c", font=bold)
    style.configure("Modified.TLabel", foreground="#a05000", font=bold)
    root._exactly_fonts = (base, bold, big)  # type: ignore[attr-defined]  # keep alive


def apply_icon(root: tk.Tk) -> None:
    """Give the window (and the dialogs opened from it) the program icon.

    The pictures are embedded in ``icon_data``. A failure only costs the icon.
    """
    try:
        from exactly.gui.icon_data import ICONS

        images = [tk.PhotoImage(data=data) for _size, data in sorted(ICONS.items())]
        root.iconphoto(True, *images)
        root._exactly_icons = images  # type: ignore[attr-defined]  # keep alive
    except tk.TclError:
        logger.debug("Could not set the window icon", exc_info=True)


def local_text(utc_text: str | None) -> str:
    """Show a stored UTC time (``2024-05-01T13:30:00Z``) as local ``YYYY-MM-DD HH:MM``."""
    if not utc_text:
        return ""
    try:
        moment = datetime.strptime(utc_text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return utc_text
    return moment.astimezone().strftime("%Y-%m-%d %H:%M")


def fit(window: tk.Toplevel, width: int, height: int) -> None:
    """Size a dialog, but never larger than the screen (buttons must stay visible)."""
    width = min(width, window.winfo_screenwidth() - 40)
    height = min(height, window.winfo_screenheight() - 120)
    window.geometry(f"{width}x{height}")
