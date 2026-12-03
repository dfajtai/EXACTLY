"""The changes view: a summary, filters and a table of changed rows."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

from exactly.domain.models import ChangeKind
from exactly.gui.changes import ALL_COLUMNS, CellNode, ChangeModel, RowNode, select_rows

ROW_LIMIT = 1500
_KIND_TEXT = {
    ChangeKind.ADDED: "Added",
    ChangeKind.REMOVED: "Removed",
    ChangeKind.MODIFIED: "Modified",
}
_KIND_COLOURS = {
    ChangeKind.ADDED: "#e7f6ec",
    ChangeKind.REMOVED: "#fdecec",
    ChangeKind.MODIFIED: "#fff7e0",
}
_PLACEHOLDER = "placeholder"


class ChangesPanel:
    """Shows the result of a comparison as a table, or as the text report."""

    def __init__(self, parent: tk.Misc, text_report: Callable[[], str] | None = None) -> None:
        """Build the view.

        Args:
            parent: Where to put it.
            text_report: Called to get the plain text report when the user
                switches to it; may be slow, so it is only called on demand.
        """
        self.frame = ttk.Frame(parent)
        self._model: ChangeModel | None = None
        self._text_report = text_report
        self._rows: list[RowNode] = []
        self._text_loaded = False

        self.heading = ttk.Label(self.frame, text="Changes", style="Title.TLabel")
        self.heading.pack(anchor="w")
        self.counts = ttk.Frame(self.frame)
        self.counts.pack(fill="x", pady=(4, 6))
        self.count_labels: dict[str, ttk.Label] = {}
        for key, style in (
            ("added", "Added.TLabel"),
            ("removed", "Removed.TLabel"),
            ("modified", "Modified.TLabel"),
            ("unchanged", "Muted.TLabel"),
        ):
            label = ttk.Label(self.counts, text="", style=style)
            label.pack(side="left", padx=(0, 16))
            self.count_labels[key] = label

        self.notes = ttk.Label(self.frame, text="", style="Warning.TLabel", wraplength=560)
        self.notes.pack(anchor="w")

        bar = ttk.Frame(self.frame)
        bar.pack(fill="x", pady=(2, 6))
        self.view_var = tk.StringVar(value="table")
        for text, value in (("Table", "table"), ("Text report", "text")):
            ttk.Radiobutton(
                bar,
                text=text,
                value=value,
                variable=self.view_var,
                style="Toolbutton",
                command=self._switch,
            ).pack(side="left", padx=(0, 4))
        self.kind_vars: dict[ChangeKind, tk.BooleanVar] = {}
        for kind in ChangeKind:
            var = tk.BooleanVar(value=True)
            self.kind_vars[kind] = var
            ttk.Checkbutton(bar, text=_KIND_TEXT[kind], variable=var, command=self._fill).pack(
                side="left", padx=(10, 0)
            )
        self.search_var = tk.StringVar()
        self.in_var = tk.StringVar(value=ALL_COLUMNS)
        self.in_box = ttk.Combobox(
            bar, textvariable=self.in_var, state="readonly", width=18, values=[ALL_COLUMNS]
        )
        self.in_box.pack(side="right")
        self.in_box.bind("<<ComboboxSelected>>", lambda _e: self._fill())
        ttk.Label(bar, text="in").pack(side="right", padx=4)
        entry = ttk.Entry(bar, textvariable=self.search_var, width=18)
        entry.pack(side="right")
        ttk.Label(bar, text="Search").pack(side="right", padx=(0, 4))
        entry.bind("<KeyRelease>", lambda _e: self._fill())
        self.search_entry = entry

        self.table = ttk.Frame(self.frame)
        self.tree = ttk.Treeview(
            self.table, columns=("kind", "old", "new"), show="tree headings", selectmode="browse"
        )
        scroll = ttk.Scrollbar(self.table, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.heading("#0", text="Row / column")
        self.tree.heading("kind", text="Change")
        self.tree.heading("old", text="Before")
        self.tree.heading("new", text="After")
        self.tree.column("#0", width=270, anchor="w")
        self.tree.column("kind", width=80, anchor="w")
        self.tree.column("old", width=170, anchor="w")
        self.tree.column("new", width=190, anchor="w")
        for kind, colour in _KIND_COLOURS.items():
            self.tree.tag_configure(kind.value, background=colour)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewOpen>>", lambda _e: self._open())

        self.text_box = ttk.Frame(self.frame)
        self.text = tk.Text(
            self.text_box,
            wrap="none",
            state="disabled",
            relief="flat",
            background="#ffffff",
            foreground="#111827",
        )
        self.text.configure(font=("Consolas" if _windows() else "monospace", 10))
        vertical = ttk.Scrollbar(self.text_box, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=vertical.set)
        self.text.pack(side="left", fill="both", expand=True)
        vertical.pack(side="right", fill="y")

        self.limit_note = ttk.Label(self.frame, text="", style="Muted.TLabel")
        self.limit_note.pack(side="bottom", anchor="w")
        self.table.pack(fill="both", expand=True)

    # --- showing -----------------------------------------------------------

    def show(
        self, title: str, model: ChangeModel, text_report: Callable[[], str] | None = None
    ) -> None:
        """Show a comparison."""
        self._model = model
        self._text_report = text_report
        self._text_loaded = False
        self.heading.configure(text=title)
        columns = list(model.searchable_columns)
        self.in_box.configure(values=[ALL_COLUMNS, *columns])
        if self.in_var.get() not in (ALL_COLUMNS, *columns):
            self.in_var.set(ALL_COLUMNS)
        self.count_labels["added"].configure(text=f"+{model.added} added")
        self.count_labels["removed"].configure(text=f"−{model.removed} removed")
        self.count_labels["modified"].configure(
            text=f"~{model.modified} modified ({model.cells} cells)"
        )
        self.count_labels["unchanged"].configure(text=f"{model.unchanged} unchanged")
        notes = []
        if model.where:
            notes.append("Filter: " + model.where)
        if model.added_columns:
            notes.append("New columns: " + ", ".join(model.added_columns))
        if model.removed_columns:
            notes.append("Removed columns: " + ", ".join(model.removed_columns))
        if model.formula_columns:
            notes.append("ƒ computed by formulas: " + ", ".join(model.formula_columns))
        if model.ignored_columns:
            notes.append("Not compared: " + ", ".join(model.ignored_columns))
        if model.excluded:
            notes.append(f"{model.excluded} rows left out (empty or repeated key)")
        self.notes.configure(text="   ·   ".join(notes))
        self._fill()
        if self.view_var.get() == "text":
            self._load_text()

    def show_message(self, title: str, message: str) -> None:
        """Show a message instead of a comparison."""
        self._model = None
        self._text_loaded = False
        self.heading.configure(text=title)
        for label in self.count_labels.values():
            label.configure(text="")
        self.notes.configure(text="")
        self.tree.delete(*self.tree.get_children())
        self.limit_note.configure(text=message)
        self._set_text(message)

    # --- table -------------------------------------------------------------

    def _search_column(self) -> str | None:
        """The column the search is limited to, or ``None`` for all searched columns."""
        chosen = self.in_var.get()
        return None if chosen == ALL_COLUMNS else chosen

    def _kinds(self) -> set[ChangeKind]:
        """The kinds of change that are switched on."""
        return {kind for kind, var in self.kind_vars.items() if var.get()}

    def _fill(self) -> None:
        """Fill the table with the rows that match the filters."""
        self.tree.delete(*self.tree.get_children())
        model = self._model
        if model is None:
            return
        self._rows, total = select_rows(
            model, self._kinds(), self.search_var.get(), ROW_LIMIT, self._search_column()
        )
        for number, row in enumerate(self._rows):
            item = self.tree.insert(
                "",
                "end",
                iid=f"r{number}",
                text=row.name,
                values=(_KIND_TEXT[row.kind], "", row.summary),
                tags=(row.kind.value,),
            )
            self.tree.insert(item, "end", iid=f"r{number}.{_PLACEHOLDER}", text="…")
        if not model.has_differences:
            self.limit_note.configure(text="The two versions are identical.")
        elif total > len(self._rows):
            self.limit_note.configure(
                text=f"Showing the first {len(self._rows)} of {total} rows. "
                "Narrow it with the filters, or open the report for everything."
            )
        else:
            self.limit_note.configure(text=f"{total} rows. Open a row to see its cells.")

    def _open(self) -> None:
        """Fill the cells of a row when it is opened."""
        focus = self.tree.focus()
        if not focus.startswith("r") or "." in focus:
            return
        children = self.tree.get_children(focus)
        if len(children) != 1 or not children[0].endswith(_PLACEHOLDER):
            return
        self.tree.delete(children[0])
        row = self._rows[int(focus[1:])]
        for number, cell in enumerate(row.cells):
            self._insert_cell(focus, number, cell)

    def _insert_cell(self, parent: str, number: int, cell: CellNode) -> None:
        """Add one cell below its row."""
        self.tree.insert(
            parent,
            "end",
            iid=f"{parent}.c{number}",
            text=cell.label,
            values=("", cell.old, cell.new),
        )

    # --- text report -------------------------------------------------------

    def _switch(self) -> None:
        """Show the table or the text report."""
        if self.view_var.get() == "text":
            self.table.pack_forget()
            self.text_box.pack(fill="both", expand=True)
            self._load_text()
        else:
            self.text_box.pack_forget()
            self.table.pack(fill="both", expand=True)

    def _load_text(self) -> None:
        """Get the text report the first time it is wanted."""
        if self._text_loaded or self._text_report is None:
            return
        self._set_text(self._text_report())
        self._text_loaded = True

    def _set_text(self, text: str) -> None:
        """Put text into the read-only box."""
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("1.0", text)
        self.text.configure(state="disabled")


def _windows() -> bool:
    """Whether this is Windows (decides the monospace font)."""
    import sys

    return sys.platform == "win32"
