"""The log tab: what the program did, with the level to show."""

from __future__ import annotations

import logging
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk

from exactly.gui.common import guarded
from exactly.gui.logbuffer import LogBuffer, LogLine

_LEVELS = {
    "Everything": logging.DEBUG,
    "Information": logging.INFO,
    "Warnings and errors": logging.WARNING,
    "Errors": logging.ERROR,
}
_COLOURS = {
    logging.DEBUG: "#6b7280",
    logging.INFO: "#111827",
    logging.WARNING: "#a05000",
    logging.ERROR: "#b91c1c",
    logging.CRITICAL: "#b91c1c",
}
_POLL_MILLISECONDS = 400


class LogPanel:
    """Widgets of the log tab; shows the entries of a ``LogBuffer`` as they arrive."""

    def __init__(self, parent: tk.Misc, buffer: LogBuffer) -> None:
        """Build the tab.

        Args:
            parent: The tab frame.
            buffer: Where the log entries are collected.
        """
        self.parent = parent
        self.buffer = buffer
        self._shown = 0

        bar = ttk.Frame(parent, padding=(14, 12, 14, 6))
        bar.pack(fill="x")
        ttk.Label(bar, text="Show", style="Bold.TLabel").pack(side="left")
        self.level_var = tk.StringVar(value="Information")
        level = ttk.Combobox(
            bar, textvariable=self.level_var, values=list(_LEVELS), state="readonly", width=20
        )
        level.pack(side="left", padx=8)
        level.bind("<<ComboboxSelected>>", lambda _e: self._redraw())
        self.follow_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(bar, text="Follow the newest", variable=self.follow_var).pack(side="left")
        ttk.Button(bar, text="Save log…", command=guarded(self.save)).pack(side="right")
        ttk.Button(bar, text="Copy all", command=guarded(self.copy)).pack(side="right", padx=6)
        ttk.Button(bar, text="Clear", command=guarded(self.clear)).pack(side="right")

        box = ttk.Frame(parent)
        box.pack(fill="both", expand=True, padx=14, pady=(0, 10))
        self.text = tk.Text(
            box,
            wrap="word",
            state="disabled",
            relief="flat",
            borderwidth=0,
            background="#ffffff",
            foreground="#111827",
        )
        self.text.configure(font=("Consolas" if _windows() else "monospace", 10))
        scroll = ttk.Scrollbar(box, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=scroll.set)
        self.text.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        for number, colour in _COLOURS.items():
            self.text.tag_configure(f"level{number}", foreground=colour)
        self._redraw()
        parent.after(_POLL_MILLISECONDS, self._poll)

    def _minimum(self) -> int:
        """The lowest level that is shown."""
        return _LEVELS.get(self.level_var.get(), logging.INFO)

    def _append(self, lines: list[LogLine]) -> None:
        """Add entries at the end."""
        if not lines:
            return
        self.text.configure(state="normal")
        for line in lines:
            tag = f"level{_tag_level(line.level)}"
            self.text.insert("end", line.text + "\n", tag)
        self.text.configure(state="disabled")
        self._shown = lines[-1].number
        if self.follow_var.get():
            self.text.see("end")

    def _redraw(self) -> None:
        """Show everything again, with the chosen level."""
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.configure(state="disabled")
        self._shown = 0
        self._append(self.buffer.lines(0, self._minimum()))
        self._shown = self.buffer.last_number

    def _poll(self) -> None:
        """Show entries that arrived since the last look."""
        newest = self.buffer.last_number
        if newest > self._shown:
            self._append(self.buffer.lines(self._shown, self._minimum()))
            self._shown = newest
        self.parent.after(_POLL_MILLISECONDS, self._poll)

    def _all_text(self) -> str:
        """The text shown now."""
        return str(self.text.get("1.0", "end")).rstrip("\n") + "\n"

    def copy(self) -> None:
        """Copy what is shown to the clipboard."""
        self.parent.clipboard_clear()
        self.parent.clipboard_append(self._all_text())

    def save(self) -> None:
        """Save what is shown to a text file (for a bug report)."""
        chosen = filedialog.asksaveasfilename(
            title="Save log",
            defaultextension=".txt",
            initialfile="exactly-log.txt",
            filetypes=[("Text", "*.txt"), ("All files", "*.*")],
        )
        if chosen:
            Path(chosen).write_text(self._all_text(), encoding="utf-8")

    def clear(self) -> None:
        """Forget the entries."""
        self.buffer.clear()
        self._redraw()


def _tag_level(level: int) -> int:
    """The colour group of a level."""
    for known in sorted(_COLOURS, reverse=True):
        if level >= known:
            return known
    return logging.DEBUG


def _windows() -> bool:
    """Whether this is Windows (decides the monospace font)."""
    import sys

    return sys.platform == "win32"
