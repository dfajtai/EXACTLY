"""Modal dialogs: the column editor and the "add versions" list."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from exactly.domain.definition import ColumnRole, ColumnType
from exactly.errors import ExactlyError, InputError
from exactly.gui.changes import FORMULA
from exactly.gui.common import KEY_ROW, STRIPE, TITLE, fit, guarded
from exactly.gui.editor import DefinitionEditor
from exactly.gui.tasks import run_blocking
from exactly.gui.workflow import (
    Version,
    dataset_name_for,
    plan_versions,
    sort_by_date,
    suggest_dataset,
    with_label,
)
from exactly.infrastructure.excel import list_sheets
from exactly.infrastructure.reporting import format_value

WORKBOOKS = [("Excel workbooks", "*.xlsx *.xlsm"), ("All files", "*.*")]
DEFINITIONS = [("Definition files", "*.json"), ("All files", "*.*")]


AS_BEFORE = "(as before)"


def _modal(window: tk.Toplevel, parent: tk.Misc) -> None:
    """Make a dialog modal over its parent and wait until it is closed."""
    window.transient(parent)  # type: ignore[call-overload]
    window.grab_set()
    window.wait_window()


class DefinitionDialog:
    """Check or change what each column of the workbook means."""

    def __init__(self, parent: tk.Misc, editor: DefinitionEditor) -> None:
        """Build and show the dialog; returns when it is closed.

        Args:
            parent: Window the dialog belongs to.
            editor: The editor holding the opened workbook; it keeps the choices.
        """
        self.editor = editor
        self.accepted = False
        name = editor.path.name if editor.path else ""
        win = tk.Toplevel(parent)
        self.window = win
        win.title(f"Columns of {name}")
        fit(win, 980, 720)
        win.minsize(640, 420)
        body = ttk.Frame(win, padding=14)
        body.pack(fill="both", expand=True)

        buttons = ttk.Frame(body)
        buttons.pack(side="bottom", fill="x", pady=(10, 0))
        ttk.Button(buttons, text="Load definition file…", command=guarded(self._load)).pack(
            side="left"
        )
        ttk.Button(buttons, text="Save definition file…", command=guarded(self._save)).pack(
            side="left", padx=6
        )
        ttk.Button(buttons, text="Cancel", command=win.destroy).pack(side="right")
        ttk.Button(
            buttons,
            text="Use this definition",
            style="Accent.TButton",
            command=guarded(self._accept),
        ).pack(side="right", padx=6)
        ttk.Label(body, text="What does each column mean?", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            body,
            text="The program made a suggestion. Usually you only need to check the key "
            "column (it identifies a row, for example an ID).",
            style="Muted.TLabel",
        ).pack(anchor="w", pady=(2, 10))

        layout = ttk.Frame(body)
        layout.pack(fill="x")
        self.sheet_var = tk.StringVar()
        self.header_var = tk.StringVar()
        self.range_var = tk.StringVar()
        ttk.Label(layout, text="Sheet").pack(side="left")
        self.sheet_box = ttk.Combobox(
            layout,
            textvariable=self.sheet_var,
            state="readonly",
            width=22,
            values=editor.sheets,
        )
        self.sheet_box.pack(side="left", padx=(4, 12))
        ttk.Label(layout, text="Header row").pack(side="left")
        ttk.Entry(layout, textvariable=self.header_var, width=5).pack(side="left", padx=(4, 12))
        ttk.Label(layout, text="Range (A1:AB500)").pack(side="left")
        ttk.Entry(layout, textvariable=self.range_var, width=14).pack(side="left", padx=(4, 12))
        ttk.Button(layout, text="Reload", command=guarded(self._reload)).pack(side="left")

        names = ("name", "type", "role", "search", "title", "samples", "reason")
        frame = ttk.Frame(body)
        frame.pack(fill="both", expand=True, pady=(10, 4))
        self.columns_tree = ttk.Treeview(
            frame, columns=names, show="headings", height=9, selectmode="browse"
        )
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.columns_tree.yview)
        self.columns_tree.configure(yscrollcommand=scroll.set)
        for ident, title, width in (
            ("name", "Column", 190),
            ("type", "Type", 80),
            ("role", "Role", 80),
            ("search", "Searched", 90),
            ("title", "Row name", 96),
            ("samples", "Example values", 190),
            ("reason", "Why this suggestion", 230),
        ):
            self.columns_tree.heading(ident, text=title)
            self.columns_tree.column(ident, width=width, anchor="w")
        self.columns_tree.tag_configure("key", background=KEY_ROW)
        self.columns_tree.tag_configure("stripe", background=STRIPE)
        self.columns_tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.columns_tree.bind("<<TreeviewSelect>>", lambda _e: self._select())

        edit = ttk.Frame(body)
        edit.pack(fill="x", pady=4)
        self.type_var = tk.StringVar()
        self.role_var = tk.StringVar()
        ttk.Label(edit, text="Selected column:", style="Bold.TLabel").pack(side="left")
        ttk.Label(edit, text="  Type").pack(side="left")
        self.type_box = ttk.Combobox(
            edit,
            textvariable=self.type_var,
            state="readonly",
            width=10,
            values=[t.value for t in ColumnType],
        )
        self.type_box.pack(side="left", padx=4)
        ttk.Label(edit, text="Role").pack(side="left")
        self.role_box = ttk.Combobox(
            edit,
            textvariable=self.role_var,
            state="readonly",
            width=10,
            values=[r.value for r in ColumnRole],
        )
        self.role_box.pack(side="left", padx=4)
        for box in (self.type_box, self.role_box):
            box.bind("<<ComboboxSelected>>", lambda _e: guarded(self._change)())
        ttk.Button(edit, text="Use as key", command=guarded(self._make_key)).pack(
            side="left", padx=8
        )
        more = ttk.Frame(body)
        more.pack(fill="x", pady=(0, 4))
        self.search_var = tk.BooleanVar(value=True)
        self.title_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            more,
            text="Searched when no column is chosen",
            variable=self.search_var,
            command=guarded(self._change_more),
        ).pack(side="left")
        ttk.Checkbutton(
            more,
            text="Part of the row name",
            variable=self.title_var,
            command=guarded(self._change_more),
        ).pack(side="left", padx=16)
        ttk.Label(
            body,
            text="key: identifies a row · data: compared · ignore: stored, not compared · "
            "exclude: not stored.   Row name: the values of these columns (in the order you "
            "tick them) are shown with the key, for example the name of a person for an ID.",
            style="Muted.TLabel",
            wraplength=900,
            justify="left",
        ).pack(anchor="w")

        self.problem_label = ttk.Label(body, text="", style="Warning.TLabel", wraplength=900)
        self.problem_label.pack(anchor="w", pady=(4, 0))
        self.formula_label = ttk.Label(body, text="", style="Muted.TLabel", wraplength=900)
        self.formula_label.pack(anchor="w", pady=(2, 0))
        ttk.Label(body, text="Preview of the first rows", style="Bold.TLabel").pack(
            anchor="w", pady=(8, 2)
        )
        self.preview_frame = ttk.Frame(body, height=150)
        self.preview_frame.pack(fill="both", expand=True)

        win.bind("<Escape>", lambda _e: win.destroy())

        self._refresh()
        _modal(win, parent)

    # --- actions -----------------------------------------------------------

    def _reload(self) -> None:
        """Read the table again with the typed sheet, header row and range."""
        sheet, header, cell_range = (
            self.sheet_var.get(),
            self.header_var.get(),
            self.range_var.get(),
        )
        run_blocking(
            self.window,
            "Reading the workbook",
            lambda _p: self.editor.set_layout(sheet, header, cell_range),
        )
        self._refresh()

    def _load(self) -> None:
        """Apply a definition file."""
        chosen = filedialog.askopenfilename(
            parent=self.window, title="Load definition", filetypes=DEFINITIONS
        )
        if chosen:
            run_blocking(
                self.window,
                "Reading the workbook",
                lambda _p: self.editor.load_definition_file(Path(chosen)),
            )
            self._refresh()

    def _save(self) -> None:
        """Save the definition as a JSON file."""
        path = self.editor.path
        chosen = filedialog.asksaveasfilename(
            parent=self.window,
            title="Save definition",
            defaultextension=".json",
            initialfile=f"{path.stem if path else 'table'}.definition.json",
            filetypes=DEFINITIONS,
        )
        if chosen:
            self.editor.save_definition_file(Path(chosen))
            messagebox.showinfo(TITLE, f"Saved {chosen}", parent=self.window)

    def _accept(self) -> None:
        """Close the dialog if the definition is usable."""
        if not self.editor.has_key:
            raise InputError("Choose the key column first: select it and press 'Use as key'.")
        self.accepted = True
        self.window.destroy()

    def _selected(self) -> int | None:
        """Index of the selected column row."""
        selection = self.columns_tree.selection()
        return int(selection[0]) if selection else None

    def _select(self) -> None:
        """Show type and role of the selected column."""
        index = self._selected()
        if index is not None:
            row = self.editor.columns[index]
            self.type_var.set(row.type.value)
            self.role_var.set(row.role.value)
            self.search_var.set(row.searchable)
            self.title_var.set(row.name in self.editor.label_columns)

    def _change(self) -> None:
        """Apply the drop-down choices to the selected column."""
        index = self._selected()
        if index is None:
            return
        self.editor.set_type(index, ColumnType(self.type_var.get()))
        self.editor.set_role(index, ColumnRole(self.role_var.get()))
        self._refresh(keep=index)

    def _change_more(self) -> None:
        """Apply the search and row name check boxes to the selected column."""
        index = self._selected()
        if index is None:
            self.search_var.set(True)
            self.title_var.set(False)
            raise InputError("Select a column first.")
        self.editor.set_searchable(index, self.search_var.get())
        try:
            self.editor.set_in_label(index, self.title_var.get())
        except InputError:
            self.title_var.set(False)
            raise
        self._refresh(keep=index)

    def _make_key(self) -> None:
        """Make the selected column the key."""
        index = self._selected()
        if index is None:
            raise InputError("Select a column first.")
        self.editor.set_role(index, ColumnRole.KEY)
        self._refresh(keep=index)

    # --- display -----------------------------------------------------------

    def _refresh(self, keep: int | None = None) -> None:
        """Show the editor's state in the widgets."""
        editor = self.editor
        self.sheet_var.set(editor.sheet or "")
        self.header_var.set("" if editor.header_row is None else str(editor.header_row))
        self.range_var.set(editor.range_text)
        self.columns_tree.delete(*self.columns_tree.get_children())
        computed = set(editor.formula_columns)
        self.formula_label.configure(
            text=(
                f"{FORMULA} = the cells are formulas: " + ", ".join(editor.formula_columns) + ". "
                "EXACTLY compares their results (the values Excel saved), not the formulas."
            )
            if computed
            else ""
        )
        for index, row in enumerate(editor.columns):
            tags = ("key",) if row.role is ColumnRole.KEY else (("stripe",) if index % 2 else ())
            self.columns_tree.insert(
                "",
                "end",
                iid=str(index),
                tags=tags,
                values=(
                    f"{row.name}  {FORMULA}" if row.name in computed else row.name,
                    row.type.value,
                    row.role.value,
                    "yes" if row.searchable else "no",
                    self._title_mark(row.name),
                    row.samples,
                    row.reason,
                ),
            )
        if keep is not None:
            self.columns_tree.selection_set(str(keep))
        self._show_preview()
        problems = editor.problems()
        self.problem_label.configure(
            text=""
            if not problems
            else "Values that do not fit their type (kept as they are): "
            + "; ".join(f"{p.column} ({p.count})" for p in problems)
        )

    def _title_mark(self, name: str) -> str:
        """The place of a column in the row name (1, 2, …), or blank."""
        labels = self.editor.label_columns
        return str(labels.index(name) + 1) if name in labels else ""

    def _show_preview(self) -> None:
        """Rebuild the preview grid for the current table."""
        for child in self.preview_frame.winfo_children():
            child.destroy()
        columns, rows = self.editor.preview()
        if not columns:
            return
        ids = tuple(f"c{i}" for i in range(len(columns)))
        tree = ttk.Treeview(self.preview_frame, columns=ids, show="headings", height=6)
        horizontal = ttk.Scrollbar(self.preview_frame, orient="horizontal", command=tree.xview)
        tree.configure(xscrollcommand=horizontal.set)
        for ident, name in zip(ids, columns):
            tree.heading(ident, text=name)
            tree.column(ident, width=110, stretch=False)
        for row in rows:
            tree.insert("", "end", values=[format_value(v) for v in row])
        tree.pack(fill="both", expand=True)
        horizontal.pack(fill="x")


