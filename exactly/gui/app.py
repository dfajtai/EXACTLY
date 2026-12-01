"""The tkinter window. Only widgets and event wiring; the logic is in ``editor`` and ``project``."""

from __future__ import annotations

import logging
import tempfile
import tkinter as tk
import webbrowser
from collections.abc import Callable
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from exactly import display_version
from exactly.domain.definition import ColumnRole, ColumnType
from exactly.errors import ExactlyError, InputError
from exactly.gui.editor import DefinitionEditor
from exactly.gui.project import ProjectView
from exactly.infrastructure.reporting import format_value

logger = logging.getLogger(__name__)

TITLE = "EXACTLY"
_WORKBOOKS = [("Excel workbooks", "*.xlsx *.xlsm"), ("All files", "*.*")]
_DEFINITIONS = [("Definition files", "*.json"), ("All files", "*.*")]
_PROJECTS = [("EXACTLY projects", "*.exactly"), ("All files", "*.*")]


class App:
    """Main window with a definition editor tab and a project tab."""

    def __init__(self, root: tk.Tk) -> None:
        """Build the window.

        Args:
            root: The Tk root window.
        """
        self.root = root
        self.editor = DefinitionEditor()
        self.project = ProjectView()
        root.title(f"{TITLE} {display_version()}")
        root.geometry("1000x700")
        tabs = ttk.Notebook(root)
        tabs.pack(fill="both", expand=True)
        definition_tab = ttk.Frame(tabs, padding=8)
        project_tab = ttk.Frame(tabs, padding=8)
        tabs.add(definition_tab, text="Definition")
        tabs.add(project_tab, text="Project")
        self._build_definition_tab(definition_tab)
        self._build_project_tab(project_tab)

    # --- error handling ----------------------------------------------------

    def _guard(self, action: Callable[[], None]) -> Callable[[], None]:
        """Wrap an event handler so errors become a message box, never a crash."""

        def run() -> None:
            try:
                action()
            except ExactlyError as exc:
                logger.debug("Action failed", exc_info=True)
                messagebox.showerror(TITLE, str(exc))
            except Exception:  # last line of defense: keep the window alive
                logger.exception("Unexpected error in the GUI")
                messagebox.showerror(
                    TITLE,
                    "Unexpected error. This is a bug. Run with --log-file to capture details.",
                )

        return run

    # --- definition tab ----------------------------------------------------

    def _build_definition_tab(self, tab: ttk.Frame) -> None:
        """Create the widgets of the definition editor."""
        top = ttk.Frame(tab)
        top.pack(fill="x")
        ttk.Button(top, text="Open workbook…", command=self._guard(self.open_workbook)).pack(
            side="left"
        )
        ttk.Button(top, text="Load definition…", command=self._guard(self.load_definition)).pack(
            side="left", padx=4
        )
        self.file_label = ttk.Label(top, text="No workbook open")
        self.file_label.pack(side="left", padx=8)

        layout = ttk.Frame(tab)
        layout.pack(fill="x", pady=6)
        self.sheet_var = tk.StringVar()
        self.header_var = tk.StringVar()
        self.range_var = tk.StringVar()
        ttk.Label(layout, text="Sheet").pack(side="left")
        self.sheet_box = ttk.Combobox(
            layout, textvariable=self.sheet_var, state="readonly", width=24
        )
        self.sheet_box.pack(side="left", padx=4)
        ttk.Label(layout, text="Header row").pack(side="left")
        ttk.Entry(layout, textvariable=self.header_var, width=5).pack(side="left", padx=4)
        ttk.Label(layout, text="Range (A1:AB500)").pack(side="left")
        ttk.Entry(layout, textvariable=self.range_var, width=14).pack(side="left", padx=4)
        ttk.Button(layout, text="Reload", command=self._guard(self.reload_layout)).pack(side="left")

        ttk.Label(tab, text="Columns (select one to change its type and role)").pack(anchor="w")
        names = ("name", "type", "role", "reason", "samples")
        self.columns_tree = self._tree(tab, names, height=10)
        for name, width in zip(names, (200, 80, 80, 380, 220)):
            self.columns_tree.heading(name, text=name.capitalize())
            self.columns_tree.column(name, width=width, anchor="w")
        self.columns_tree.bind("<<TreeviewSelect>>", lambda _e: self._guard(self.select_column)())

        edit = ttk.Frame(tab)
        edit.pack(fill="x", pady=4)
        self.type_var = tk.StringVar()
        self.role_var = tk.StringVar()
        ttk.Label(edit, text="Type").pack(side="left")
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
            box.bind("<<ComboboxSelected>>", lambda _e: self._guard(self.change_column)())
        ttk.Label(
            edit,
            text="key: identifies a row · data: compared · ignore: stored, not compared · "
            "exclude: not stored",
        ).pack(side="left", padx=8)

        self.problem_label = ttk.Label(tab, text="", foreground="#a05000", wraplength=950)
        self.problem_label.pack(anchor="w")
        ttk.Label(tab, text="Preview").pack(anchor="w")
        self.preview_frame = ttk.Frame(tab)
        self.preview_frame.pack(fill="both", expand=True)
        self.preview_tree: ttk.Treeview | None = None

        bottom = ttk.Frame(tab)
        bottom.pack(fill="x", pady=6)
        ttk.Button(bottom, text="Save definition…", command=self._guard(self.save_definition)).pack(
            side="left"
        )
        ttk.Button(bottom, text="Take snapshot…", command=self._guard(self.take_snapshot)).pack(
            side="left", padx=4
        )

    def _tree(self, parent: tk.Misc, columns: tuple[str, ...], height: int) -> ttk.Treeview:
        """Create a tree with a vertical scroll bar."""
        frame = ttk.Frame(parent)
        frame.pack(fill="x" if height <= 10 else "both", expand=height > 10)
        tree = ttk.Treeview(frame, columns=columns, show="headings", height=height)
        scroll = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        return tree

    def open_workbook(self, path: Path | None = None) -> None:
        """Ask for a workbook (unless given) and show it."""
        if path is None:
            chosen = filedialog.askopenfilename(title="Open workbook", filetypes=_WORKBOOKS)
            if not chosen:
                return
            path = Path(chosen)
        self.editor.open_workbook(path)
        self.sheet_box.configure(values=self.editor.sheets)
        self.file_label.configure(text=str(path))
        self.refresh_definition()

    def load_definition(self) -> None:
        """Apply a definition file to the open workbook."""
        if self.editor.path is None:
            raise InputError("Open a workbook first.")
        chosen = filedialog.askopenfilename(title="Load definition", filetypes=_DEFINITIONS)
        if chosen:
            self.editor.load_definition_file(Path(chosen))
            self.refresh_definition()

    def reload_layout(self) -> None:
        """Read the table again with the sheet, header row and range typed in."""
        self.editor.set_layout(self.sheet_var.get(), self.header_var.get(), self.range_var.get())
        self.refresh_definition()

    def refresh_definition(self) -> None:
        """Show the editor's state in the widgets."""
        editor = self.editor
        self.sheet_var.set(editor.sheet or "")
        self.header_var.set("" if editor.header_row is None else str(editor.header_row))
        self.range_var.set(editor.range_text)
        self.columns_tree.delete(*self.columns_tree.get_children())
        for index, row in enumerate(editor.columns):
            self.columns_tree.insert(
                "",
                "end",
                iid=str(index),
                values=(row.name, row.type.value, row.role.value, row.reason, row.samples),
            )
        self._show_preview()
        problems = editor.problems()
        self.problem_label.configure(
            text=""
            if not problems
            else "Values that do not fit their type (kept as they are): "
            + "; ".join(f"{p.column} ({p.count})" for p in problems)
        )

    def _show_preview(self) -> None:
        """Rebuild the preview grid for the current table."""
        for child in self.preview_frame.winfo_children():
            child.destroy()
        columns, rows = self.editor.preview()
        if not columns:
            return
        ids = tuple(f"c{i}" for i in range(len(columns)))
        tree = ttk.Treeview(self.preview_frame, columns=ids, show="headings", height=8)
        horizontal = ttk.Scrollbar(self.preview_frame, orient="horizontal", command=tree.xview)
        tree.configure(xscrollcommand=horizontal.set)
        for ident, name in zip(ids, columns):
            tree.heading(ident, text=name)
            tree.column(ident, width=110, stretch=False)
        for row in rows:
            tree.insert("", "end", values=[format_value(v) for v in row])
        tree.pack(fill="both", expand=True)
        horizontal.pack(fill="x")
        self.preview_tree = tree

    def selected_column(self) -> int | None:
        """Index of the selected column row, if any."""
        selection = self.columns_tree.selection()
        return int(selection[0]) if selection else None

    def select_column(self) -> None:
        """Show type and role of the selected column in the drop-downs."""
        index = self.selected_column()
        if index is not None:
            row = self.editor.columns[index]
            self.type_var.set(row.type.value)
            self.role_var.set(row.role.value)

    def change_column(self) -> None:
        """Apply the drop-down choices to the selected column."""
        index = self.selected_column()
        if index is None:
            return
        self.editor.set_type(index, ColumnType(self.type_var.get()))
        self.editor.set_role(index, ColumnRole(self.role_var.get()))
        self.refresh_definition()
        self.columns_tree.selection_set(str(index))

    def save_definition(self) -> None:
        """Save the definition as a JSON file."""
        if self.editor.path is None:
            raise InputError("Open a workbook first.")
        chosen = filedialog.asksaveasfilename(
            title="Save definition",
            defaultextension=".json",
            initialfile=f"{self.editor.path.stem}.definition.json",
            filetypes=_DEFINITIONS,
        )
        if chosen:
            self.editor.save_definition_file(Path(chosen))
            messagebox.showinfo(TITLE, f"Saved {chosen}")

    def take_snapshot(self) -> None:
        """Store the open workbook as a snapshot of a project."""
        if self.editor.path is None:
            raise InputError("Open a workbook first.")
        chosen = filedialog.asksaveasfilename(
            title="Project file (an existing one is added to)",
            defaultextension=".exactly",
            filetypes=_PROJECTS,
            confirmoverwrite=False,
        )
        if not chosen:
            return
        label = simpledialog.askstring(TITLE, "Label for this snapshot (optional):")
        if label is None:
            return
        info = self.editor.take_snapshot(Path(chosen), label)
        messagebox.showinfo(
            TITLE, f"Stored snapshot #{info.seq} of '{info.dataset}' ({info.row_count} rows)."
        )

    # --- project tab -------------------------------------------------------

    def _build_project_tab(self, tab: ttk.Frame) -> None:
        """Create the widgets of the project view."""
        top = ttk.Frame(tab)
        top.pack(fill="x")
        ttk.Button(top, text="Open project…", command=self._guard(self.open_project)).pack(
            side="left"
        )
        self.project_label = ttk.Label(top, text="No project open")
        self.project_label.pack(side="left", padx=8)
        names = ("dataset", "seq", "taken", "source", "rows", "label")
        self.snapshot_tree = self._tree(tab, names, height=18)
        for name, width in zip(names, (160, 50, 160, 220, 70, 240)):
            self.snapshot_tree.heading(name, text=name.capitalize())
            self.snapshot_tree.column(name, width=width, anchor="w")
        self.snapshot_tree.configure(selectmode="extended")
        ttk.Label(
            tab,
            text="Select one snapshot to compare it with the previous one, "
            "or two snapshots of the same dataset.",
        ).pack(anchor="w", pady=4)
        bottom = ttk.Frame(tab)
        bottom.pack(fill="x")
        ttk.Button(bottom, text="Show report", command=self._guard(self.show_report)).pack(
            side="left"
        )
        ttk.Button(
            bottom, text="Export definition…", command=self._guard(self.export_definition)
        ).pack(side="left", padx=4)

    def open_project(self, path: Path | None = None) -> None:
        """Ask for a project file (unless given) and list its snapshots."""
        if path is None:
            chosen = filedialog.askopenfilename(title="Open project", filetypes=_PROJECTS)
            if not chosen:
                return
            path = Path(chosen)
        self.project.open_project(path)
        self.project_label.configure(text=str(path))
        self.snapshot_tree.delete(*self.snapshot_tree.get_children())
        for index, info in enumerate(self.project.snapshots()):
            self.snapshot_tree.insert(
                "",
                "end",
                iid=str(index),
                values=(
                    info.dataset,
                    info.seq,
                    info.taken_at,
                    info.source.name,
                    info.row_count,
                    info.label or "",
                ),
            )

    def _selected_snapshots(self) -> list[tuple[str, int]]:
        """The selected rows as ``(dataset, seq)`` pairs, in table order."""
        snapshots = self.project.snapshots()
        chosen = sorted(int(i) for i in self.snapshot_tree.selection())
        return [(snapshots[i].dataset, snapshots[i].seq) for i in chosen]

    def show_report(self) -> None:
        """Open the HTML report for the selection in the browser."""
        selected = self._selected_snapshots()
        if len(selected) == 1 and selected[0][1] > 1:
            selected = [(selected[0][0], selected[0][1] - 1), selected[0]]
        if len(selected) != 2 or selected[0][0] != selected[1][0]:
            raise InputError("Select one snapshot (not the first), or two of the same dataset.")
        (dataset, first), (_, second) = selected
        report = self.project.report_html(dataset, first, second)
        with tempfile.NamedTemporaryFile(
            "w", suffix=".html", prefix="exactly-", delete=False, encoding="utf-8"
        ) as handle:
            handle.write(report)
        webbrowser.open(Path(handle.name).as_uri())

    def export_definition(self) -> None:
        """Save the definition stored with the selected snapshot."""
        selected = self._selected_snapshots()
        if len(selected) != 1:
            raise InputError("Select exactly one snapshot.")
        chosen = filedialog.asksaveasfilename(
            title="Export definition", defaultextension=".json", filetypes=_DEFINITIONS
        )
        if chosen:
            self.project.export_definition(selected[0][0], selected[0][1], Path(chosen))
            messagebox.showinfo(TITLE, f"Saved {chosen}")


def run_gui(workbook: Path | None = None, project: Path | None = None) -> None:
    """Open the window and run until it is closed.

    Args:
        workbook: A workbook to open at start.
        project: A project to open at start.

    Raises:
        InputError: If no display is available.
    """
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        raise InputError(f"Cannot open a window: {exc}.") from exc
    app = App(root)
    if workbook is not None:
        app._guard(lambda: app.open_workbook(workbook))()
    if project is not None:
        app._guard(lambda: app.open_project(project))()
    root.mainloop()
