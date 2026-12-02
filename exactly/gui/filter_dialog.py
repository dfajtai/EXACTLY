"""A window to build a row filter: conditions on columns, joined with AND / OR.

No query language: every condition is one row with a column, a test and its
value(s). "is one of" opens a pick list with check marks, "in range" takes a
minimum and a maximum. Rows are joined one after another (AND binds tighter
than OR), each condition can be negated and so can the whole filter.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Sequence
from tkinter import messagebox, ttk
from typing import Callable as TypingCallable

from exactly.domain.filters import Condition, Filter, Join, Op
from exactly.gui.common import TITLE, fit
from exactly.services.search import ColumnValues

# Evaluated at runtime, so the typing form is required on Python 3.8.
Choices = TypingCallable[[str], ColumnValues]

OPERATORS = (
    (Op.EQUALS, "equals ="),
    (Op.GREATER, "greater than >"),
    (Op.GREATER_EQUAL, "greater or equal >="),
    (Op.LESS, "less than <"),
    (Op.LESS_EQUAL, "less or equal <="),
    (Op.IN, "is one of (list)"),
    (Op.RANGE, "in range (min, max)"),
    (Op.CONTAINS, "contains text"),
    (Op.EMPTY, "is empty"),
)
_OP_LABEL = dict(OPERATORS)
_OP_BY_LABEL = {label: op for op, label in OPERATORS}
_CHECKED = "☑"
_UNCHECKED = "☐"
_EMPTY_TEXT = "(empty)"


def edit_filter(
    parent: tk.Misc,
    columns: Sequence[str],
    choices: Choices,
    current: Filter | None,
) -> tuple[bool, Filter | None]:
    """Show the filter window and wait for it to be closed.

    Args:
        parent: Window the dialog belongs to.
        columns: Column names the conditions can use.
        choices: Gives the values of a column for the pick list (may be slow).
        current: The filter to start from, if any.

    Returns:
        ``(True, filter)`` after OK, where the filter is ``None`` if no
        condition was left, or ``(False, None)`` if the dialog was cancelled.
    """
    dialog = FilterDialog(parent, list(columns), choices, current)
    return dialog.accepted, dialog.result


class FilterDialog:
    """The modal window that edits a filter."""

    def __init__(
        self, parent: tk.Misc, columns: list[str], choices: Choices, current: Filter | None
    ) -> None:
        """Build the window and run it until it is closed."""
        self.columns = columns
        self.choices = choices
        self.accepted = False
        self.result: Filter | None = None
        self._cache: dict[str, ColumnValues] = {}
        self._rows: list[_Row] = []

        win = tk.Toplevel(parent)
        self.window = win
        win.title(f"{TITLE}: filter rows")
        fit(win, 900, 420)
        win.minsize(720, 300)
        body = ttk.Frame(win, padding=14)
        body.pack(fill="both", expand=True)

        buttons = ttk.Frame(body)
        buttons.pack(side="bottom", fill="x", pady=(12, 0))
        ttk.Button(buttons, text="OK", command=self._ok).pack(side="right")
        ttk.Button(buttons, text="Cancel", command=win.destroy).pack(side="right", padx=6)
        ttk.Button(buttons, text="Clear all", command=self._clear).pack(side="left")

        self.negate_var = tk.BooleanVar(value=bool(current and current.negate))
        ttk.Checkbutton(
            body,
            text="NOT: turn the result of the whole filter around",
            variable=self.negate_var,
            command=self._preview,
        ).pack(side="bottom", anchor="w", pady=(10, 0))
        self.preview_var = tk.StringVar()
        ttk.Label(body, textvariable=self.preview_var, style="Muted.TLabel", wraplength=840).pack(
            side="bottom", anchor="w", pady=(8, 0)
        )

        ttk.Label(
            body,
            text="Rows are kept when the conditions hold. AND is applied before OR.",
            style="Muted.TLabel",
        ).pack(anchor="w", pady=(0, 8))
        self.rows_frame = ttk.Frame(body)
        self.rows_frame.pack(fill="x")
        self.rows_frame.columnconfigure(4, weight=1)
        ttk.Button(body, text="+ Add condition", command=self._add).pack(anchor="w", pady=(8, 0))

        if current and not current.is_empty:
            for index, condition in enumerate(current.conditions):
                join = current.joins[index - 1] if index else Join.AND
                self._add(condition, join)
        else:
            self._add()
        self._preview()
        win.bind("<Escape>", lambda _e: win.destroy())
        win.transient(parent.winfo_toplevel())
        win.grab_set()
        win.wait_window()

    # --- rows --------------------------------------------------------------

    def values_of(self, column: str) -> ColumnValues:
        """The values of a column (asked once, then remembered)."""
        if column not in self._cache:
            self._cache[column] = self.choices(column)
        return self._cache[column]

    def _add(self, condition: Condition | None = None, join: Join = Join.AND) -> None:
        """Add a condition row (an empty one when no condition is given)."""
        row = _Row(self, condition, join)
        self._rows.append(row)
        self._layout()
        self._preview()

    def remove(self, row: _Row) -> None:
        """Take a row away; the window always keeps at least one."""
        if len(self._rows) == 1:
            self._clear()
            return
        self._rows.remove(row)
        row.destroy()
        self._layout()
        self._preview()

    def _clear(self) -> None:
        """Remove every condition and start with one empty row."""
        for row in self._rows:
            row.destroy()
        self._rows = []
        self.negate_var.set(False)
        self._add()

    def _layout(self) -> None:
        """Place the rows one below the other."""
        for number, row in enumerate(self._rows):
            row.place(number)

    def _build(self, strict: bool) -> Filter:
        """The filter described by the rows.

        Args:
            strict: Complain about a half-filled row instead of skipping it.
        """
        conditions: list[Condition] = []
        joins: list[Join] = []
        for row in self._rows:
            condition = row.condition(strict)
            if condition is None:
                continue
            if conditions:
                joins.append(row.join())
            conditions.append(condition)
        return Filter(tuple(conditions), tuple(joins), self.negate_var.get() and bool(conditions))

    def _preview(self) -> None:
        """Show the filter as one line of text."""
        self.preview_var.set("Filter: " + self._build(False).describe())

    def _ok(self) -> None:
        """Accept the filter if every row is complete."""
        try:
            flt = self._build(True)
        except ValueError as exc:
            messagebox.showwarning(TITLE, str(exc), parent=self.window)
            return
        self.result = None if flt.is_empty else flt
        self.accepted = True
        self.window.destroy()


class _Row:
    """One condition: join, NOT, column, test and value widgets."""

    def __init__(self, owner: FilterDialog, condition: Condition | None, join: Join) -> None:
        self.owner = owner
        parent = owner.rows_frame
        self.picked: set[str | None] = set(condition.values) if condition else set()
        self.join_var = tk.StringVar(value=join.value.upper())
        self.not_var = tk.BooleanVar(value=bool(condition and condition.negate))
        self.column_var = tk.StringVar(value=condition.column if condition else "")
        op = condition.op if condition else Op.EQUALS
        self.op_var = tk.StringVar(value=_OP_LABEL[op])
        values = condition.values if condition else ()
        self.text_var = tk.StringVar(
            value=(values[0] or "") if values and op is not Op.IN and op is not Op.RANGE else ""
        )
        low, high = (tuple(values) + ("", ""))[:2] if op is Op.RANGE else ("", "")
        self.low_var = tk.StringVar(value=low or "")
        self.high_var = tk.StringVar(value=high or "")

        self.where = ttk.Label(parent, text="Where", width=6)
        self.join_box = ttk.Combobox(
            parent, textvariable=self.join_var, values=("AND", "OR"), state="readonly", width=5
        )
        self.not_box = ttk.Checkbutton(
            parent, text="NOT", variable=self.not_var, command=owner._preview
        )
        self.column_box = ttk.Combobox(
            parent, textvariable=self.column_var, values=owner.columns, state="readonly", width=20
        )
        self.op_box = ttk.Combobox(
            parent,
            textvariable=self.op_var,
            values=[label for _op, label in OPERATORS],
            state="readonly",
            width=20,
        )
        self.value_frame = ttk.Frame(parent)
        self.remove_button = ttk.Button(
            parent, text="✕", width=3, command=lambda: owner.remove(self)
        )
        self.column_box.bind("<<ComboboxSelected>>", lambda _e: self._column_changed())
        self.op_box.bind("<<ComboboxSelected>>", lambda _e: self._op_changed())
        self.join_box.bind("<<ComboboxSelected>>", lambda _e: owner._preview())
        for var in (self.text_var, self.low_var, self.high_var):
            var.trace_add("write", lambda *_a: owner._preview())
        self._values_widgets()

    # --- layout ------------------------------------------------------------

    def place(self, number: int) -> None:
        """Put the widgets on grid line ``number``."""
        pad = {"pady": 3, "padx": (0, 6)}
        if number == 0:
            self.join_box.grid_remove()
            self.where.grid(row=number, column=0, sticky="w", **pad)  # type: ignore[arg-type]
        else:
            self.where.grid_remove()
            self.join_box.grid(row=number, column=0, sticky="w", **pad)  # type: ignore[arg-type]
        self.not_box.grid(row=number, column=1, **pad)  # type: ignore[arg-type]
        self.column_box.grid(row=number, column=2, **pad)  # type: ignore[arg-type]
        self.op_box.grid(row=number, column=3, **pad)  # type: ignore[arg-type]
        self.value_frame.grid(row=number, column=4, sticky="ew", **pad)  # type: ignore[arg-type]
        self.remove_button.grid(row=number, column=5, pady=3)

    def destroy(self) -> None:
        """Remove the widgets."""
        for widget in (
            self.where,
            self.join_box,
            self.not_box,
            self.column_box,
            self.op_box,
            self.value_frame,
            self.remove_button,
        ):
            widget.destroy()

    # --- values ------------------------------------------------------------

    def _op(self) -> Op:
        """The chosen test."""
        return _OP_BY_LABEL[self.op_var.get()]

    def _values_widgets(self) -> None:
        """Show the entry fields that belong to the chosen test."""
        for child in self.value_frame.winfo_children():
            child.destroy()
        op = self._op()
        frame = self.value_frame
        if op is Op.IN:
            self.summary = tk.StringVar()
            ttk.Button(frame, text="Choose values…", command=self._choose).pack(side="left")
            ttk.Label(frame, textvariable=self.summary, style="Muted.TLabel").pack(
                side="left", padx=8
            )
            self._summarize()
        elif op is Op.RANGE:
            ttk.Label(frame, text="min").pack(side="left")
            ttk.Entry(frame, textvariable=self.low_var, width=12).pack(side="left", padx=(4, 10))
            ttk.Label(frame, text="max").pack(side="left")
            ttk.Entry(frame, textvariable=self.high_var, width=12).pack(side="left", padx=4)
            ttk.Label(
                frame, text="(both included, either may stay empty)", style="Muted.TLabel"
            ).pack(side="left", padx=6)
        elif op is not Op.EMPTY:
            ttk.Entry(frame, textvariable=self.text_var).pack(side="left", fill="x", expand=True)

    def _summarize(self) -> None:
        """Say how many values are chosen."""
        count = len(self.picked)
        self.summary.set("nothing chosen" if not count else f"{count} chosen")

    def _column_changed(self) -> None:
        """A new column makes the old pick list meaningless."""
        self.picked = set()
        if self._op() is Op.IN:
            self._summarize()
        self.owner._preview()

    def _op_changed(self) -> None:
        """Show the fields of the new test."""
        self._values_widgets()
        self.owner._preview()

    def _choose(self) -> None:
        """Open the pick list of the column's values."""
        column = self.column_var.get()
        if not column:
            messagebox.showinfo(TITLE, "Choose the column first.", parent=self.owner.window)
            return
        values = self.owner.values_of(column)
        chosen = pick_values(self.owner.window, column, values, self.picked)
        if chosen is not None:
            self.picked = chosen
            self._summarize()
            self.owner._preview()

    # --- result ------------------------------------------------------------

    def join(self) -> Join:
        """How this row is joined to the one before."""
        return Join.OR if self.join_var.get() == "OR" else Join.AND

    def condition(self, strict: bool) -> Condition | None:
        """The condition of this row.

        Args:
            strict: Raise ``ValueError`` for a half-filled row; otherwise such a
                row gives ``None``.
        """
        column = self.column_var.get()
        op = self._op()
        if not column:
            if strict:
                raise ValueError("Every condition needs a column. Choose one or remove the row.")
            return None
        values: tuple[str | None, ...]
        if op is Op.IN:
            values = tuple(sorted(self.picked, key=lambda v: (v is None, v or "")))
            problem = "Choose at least one value for the list."
        elif op is Op.RANGE:
            values = (self.low_var.get().strip(), self.high_var.get().strip())
            problem = "Give a minimum, a maximum, or both."
            if not any(values):
                values = ()
        elif op is Op.EMPTY:
            values, problem = (), ""
        else:
            text = self.text_var.get()
            values = (text,) if text.strip() else ()
            problem = "Type a value to compare with."
        if op is not Op.EMPTY and not values:
            if strict:
                raise ValueError(f"{column}: {problem}")
            return None
        return Condition(column, op, values, self.not_var.get())


