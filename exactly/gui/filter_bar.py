"""A line that shows the active row filter and lets the user change or clear it."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable, Sequence
from tkinter import ttk

from exactly.domain.filters import Filter
from exactly.gui.filter_dialog import Choices, edit_filter


class FilterBar:
    """Filter text with "Filter…" and "Clear" buttons.

    ``apply`` is called with the new filter (``None`` for no filter) after the
    user accepted the filter window or cleared it.
    """

    def __init__(
        self,
        parent: tk.Misc,
        columns: Callable[[], Sequence[str]],
        choices: Choices,
        apply: Callable[[Filter | None], None],
        compact: bool = False,
    ) -> None:
        """Build the bar.

        Args:
            parent: Where to put it.
            columns: Gives the column names the filter may use (asked when the
                filter window opens, since they can change).
            choices: Gives the values of a column for the pick list.
            apply: Called when the filter changed.
            compact: Put the filter text below the buttons and wrap it (for
                narrow side panels).
        """
        self.frame = ttk.Frame(parent)
        self.filter: Filter | None = None
        self._columns = columns
        self._choices = choices
        self._apply = apply
        self.text = tk.StringVar()
        line = ttk.Frame(self.frame)
        line.pack(fill="x")
        ttk.Button(line, text="Filter…", command=self._edit).pack(side="left")
        self.clear_button = ttk.Button(line, text="Clear", command=self._clear)
        self.clear_button.pack(side="left", padx=6)
        label = ttk.Label(
            self.frame if compact else line,
            textvariable=self.text,
            style="Muted.TLabel",
            wraplength=250 if compact else 0,
            justify="left",
        )
        if compact:
            label.pack(anchor="w", pady=(4, 0))
        else:
            label.pack(side="left", fill="x", expand=True)
        self._show()

    def set(self, flt: Filter | None) -> None:
        """Show a filter without calling ``apply``."""
        self.filter = flt if flt is not None and not flt.is_empty else None
        self._show()

    def _show(self) -> None:
        """Update the text and the Clear button."""
        flt = self.filter
        self.text.set("No filter: all rows" if flt is None else flt.describe())
        self.clear_button.state(["disabled"] if flt is None else ["!disabled"])

    def _edit(self) -> None:
        """Open the filter window."""
        accepted, flt = edit_filter(self.frame, self._columns(), self._choices, self.filter)
        if accepted:
            self.set(flt)
            self._apply(self.filter)

    def _clear(self) -> None:
        """Remove the filter."""
        self.set(None)
        self._apply(None)
