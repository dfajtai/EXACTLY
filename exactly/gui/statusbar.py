"""The status bar: a lamp (green, yellow, red), what is going on, and a progress bar.

The lamp answers "is everything fine?" at a glance: green when ready, yellow while
working or when something needs a look (a warning, an unsaved definition), red when
the last action failed. The text is the current step, or the last thing that
happened. All calls must come from the window's own thread.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from exactly.gui.lamp import ERROR, LAMP_COLOURS, OK, WARN, lamp_level


class StatusBar:
    """Lamp, step text, progress bar and the saved-or-not note."""

    def __init__(self, parent: tk.Misc) -> None:
        """Build the bar (the caller packs ``frame``)."""
        self.frame = ttk.Frame(parent)
        background = ttk.Style(parent).lookup("TFrame", "background") or "#dcdad5"
        self.lamp = tk.Canvas(
            self.frame, width=18, height=18, highlightthickness=0, background=background
        )
        self._dot = self.lamp.create_oval(3, 3, 15, 15, fill=LAMP_COLOURS[OK], outline="#6b7280")
        self.lamp.pack(side="left", padx=(14, 6), pady=4)
        self.text = tk.StringVar(value="Ready.")
        ttk.Label(self.frame, textvariable=self.text, style="Muted.TLabel").pack(
            side="left", fill="x", pady=4
        )
        self.saved_label = ttk.Label(self.frame, text="", padding=(14, 4))
        self.saved_label.pack(side="right")
        self.progress = ttk.Progressbar(self.frame, length=160, maximum=1.0)
        self._last = OK
        self._pending = False
        self._busy = False
        self._indeterminate = False

    @property
    def busy(self) -> bool:
        """Whether a task is running."""
        return self._busy

    @property
    def level(self) -> str:
        """The level the lamp shows now."""
        return lamp_level(self._busy, self._last, self._pending)

    def say(self, text: str, level: str = OK) -> None:
        """Show a message and remember how it went (``ok``, ``warn`` or ``error``)."""
        self._last = level
        self.text.set(text)
        self._paint()

    def set_pending(self, pending: bool) -> None:
        """Note that something is (or is not) waiting to be saved."""
        self._pending = pending
        self._paint()

    def start(self, title: str) -> None:
        """A task begins: yellow lamp, progress bar."""
        self._busy = True
        self.text.set(title)
        self.progress.pack(side="right", padx=(0, 10), pady=4)
        self._set_progress(None)
        self._paint()

    def step(self, text: str, fraction: float | None) -> None:
        """The task reports what it does now and how far it is."""
        self.text.set(text)
        self._set_progress(fraction)

    def finish(self, title: str, ok: bool) -> None:
        """The task ended: hide the bar and say how it went."""
        self._busy = False
        self._set_progress(0.0)
        self.progress.pack_forget()
        if ok:
            self.say(f"{title}: done", self._last if self._last == WARN else OK)
        else:
            self.say(f"{title}: failed", ERROR)

    def _set_progress(self, fraction: float | None) -> None:
        """Set the bar to a fraction, or to the moving "unknown" look."""
        if fraction is None:
            if not self._indeterminate:
                self.progress.configure(mode="indeterminate")
                self.progress.start(15)
                self._indeterminate = True
            return
        if self._indeterminate:
            self.progress.stop()
            self.progress.configure(mode="determinate")
            self._indeterminate = False
        self.progress.configure(value=max(0.0, min(1.0, fraction)))

    def _paint(self) -> None:
        """Colour the lamp for the current level."""
        self.lamp.itemconfigure(self._dot, fill=LAMP_COLOURS[self.level])