def pick_values(
    parent: tk.Misc, column: str, values: ColumnValues, chosen: set[str | None]
) -> set[str | None] | None:
    """Let the user tick values of a column.

    Args:
        parent: Window the pick list belongs to.
        column: Column name, for the title.
        values: The values to offer, with their counts.
        chosen: The values that are ticked at the start.

    Returns:
        The ticked values, or ``None`` if the window was cancelled.
    """
    return _PickList(parent, column, values, chosen).result


class _PickList:
    """A modal pick list with check marks, a search box and quick buttons."""

    def __init__(
        self, parent: tk.Misc, column: str, values: ColumnValues, chosen: set[str | None]
    ) -> None:
        self.values = values
        self.ticked: set[int] = {
            index for index, value in enumerate(values.values) if value in chosen
        }
        # values that were chosen earlier but are not in the list stay chosen
        self._extra = {v for v in chosen if v not in set(values.values)}
        self.result: set[str | None] | None = None

        win = tk.Toplevel(parent)
        self.window = win
        win.title(f"{TITLE}: values of {column}")
        fit(win, 460, 560)
        win.minsize(360, 360)
        body = ttk.Frame(win, padding=12)
        body.pack(fill="both", expand=True)

        buttons = ttk.Frame(body)
        buttons.pack(side="bottom", fill="x", pady=(10, 0))
        ttk.Button(buttons, text="OK", command=self._ok).pack(side="right")
        ttk.Button(buttons, text="Cancel", command=win.destroy).pack(side="right", padx=6)
        self.count_var = tk.StringVar()
        ttk.Label(buttons, textvariable=self.count_var, style="Muted.TLabel").pack(side="left")

        self.search_var = tk.StringVar()
        search = ttk.Entry(body, textvariable=self.search_var)
        search.pack(fill="x")
        search.bind("<KeyRelease>", lambda _e: self._fill())
        quick = ttk.Frame(body)
        quick.pack(fill="x", pady=6)
        for text, action in (
            ("Tick shown", lambda: self._set_shown(True)),
            ("Untick shown", lambda: self._set_shown(False)),
            ("Invert shown", self._invert_shown),
        ):
            ttk.Button(quick, text=text, command=action).pack(side="left", padx=(0, 6))
        if values.truncated:
            ttk.Label(
                body,
                text="Only the most frequent values are listed.",
                style="Warning.TLabel",
            ).pack(side="bottom", anchor="w")

        frame = ttk.Frame(body)
        frame.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(
            frame, columns=("mark", "value", "count"), show="headings", selectmode="browse"
        )
        self.tree.heading("mark", text="")
        self.tree.heading("value", text="Value")
        self.tree.heading("count", text="Rows")
        self.tree.column("mark", width=34, anchor="center", stretch=False)
        self.tree.column("value", width=260, anchor="w")
        self.tree.column("count", width=70, anchor="e", stretch=False)
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<Button-1>", self._click)
        self.tree.bind("<space>", lambda _e: self._toggle_focus())
        self._shown: list[int] = []
        self._fill()
        search.focus_set()
        win.bind("<Escape>", lambda _e: win.destroy())
        win.transient(parent.winfo_toplevel())
        win.grab_set()
        win.wait_window()

    def _text(self, index: int) -> str:
        """How a value is shown."""
        value = self.values.values[index]
        return _EMPTY_TEXT if value is None else value

    def _fill(self) -> None:
        """List the values that match the search."""
        needle = self.search_var.get().strip().casefold()
        self.tree.delete(*self.tree.get_children())
        self._shown = [
            i
            for i in range(len(self.values.values))
            if not needle or needle in self._text(i).casefold()
        ]
        for index in self._shown:
            self.tree.insert(
                "",
                "end",
                iid=str(index),
                values=(self._mark(index), self._text(index), self.values.counts[index]),
            )
        self._count()

    def _mark(self, index: int) -> str:
        """The check mark of a value."""
        return _CHECKED if index in self.ticked else _UNCHECKED

    def _refresh(self, index: int) -> None:
        """Redraw the mark of one value."""
        if self.tree.exists(str(index)):
            self.tree.set(str(index), "mark", self._mark(index))
        self._count()

    def _count(self) -> None:
        """Say how many values are ticked."""
        total = len(self.ticked) + len(self._extra)
        self.count_var.set(f"{total} ticked, {len(self._shown)} shown")

    def _toggle(self, index: int) -> None:
        """Tick or untick one value."""
        self.ticked.symmetric_difference_update({index})
        self._refresh(index)

    def _click(self, event: tk.Event) -> None:  # type: ignore[type-arg]
        """Toggle the value under the mouse."""
        if self.tree.identify_region(event.x, event.y) != "cell":
            return
        item = self.tree.identify_row(event.y)
        if item:
            self.tree.focus(item)
            self.tree.selection_set(item)
            self._toggle(int(item))

    def _toggle_focus(self) -> None:
        """Toggle the focused value (space bar)."""
        item = self.tree.focus()
        if item:
            self._toggle(int(item))

    def _set_shown(self, on: bool) -> None:
        """Tick or untick every value that is shown."""
        for index in self._shown:
            (self.ticked.add if on else self.ticked.discard)(index)
            self._refresh(index)

    def _invert_shown(self) -> None:
        """Turn every shown value around."""
        for index in self._shown:
            self.ticked.symmetric_difference_update({index})
            self._refresh(index)

    def _ok(self) -> None:
        """Return the ticked values."""
        self.result = {self.values.values[i] for i in self.ticked} | self._extra
        self.window.destroy()