@dataclass(frozen=True)
class AddRequest:
    """What the user chose in the "add versions" dialog.

    Attributes:
        versions: Workbooks in storing order, with labels.
        dataset: Dataset the snapshots belong to.
        review: Whether to check the columns before storing.
        mode: ``"file"`` (every workbook is one version of one table; the
            default), ``"tables"`` (every ticked sheet is its own dataset and
            every workbook adds a version to each) or ``"sheets"`` (the ticked
            sheets of the one workbook are the versions of one table).
        sheets: The sheet to read in ``"file"`` mode (empty: as before, the one
            the definition names or the first), or the ticked sheets.
    """

    versions: tuple[Version, ...]
    dataset: str
    review: bool
    mode: str = "file"
    sheets: tuple[str, ...] = ()


class AddVersionsDialog:
    """List the chosen workbooks by date; reorder, relabel, then store them."""

    def __init__(
        self,
        parent: tk.Misc,
        versions: Sequence[Version],
        datasets: Sequence[str],
        initial_dir: Path | None = None,
        latest_files: dict[str, str] | None = None,
    ) -> None:
        """Build and show the dialog; returns when it is closed.

        Args:
            parent: Window the dialog belongs to.
            versions: The chosen workbooks, already ordered by date.
            datasets: Datasets that already exist in the project.
            initial_dir: Folder for the "Add more files" chooser.
            latest_files: File name of the newest stored version per dataset,
                used to guess which dataset the new files belong to.
        """
        self.result: AddRequest | None = None
        self.versions = list(versions)
        self._existing = list(datasets)
        self._latest_files = latest_files or {}
        self._initial_dir = initial_dir
        win = tk.Toplevel(parent)
        self.window = win
        win.title("Add versions")
        fit(win, 860, 560)
        win.minsize(620, 380)
        body = ttk.Frame(win, padding=14)
        body.pack(fill="both", expand=True)
        buttons = ttk.Frame(body)
        buttons.pack(side="bottom", fill="x", pady=(12, 0))
        ttk.Button(buttons, text="Cancel", command=win.destroy).pack(side="right")
        ttk.Button(
            buttons, text="Store versions", style="Accent.TButton", command=guarded(self._accept)
        ).pack(side="right", padx=6)
        ttk.Label(body, text="Add versions to the project", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            body,
            text="Oldest first, by the date each file was saved. Change the order or the "
            "labels if needed.",
            style="Muted.TLabel",
        ).pack(anchor="w", pady=(2, 10))

        middle = ttk.Frame(body)
        middle.pack(fill="both", expand=True)
        frame = ttk.Frame(middle)
        frame.pack(side="left", fill="both", expand=True)
        names = ("order", "saved", "file", "label")
        self.tree = ttk.Treeview(
            frame, columns=names, show="headings", selectmode="browse", height=7
        )
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        for ident, title, width in (
            ("order", "#", 40),
            ("saved", "Saved", 140),
            ("file", "File", 330),
            ("label", "Label", 150),
        ):
            self.tree.heading(ident, text=title)
            self.tree.column(ident, width=width, anchor="w")
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._show_label())

        side = ttk.Frame(middle, padding=(10, 0, 0, 0))
        side.pack(side="left", fill="y")
        for text, action in (
            ("Add files…", self._add_files),
            ("Move up", lambda: self._move(-1)),
            ("Move down", lambda: self._move(1)),
            ("Sort by date", self._sort),
            ("Remove", self._remove),
        ):
            ttk.Button(side, text=text, command=guarded(action)).pack(fill="x", pady=2)

        label_row = ttk.Frame(body)
        label_row.pack(fill="x", pady=(8, 0))
        ttk.Label(label_row, text="Label of the selected file").pack(side="left")
        self.label_var = tk.StringVar()
        entry = ttk.Entry(label_row, textvariable=self.label_var, width=30)
        entry.pack(side="left", padx=8)
        entry.bind("<KeyRelease>", lambda _e: self._set_label())

        self._build_dataset_choice(body)
        self._build_sheets(body)
        win.bind("<Escape>", lambda _e: win.destroy())

        self._fill()
        _modal(win, parent)

    # --- dataset -----------------------------------------------------------

    def _build_dataset_choice(self, body: ttk.Frame) -> None:
        """Ask clearly: add to an existing dataset, or start a new one."""
        guess = (
            suggest_dataset(self.versions[0].path, self._latest_files)
            if self.versions and self._existing
            else None
        )
        use_existing = bool(self._existing) and guess is not None
        self.target_var = tk.StringVar(value="existing" if use_existing else "new")
        self.existing_var = tk.StringVar(
            value=guess or (self._existing[-1] if self._existing else "")
        )
        self.new_var = tk.StringVar(value=self._stem())
        box = ttk.LabelFrame(body, text=" Which table are these versions of? ", padding=10)
        box.pack(fill="x", pady=(10, 0))
        if self._existing:
            row = ttk.Frame(box)
            row.pack(fill="x")
            ttk.Radiobutton(
                row,
                text="More versions of the existing dataset",
                value="existing",
                variable=self.target_var,
                command=self._target_changed,
            ).pack(side="left")
            self.existing_box = ttk.Combobox(
                row,
                textvariable=self.existing_var,
                values=self._existing,
                state="readonly",
                width=28,
            )
            self.existing_box.pack(side="left", padx=8)
        row = ttk.Frame(box)
        row.pack(fill="x", pady=(6 if self._existing else 0, 0))
        ttk.Radiobutton(
            row,
            text="A new dataset (another table)",
            value="new",
            variable=self.target_var,
            command=self._target_changed,
        ).pack(side="left")
        self.new_entry = ttk.Entry(row, textvariable=self.new_var, width=30)
        self.new_entry.pack(side="left", padx=8)
        self.review_var = tk.BooleanVar(value=not use_existing)
        ttk.Checkbutton(row, text="Check the columns first", variable=self.review_var).pack(
            side="left", padx=12
        )
        if self._existing:
            note = (
                "These files look like the existing dataset."
                if use_existing
                else "No existing dataset looks like these files, so a new one is suggested."
            )
            ttk.Label(
                box,
                text=f"{note} A project can hold several datasets; they are kept apart.",
                style="Muted.TLabel",
                wraplength=780,
                justify="left",
            ).pack(anchor="w", pady=(6, 0))
        self._target_changed()

    def _target_changed(self) -> None:
        """Enable the field that belongs to the chosen target."""
        existing = self.target_var.get() == "existing"
        self.new_entry.configure(state="disabled" if existing else "normal")
        if self._existing:
            self.existing_box.configure(state="readonly" if existing else "disabled")
        if existing:
            self.review_var.set(False)

    def _dataset(self) -> str:
        """The chosen dataset name."""
        value = self.existing_var if self.target_var.get() == "existing" else self.new_var
        return value.get().strip()

    # --- sheets ------------------------------------------------------------

    def _build_sheets(self, body: ttk.Frame) -> None:
        """Offer the sheet choices when the workbook has several sheets."""
        self.mode_var = tk.StringVar(value="file")
        self.sheet_var = tk.StringVar(value=AS_BEFORE)
        self._sheet_names: list[str] = []
        self._sheet_list: tk.Listbox | None = None
        if self.versions:
            try:
                self._sheet_names = list_sheets(self.versions[0].path)
            except ExactlyError:
                self._sheet_names = []
        if len(self._sheet_names) < 2:
            return
        fit(self.window, 900, 740)
        self.window.minsize(760, 660)
        box = ttk.LabelFrame(body, text=" This workbook has several sheets ", padding=10)
        box.pack(fill="x", pady=(12, 0))
        left = ttk.Frame(box)
        left.pack(side="left", fill="y")
        row = ttk.Frame(left)
        row.pack(fill="x")
        ttk.Radiobutton(
            row,
            text="One table: read the sheet",
            value="file",
            variable=self.mode_var,
            command=self._mode_changed,
        ).pack(side="left")
        self.sheet_box = ttk.Combobox(
            row,
            textvariable=self.sheet_var,
            values=[AS_BEFORE, *self._sheet_names],
            state="readonly",
            width=24,
        )
        self.sheet_box.pack(side="left", padx=8)
        for value, text in (
            (
                "tables",
                "Several tables: each ticked sheet is its own dataset",
            ),
            (
                "sheets",
                "The sheets are the versions of one table (one workbook)",
            ),
        ):
            ttk.Radiobutton(
                left,
                text=text,
                value=value,
                variable=self.mode_var,
                command=self._mode_changed,
            ).pack(anchor="w", pady=(6, 0))
        ttk.Label(
            left,
            text="'One table' is the usual way: each file is one version. '(as before)' reads "
            "the sheet named in the definition, else the first.",
            style="Muted.TLabel",
            wraplength=420,
            justify="left",
        ).pack(anchor="w", pady=(8, 0))
        right = ttk.Frame(box)
        right.pack(side="left", fill="both", expand=True, padx=(20, 0))
        ttk.Label(right, text="Sheets (Ctrl or Shift: several)").pack(anchor="w")
        holder = ttk.Frame(right)
        holder.pack(fill="both", expand=True)
        listbox = tk.Listbox(
            holder,
            selectmode="extended",
            exportselection=False,
            height=max(5, min(len(self._sheet_names), 8)),
            background="#ffffff",
            foreground="#111827",
            selectbackground="#2563eb",
            selectforeground="#ffffff",
            activestyle="none",
            highlightthickness=0,
        )
        scroll = ttk.Scrollbar(holder, orient="vertical", command=listbox.yview)
        listbox.configure(yscrollcommand=scroll.set)
        listbox.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        for name in self._sheet_names:
            listbox.insert("end", name)
        listbox.selection_set(0, "end")
        self._sheet_list = listbox
        self._mode_changed()

    def _mode_changed(self) -> None:
        """Enable the sheet list or the sheet choice for the selected mode."""
        one = self.mode_var.get() == "file"
        self.sheet_box.configure(state="readonly" if one else "disabled")
        if self._sheet_list is not None:
            self._sheet_list.configure(state="disabled" if one else "normal")

    def _ticked_sheets(self) -> tuple[str, ...]:
        """The sheets selected in the list, in file order."""
        if self._sheet_list is None:
            return ()
        chosen = self._sheet_list.curselection()  # type: ignore[no-untyped-call]
        return tuple(self._sheet_names[i] for i in chosen)

    # --- helpers -----------------------------------------------------------

    def _stem(self) -> str:
        """Dataset name suggested by the oldest file."""
        return dataset_name_for(self.versions[0].path) if self.versions else ""

    def _selected(self) -> int | None:
        """Index of the selected row."""
        selection = self.tree.selection()
        return int(selection[0]) if selection else None

    def _fill(self, select: int | None = None) -> None:
        """Show the versions in the list."""
        self.tree.delete(*self.tree.get_children())
        for index, version in enumerate(self.versions):
            self.tree.insert(
                "",
                "end",
                iid=str(index),
                values=(
                    index + 1,
                    version.modified.strftime("%Y-%m-%d %H:%M"),
                    version.path.name,
                    version.label,
                ),
            )
        if select is not None and 0 <= select < len(self.versions):
            self.tree.selection_set(str(select))

    def _show_label(self) -> None:
        """Show the label of the selected row in the entry."""
        index = self._selected()
        self.label_var.set("" if index is None else self.versions[index].label)

    def _set_label(self) -> None:
        """Store the typed label for the selected row."""
        index = self._selected()
        if index is None:
            return
        self.versions[index] = with_label(self.versions[index], self.label_var.get())
        self.tree.set(str(index), "label", self.versions[index].label)

    def _add_files(self) -> None:
        """Add more workbooks and keep the date order."""
        chosen = filedialog.askopenfilenames(
            parent=self.window,
            title="Add workbooks",
            filetypes=WORKBOOKS,
            initialdir=str(self._initial_dir) if self._initial_dir else None,
        )
        known = {v.path for v in self.versions}
        new = [Path(p) for p in chosen if Path(p) not in known]
        if new:
            self.versions = sort_by_date(self.versions + plan_versions(new))
            self._fill()

    def _move(self, step: int) -> None:
        """Move the selected row up or down."""
        index = self._selected()
        if index is None:
            return
        target = index + step
        if 0 <= target < len(self.versions):
            self.versions[index], self.versions[target] = (
                self.versions[target],
                self.versions[index],
            )
            self._fill(select=target)

    def _sort(self) -> None:
        """Order the rows by date again."""
        self.versions = sort_by_date(self.versions)
        self._fill()

    def _remove(self) -> None:
        """Remove the selected row."""
        index = self._selected()
        if index is not None:
            del self.versions[index]
            self._fill(select=min(index, len(self.versions) - 1))

    def _accept(self) -> None:
        """Close the dialog with the chosen versions."""
        if not self.versions:
            raise InputError("Add at least one file.")
        dataset = self._dataset()
        if not dataset:
            raise InputError("Give the dataset a name.")
        mode = self.mode_var.get() if len(self._sheet_names) > 1 else "file"
        sheets: tuple[str, ...] = ()
        if mode == "file":
            chosen = self.sheet_var.get()
            sheets = () if chosen == AS_BEFORE or not chosen else (chosen,)
        else:
            sheets = self._ticked_sheets()
            if not sheets:
                raise InputError("Tick at least one sheet.")
            if mode == "sheets" and len(self.versions) != 1:
                raise InputError(
                    "The sheets can be versions only for one workbook. Remove the other "
                    "files from the list, or choose another way."
                )
        self.result = AddRequest(
            tuple(self.versions), dataset, bool(self.review_var.get()), mode, sheets
        )
        self.window.destroy()


