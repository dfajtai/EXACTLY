"""The changes of a pair of versions as a page: pickers, row filter, table, reports."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from tkinter import messagebox, ttk

from exactly.domain.filters import Filter
from exactly.errors import ExactlyError, InputError
from exactly.gui.changes import ChangeModel
from exactly.gui.changes_panel import ChangesPanel
from exactly.gui.common import TITLE, guarded
from exactly.gui.filter_bar import FilterBar
from exactly.gui.filter_dialog import Choices
from exactly.services.search import ColumnValues


@dataclass(frozen=True)
class ChangesActions:
    """What the page needs from the application.

    Attributes:
        load: ``(dataset, first, second, where)`` compares the versions (only
            the rows of the filter, if one is given) and returns the rows to
            show and a function that makes the plain text report on demand.
        open_report: Opens the HTML report in the browser.
        save_report: Saves the HTML report as a file.
        columns: ``(dataset, seqs)`` gives the column names the filter can use.
        choices: ``(dataset, seqs)`` gives the function that lists the values
            of a column for the filter's pick lists.
    """

    load: Callable[[str, int, int, Filter | None], tuple[ChangeModel, Callable[[], str]]]
    open_report: Callable[[str, int, int, Filter | None], None]
    save_report: Callable[[str, int, int, Filter | None], None]
    columns: Callable[[str, Sequence[int]], list[str]]
    choices: Callable[[str, Sequence[int]], Choices]


class ChangesPage:
    """Compare two versions of a dataset and look at the differences."""

    def __init__(self, parent: tk.Misc, actions: ChangesActions) -> None:
        """Build the page content (the caller places ``frame``)."""
        self._actions = actions
        self.dataset = ""
        self._names: dict[int, str] = {}
        self.where: Filter | None = None
        self.frame = ttk.Frame(parent)

        buttons = ttk.Frame(self.frame)
        buttons.pack(side="bottom", fill="x", pady=(10, 0))
        ttk.Button(buttons, text="Open report in browser", command=guarded(self._open_report)).pack(
            side="left"
        )
        ttk.Button(buttons, text="Save report…", command=guarded(self._save_report)).pack(
            side="left", padx=6
        )
        ttk.Label(
            buttons, text="The report contains the rows of the filter.", style="Muted.TLabel"
        ).pack(side="left", padx=10)

        pick = ttk.Frame(self.frame)
        pick.pack(fill="x", pady=(0, 8))
        self.first_var = tk.StringVar()
        self.second_var = tk.StringVar()
        ttk.Label(pick, text="Compare", style="Bold.TLabel").pack(side="left")
        self.first_box = ttk.Combobox(pick, textvariable=self.first_var, state="readonly", width=30)
        self.first_box.pack(side="left", padx=8)
        ttk.Label(pick, text="with", style="Bold.TLabel").pack(side="left")
        self.second_box = ttk.Combobox(
            pick, textvariable=self.second_var, state="readonly", width=30
        )
        self.second_box.pack(side="left", padx=8)
        for box in (self.first_box, self.second_box):
            box.bind("<<ComboboxSelected>>", lambda _e: guarded(self._picked)())

        self.bar = FilterBar(self.frame, self._columns, self._choices, self._refilter)
        self.bar.frame.pack(fill="x", pady=(0, 8))
        self.panel = ChangesPanel(self.frame)
        self.panel.frame.pack(fill="both", expand=True)

    # --- showing -----------------------------------------------------------

    def show(self, dataset: str, names: dict[int, str], first: int, second: int) -> None:
        """Compare two versions of a dataset.

        Args:
            dataset: Dataset name.
            names: Display name of every version, by number (in order).
            first: Number of the older version.
            second: Number of the newer version.
        """
        if dataset != self.dataset:
            self.where = None
            self.bar.set(None)
        self.dataset = dataset
        self._names = names
        values = [self._text(seq) for seq in names]
        self.first_box.configure(values=values)
        self.second_box.configure(values=values)
        self.first_var.set(self._text(first))
        self.second_var.set(self._text(second))
        self._compare()

    def _text(self, seq: int) -> str:
        """How a version is listed in the pickers."""
        name = self._names.get(seq, "")
        return f"{seq}  {name}".rstrip()

    def _seq(self, text: str) -> int:
        """The version number in a picker text."""
        return int(text.split()[0])

    def _pair(self) -> tuple[int, int]:
        """The two chosen versions."""
        first, second = self._seq(self.first_var.get()), self._seq(self.second_var.get())
        if first == second:
            raise InputError("Choose two different versions to compare.")
        return first, second

    def _picked(self) -> None:
        """A picker changed: compare the new pair."""
        self._compare()

    def _compare(self) -> None:
        """Compare the chosen pair with the current filter."""
        self._pair()  # complains if the two versions are the same
        try:
            self._load(self.where)
        except ExactlyError as exc:
            if self.where is None:
                raise
            messagebox.showinfo(TITLE, f"The filter was cleared: {exc}")
            self.where = None
            self.bar.set(None)
            self._load(None)

    def _load(self, where: Filter | None) -> None:
        """Compare and show; remember the filter only when that worked."""
        first, second = self._pair()
        model, text_report = self._actions.load(self.dataset, first, second, where)
        self.where = where
        title = (
            f"Version {second} of {self.dataset}"
            if first == second - 1
            else f"Version {first} → {second} of {self.dataset}"
        )
        self.panel.show(title, model, text_report)

    def _refilter(self, where: Filter | None) -> None:
        """Show the changes again for a new filter; keep the old one if that fails."""
        try:
            self._load(where)
        except ExactlyError as exc:
            messagebox.showerror(TITLE, str(exc))
            self.bar.set(self.where)

    # --- helpers -----------------------------------------------------------

    def _seqs(self) -> list[int]:
        """The two chosen version numbers as a list."""
        return list(self._pair())

    def _columns(self) -> list[str]:
        """Column names for the filter window."""
        return self._actions.columns(self.dataset, self._seqs())

    def _choices(self, column: str) -> ColumnValues:
        """The values of a column for the pick list."""
        return self._actions.choices(self.dataset, self._seqs())(column)

    def _open_report(self) -> None:
        """Open the HTML report in the browser."""
        first, second = self._pair()
        self._actions.open_report(self.dataset, first, second, self.where)

    def _save_report(self) -> None:
        """Save the HTML report."""
        first, second = self._pair()
        self._actions.save_report(self.dataset, first, second, self.where)
