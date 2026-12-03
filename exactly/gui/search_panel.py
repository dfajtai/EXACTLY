"""Search: the rows of one version that match a filter (a panel inside a page)."""

from __future__ import annotations

import csv
import tkinter as tk
from collections.abc import Callable, Sequence
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from exactly.domain.filters import Filter, canonical
from exactly.domain.models import CellValue, SnapshotInfo
from exactly.errors import ExactlyError
from exactly.gui.changes import ALL_COLUMNS
from exactly.gui.common import TITLE, guarded, local_text
from exactly.gui.filter_bar import FilterBar
from exactly.gui.filter_dialog import Choices
from exactly.services.search import ColumnValues, SearchResult

_MIN_WIDTH = 70
_MAX_WIDTH = 260


class SearchPanel:
    """Pick a version, set a row filter, see the matching rows."""

    def __init__(
        self,
        parent: tk.Misc,
        search: Callable[[int, Filter | None, str, str | None], SearchResult],
        choices_for: Callable[[int], Choices],
    ) -> None:
        """Build the panel (the caller places ``frame``).

        Args:
            parent: Where to put it.
            search: Finds the matching rows of a version for a filter, a text and
                a column to look in, or ``None`` (slow; shows its own progress window).
            choices_for: Gives, for a version number, the function that lists
                the values of a column for the filter's pick lists.
        """
        self._infos: dict[int, SnapshotInfo] = {}
        self._names: dict[int, str] = {}
        self._search = search
        self._choices_for = choices_for
        self.dataset = ""
        self.where: Filter | None = None
        self.result: SearchResult | None = None

        self.frame = ttk.Frame(parent)
        body = self.frame

        buttons = ttk.Frame(body)
        buttons.pack(side="bottom", fill="x", pady=(10, 0))
        ttk.Button(buttons, text="Save rows as CSV…", command=guarded(self.save_csv)).pack(
            side="left"
        )
        self.info = tk.StringVar()
        ttk.Label(buttons, textvariable=self.info, style="Muted.TLabel").pack(side="left", padx=12)

        top = ttk.Frame(body)
        top.pack(fill="x", pady=(0, 8))
        ttk.Label(top, text="Version", style="Bold.TLabel").pack(side="left")
        self.version_var = tk.StringVar()
        self.version_box = ttk.Combobox(
            top, textvariable=self.version_var, state="readonly", width=44
        )
        self.version_box.pack(side="left", padx=8)
        self.version_box.bind("<<ComboboxSelected>>", lambda _e: self._version_changed())

        find = ttk.Frame(body)
        find.pack(fill="x", pady=(0, 8))
        ttk.Label(find, text="Find text", style="Bold.TLabel").pack(side="left")
        self.text_var = tk.StringVar()
        entry = ttk.Entry(find, textvariable=self.text_var, width=28)
        entry.pack(side="left", padx=8)
        entry.bind("<Return>", lambda _e: guarded(self._run)())
        ttk.Label(find, text="in").pack(side="left")
        self.in_var = tk.StringVar(value=ALL_COLUMNS)
        self.in_box = ttk.Combobox(
            find, textvariable=self.in_var, state="readonly", width=26, values=[ALL_COLUMNS]
        )
        self.in_box.pack(side="left", padx=8)
        self.in_box.bind("<<ComboboxSelected>>", lambda _e: guarded(self._run)())
        ttk.Button(find, text="Find", command=guarded(self._run)).pack(side="left")
        ttk.Button(find, text="Clear", command=guarded(self._clear_text)).pack(side="left", padx=6)
        self.search_entry = entry

        self.bar = FilterBar(body, self._columns, self._choices, self._refilter)
        self.bar.frame.pack(fill="x", pady=(0, 8))

        frame = ttk.Frame(body)
        frame.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(frame, show="headings", selectmode="browse")
        vertical = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        horizontal = ttk.Scrollbar(frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        horizontal.pack(side="bottom", fill="x")
        vertical.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)

    def show(self, dataset: str, infos: Sequence[SnapshotInfo], start: int) -> None:
        """Search a dataset: list its versions and search ``start`` without a filter."""
        if dataset != self.dataset:
            self.where = None
            self.bar.set(None)
            self.text_var.set("")
            self.in_var.set(ALL_COLUMNS)
        self.dataset = dataset
        self._infos = {i.seq: i for i in infos}
        self._names = {seq: self._name(i) for seq, i in self._infos.items()}
        self.version_box.configure(values=[self._names[s] for s in sorted(self._names)])
        self.version_var.set(self._names.get(start, ""))
        self._version_changed()

    # --- helpers -----------------------------------------------------------

    @staticmethod
    def _name(info: SnapshotInfo) -> str:
        """How a version is listed."""
        label = f"  {info.label}" if info.label else ""
        return f"{info.seq}{label}  (saved {local_text(info.source.modified_at)})"

    def _seq(self) -> int:
        """The chosen version number."""
        chosen = self.version_var.get()
        return next(seq for seq, name in self._names.items() if name == chosen)

    def _columns(self) -> Sequence[str]:
        """The column names of the chosen version."""
        return self._infos[self._seq()].columns

    def _choices(self, column: str) -> ColumnValues:
        """The pick-list values of a column of the chosen version."""
        return self._choices_for(self._seq())(column)

    # --- searching ---------------------------------------------------------

    def _version_changed(self) -> None:
        """Search the other version; the filter stays if its columns exist there."""
        columns = list(self._columns())
        self.in_box.configure(values=[ALL_COLUMNS, *columns])
        if self.in_var.get() not in (ALL_COLUMNS, *columns):
            self.in_var.set(ALL_COLUMNS)
        missing = self.where.unknown_columns(self._columns()) if self.where else []
        if missing:
            messagebox.showinfo(
                TITLE,
                "The filter was cleared: this version has no column " + ", ".join(missing) + ".",
                parent=self.frame,
            )
            self.where = None
            self.bar.set(None)
        guarded(self._run)()

    def _refilter(self, where: Filter | None) -> None:
        """Search again for a new filter; keep the old one if that fails."""
        before = self.where
        self.where = where
        try:
            self._run()
        except ExactlyError as exc:
            self.where = before
            self.bar.set(before)
            messagebox.showerror(TITLE, str(exc), parent=self.frame)

    def _run(self) -> None:
        """Search and fill the table."""
        chosen = self.in_var.get()
        column = None if chosen == ALL_COLUMNS else chosen
        result = self._search(self._seq(), self.where, self.text_var.get(), column)
        self.result = result
        self.tree.delete(*self.tree.get_children())
        self.tree.configure(columns=[str(i) for i in range(len(result.columns))])
        for index, name in enumerate(result.columns):
            ident = str(index)
            self.tree.heading(ident, text=name)
            widest = max([len(name)] + [len(_text(r[index])) for r in result.rows[:200]])
            self.tree.column(
                ident, width=min(max(widest * 8 + 16, _MIN_WIDTH), _MAX_WIDTH), anchor="w"
            )
        for number, row in enumerate(result.rows):
            self.tree.insert("", "end", iid=str(number), values=[_text(v) for v in row])
        note = f"{result.total} of {result.searched} rows match"
        if result.text_columns:
            where_text = (
                f"in {result.text_columns[0]}"
                if len(result.text_columns) == 1 and self.in_var.get() != ALL_COLUMNS
                else f"in {len(result.text_columns)} of {len(result.columns)} columns"
            )
            note += f" (text {where_text})"
        if result.total > len(result.rows):
            note += f" (showing the first {len(result.rows)})"
        self.info.set(note)

    def _clear_text(self) -> None:
        """Forget the search text and search again."""
        self.text_var.set("")
        self._run()

    # --- saving ------------------------------------------------------------

    def save_csv(self) -> None:
        """Save the rows shown as a CSV file (opens in Excel)."""
        result = self.result
        if result is None or not result.rows:
            messagebox.showinfo(TITLE, "There are no rows to save.", parent=self.frame)
            return
        chosen = filedialog.asksaveasfilename(
            parent=self.frame,
            title="Save rows",
            defaultextension=".csv",
            filetypes=[("CSV", "*.csv")],
        )
        if not chosen:
            return
        with open(Path(chosen), "w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle, delimiter=";")
            writer.writerow(result.columns)
            for row in result.rows:
                writer.writerow(_text(v) for v in row)
        self.info.set(f"Saved {len(result.rows)} rows to {chosen}")


def _text(value: CellValue) -> str:
    """A cell as text for the table (empty cells are blank)."""
    text = canonical(value)
    return "" if text is None else text