class SheetChoiceDialog:
    """Choose sheets of a workbook that become tables of their own."""

    def __init__(self, parent: tk.Misc, workbook: str, sheets: Sequence[str], prefix: str) -> None:
        """Build and show the dialog; returns when it is closed.

        Args:
            parent: Window the dialog belongs to.
            workbook: Workbook name, for the title.
            sheets: The sheets that can still be chosen.
            prefix: Suggested dataset name; each dataset is ``<prefix> / <sheet>``.
        """
        self.result: tuple[str, tuple[str, ...]] | None = None
        self._sheets = list(sheets)
        win = tk.Toplevel(parent)
        self.window = win
        win.title("Track another sheet")
        fit(win, 520, 420)
        win.minsize(420, 320)
        body = ttk.Frame(win, padding=14)
        body.pack(fill="both", expand=True)
        buttons = ttk.Frame(body)
        buttons.pack(side="bottom", fill="x", pady=(12, 0))
        ttk.Button(buttons, text="Cancel", command=win.destroy).pack(side="right")
        ttk.Button(
            buttons, text="Track the sheets", style="Accent.TButton", command=guarded(self._accept)
        ).pack(side="right", padx=6)
        ttk.Label(body, text=f"Sheets of {workbook}", style="Bold.TLabel").pack(anchor="w")
        ttk.Label(
            body,
            text="Each chosen sheet becomes a table (dataset) of its own: you check its "
            "columns, its first version is stored, and the workbook is followed for it.",
            style="Muted.TLabel",
            wraplength=480,
            justify="left",
        ).pack(anchor="w", pady=(2, 8))
        row = ttk.Frame(body)
        row.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Label(row, text="Dataset name").pack(side="left")
        self.prefix_var = tk.StringVar(value=prefix)
        ttk.Entry(row, textvariable=self.prefix_var, width=26).pack(side="left", padx=8)
        ttk.Label(row, text="/ sheet", style="Muted.TLabel").pack(side="left")
        self.listbox = tk.Listbox(
            body,
            selectmode="extended",
            exportselection=False,
            background="#ffffff",
            foreground="#111827",
            selectbackground="#2563eb",
            selectforeground="#ffffff",
            activestyle="none",
            highlightthickness=0,
        )
        self.listbox.pack(fill="both", expand=True)
        for name in self._sheets:
            self.listbox.insert("end", name)
        self.listbox.selection_set(0, "end")
        win.bind("<Escape>", lambda _e: win.destroy())
        _modal(win, parent)

    def _accept(self) -> None:
        """Close the dialog with the chosen sheets."""
        chosen = self.listbox.curselection()  # type: ignore[no-untyped-call]
        if not chosen:
            raise InputError("Choose at least one sheet.")
        prefix = self.prefix_var.get().strip()
        if not prefix:
            raise InputError("Give the dataset a name.")
        self.result = (prefix, tuple(self._sheets[i] for i in chosen))
        self.window.destroy()


