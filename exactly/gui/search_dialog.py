"""Search: the rows of one version that match a filter."""

from __future__ import annotations

import csv
import tkinter as tk
from collections.abc import Callable, Sequence
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from exactly.domain.filters import Filter, canonical
from exactly.domain.models import CellValue, SnapshotInfo
from exactly.errors import ExactlyError
from exactly.gui.common import TITLE, fit, guarded, local_text
from exactly.gui.filter_bar import FilterBar
from exactly.gui.filter_dialog import Choices
from exactly.services.search import ColumnValues, SearchResult

_MIN_WIDTH = 70
_MAX_WIDTH = 260


class SearchDialog:
    """Pick a version, set a row filter, see the matching rows."""

    def __init__(
        self,
        parent: tk.Misc,
        dataset: str,
        infos: Sequence[SnapshotInfo],
        start: int,
        search: Callable[[int, Filter | None], SearchResult],
        choices_for: Callable[[int], Choices],
    ) -> None:
        """Build and show the window (it stays open next to the main window).

        Args:
            parent: Window the search belongs to.
            dataset: Dataset name, for the title.
            infos: The versions of the dataset.
            start: Number of the version to search first.
            search: Finds the matching rows of a version (slow; shows its own
                progress window).
            choices_for: Gives, for a version number, the function that lists
                the values of a column for the filter's pick lists.
        """
        self._infos = {i.seq: i for i in infos}
        self._search = search
        self._choices_for = choices_for
        self.where: Filter | None = None
        self.result: SearchResult | None = None

        win = tk.Toplevel(parent)
        self.window = win
        win.title(f"{TITLE}: search in {dataset}")
        fit(win, 1100, 640)
        win.minsize(640, 420)
        body = ttk.Frame(win, padding=14)
        body.pack(fill="both", expand=True)

        buttons = ttk.Frame(body)
        buttons.pack(side="bottom", fill="x", pady=(10, 0))
        ttk.Button(buttons, text="Close", command=win.destroy).pack(side="right")
        ttk.Button(buttons, text="Save rows as CSV…", command=guarded(self.save_csv)).pack(
            side="left"
        )
        self.info = tk.StringVar()
        ttk.Label(buttons, textvariable=self.info, style="Muted.TLabel").pack(side="left", padx=12)

        top = ttk.Frame(body)
        top.pack(fill="x", pady=(0, 8))
        ttk.Label(top, text="Version", style="Bold.TLabel").pack(side="left")
        self._names = {seq: self._name(i) for seq, i in self._infos.items()}
        self.version_var = tk.StringVar(value=self._names.get(start, ""))
        box = ttk.Combobox(
            top,
            textvariable=self.version_var,
            values=[self._names[s] for s in sorted(self._names)],
            state="readonly",
            width=44,
        )
        box.pack(side="left", padx=8)
        box.bind("<<ComboboxSelected>>", lambda _e: self._version_changed())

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
        win.bind("<Escape>", lambda _e: win.destroy())
        win.transient(parent.winfo_toplevel())
        guarded(self._run)()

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
        missing = self.where.unknown_columns(self._columns()) if self.where else []
        if missing:
            messagebox.showinfo(
                TITLE,
                "The filter was cleared: this version has no column " + ", ".join(missing) + ".",
                parent=self.window,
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
            messagebox.showerror(TITLE, str(exc), parent=self.window)

    def _run(self) -> None:
        """Search and fill the table."""
        result = self._search(self._seq(), self.where)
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
        if result.total > len(result.rows):
            note += f" (showing the first {len(result.rows)})"
        self.info.set(note)

    # --- saving ------------------------------------------------------------

    def save_csv(self) -> None:
        """Save the rows shown as a CSV file (opens in Excel)."""
        result = self.result
        if result is None or not result.rows:
            messagebox.showinfo(TITLE, "There are no rows to save.", parent=self.window)
            return
        chosen = filedialog.asksaveasfilename(
            parent=self.window,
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