class ProjectChoiceDialog:
    """Choose one of the projects the catalog knows, or ask to browse for another file."""

    def __init__(self, parent: tk.Misc, projects: Sequence[tuple[Path, str]]) -> None:
        """Build and show the dialog; returns when it is closed.

        Args:
            parent: Window the dialog belongs to.
            projects: Listed projects as ``(path, description)``, most recent first.
        """
        self.chosen: Path | None = None
        self.browse = False
        self._paths = [path for path, _ in projects]
        win = tk.Toplevel(parent)
        self.window = win
        win.title("Open project")
        fit(win, 640, 420)
        win.minsize(480, 300)
        body = ttk.Frame(win, padding=14)
        body.pack(fill="both", expand=True)
        buttons = ttk.Frame(body)
        buttons.pack(side="bottom", fill="x", pady=(12, 0))
        ttk.Button(buttons, text="Cancel", command=win.destroy).pack(side="right")
        ttk.Button(
            buttons, text="Open", style="Accent.TButton", command=guarded(self._accept)
        ).pack(side="right", padx=6)
        ttk.Button(buttons, text="Browse…", command=self._browse).pack(side="left")
        ttk.Label(body, text="Projects in the catalog", style="Bold.TLabel").pack(anchor="w")
        ttk.Label(
            body,
            text="The catalog remembers where your projects are. Use Browse… for a project "
            "file that is not listed.",
            style="Muted.TLabel",
            wraplength=600,
            justify="left",
        ).pack(anchor="w", pady=(2, 8))
        self.listbox = tk.Listbox(
            body,
            selectmode="browse",
            exportselection=False,
            background="#ffffff",
            foreground="#111827",
            selectbackground="#2563eb",
            selectforeground="#ffffff",
            activestyle="none",
            highlightthickness=0,
        )
        self.listbox.pack(fill="both", expand=True)
        for _path, text in projects:
            self.listbox.insert("end", text)
        self.listbox.selection_set(0)
        self.listbox.bind("<Double-Button-1>", lambda _e: guarded(self._accept)())
        win.bind("<Return>", lambda _e: guarded(self._accept)())
        win.bind("<Escape>", lambda _e: win.destroy())
        self.listbox.focus_set()
        _modal(win, parent)

    def _accept(self) -> None:
        """Close the dialog with the selected project."""
        chosen = self.listbox.curselection()  # type: ignore[no-untyped-call]
        if not chosen:
            raise InputError("Choose a project, or use Browse….")
        self.chosen = self._paths[chosen[0]]
        self.window.destroy()

    def _browse(self) -> None:
        """Close the dialog; the caller shows the file dialog."""
        self.browse = True
        self.window.destroy()
