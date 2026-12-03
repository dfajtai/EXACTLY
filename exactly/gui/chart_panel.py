"""The time chart: one curve per key for a chosen column over the versions."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable, Sequence
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from exactly.domain.filters import Filter
from exactly.errors import ExactlyError
from exactly.gui import chart
from exactly.gui.common import TITLE, guarded
from exactly.gui.filter_bar import FilterBar
from exactly.gui.filter_dialog import Choices
from exactly.gui.tasks import run_blocking
from exactly.services.series import SeriesData

_TOP = 10


class ChartPanel:
    """Choose a column and the keys to follow, and see them over time."""

    def __init__(
        self,
        parent: tk.Misc,
        dataset: str,
        columns: list[str],
        load: Callable[[str, Filter | None], SeriesData],
        filter_columns: Sequence[str],
        choices: Choices,
    ) -> None:
        """Build the chart (the caller places ``frame``).

        Args:
            parent: Window the chart belongs to.
            dataset: Dataset name, for the title.
            columns: The numeric columns that can be charted.
            load: Reads the series of a column, keeping only the keys that match
                the row filter if one is given (slow; called on a helper thread).
            filter_columns: Column names the row filter can use.
            choices: Gives the values of a column for the filter's pick lists.
        """
        self._load = load
        self.where: Filter | None = None
        self._parent = parent
        self.data: SeriesData | None = None
        self._chosen: set[str] = set()
        self._shown: list[str] = []
        self._scene: chart.Scene | None = None
        self._redraw_job: str | None = None

        win = ttk.Frame(parent)
        self.frame = win

        buttons = ttk.Frame(win, padding=(14, 6, 14, 10))
        buttons.pack(side="bottom", fill="x")
        ttk.Button(buttons, text="Save as SVG…", command=guarded(self.save_svg)).pack(side="left")
        ttk.Button(buttons, text="Save data as CSV…", command=guarded(self.save_csv)).pack(
            side="left", padx=6
        )
        self.info = tk.StringVar(value="")
        ttk.Label(buttons, textvariable=self.info, style="Muted.TLabel").pack(side="left", padx=12)

        # left: the keys, with the whole height of the window
        side = ttk.Frame(win, padding=(14, 12, 6, 0), width=290)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        ttk.Label(side, text="Keys", style="Bold.TLabel").pack(anchor="w")
        self.search_var = tk.StringVar()
        search = ttk.Entry(side, textvariable=self.search_var)
        search.pack(fill="x", pady=(2, 4))
        search.bind("<KeyRelease>", lambda _e: self._fill_keys())
        quick = ttk.Frame(side)
        quick.pack(fill="x")
        for number, (text, action) in enumerate(
            (
                ("Biggest changes", self._pick_movers),
                ("Changed", self._pick_changed),
                ("All shown", self._pick_all),
                ("None", self._pick_none),
            )
        ):
            ttk.Button(quick, text=text, command=guarded(action)).grid(
                row=number // 2, column=number % 2, sticky="ew", padx=(0, 4), pady=(0, 4)
            )
        quick.columnconfigure((0, 1), weight=1)
        self.key_count = tk.StringVar(value="")
        ttk.Label(side, textvariable=self.key_count, style="Muted.TLabel").pack(
            side="bottom", anchor="w", pady=(2, 8)
        )
        list_frame = ttk.Frame(side)
        list_frame.pack(fill="both", expand=True, pady=(0, 2))
        self.keys = tk.Listbox(
            list_frame,
            selectmode="extended",
            exportselection=False,
            background="#ffffff",
            foreground="#111827",
            selectbackground="#2563eb",
            selectforeground="#ffffff",
            activestyle="none",
            highlightthickness=0,
        )
        scroll = ttk.Scrollbar(list_frame, orient="vertical", command=self.keys.yview)
        self.keys.configure(yscrollcommand=scroll.set)
        self.keys.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.keys.bind("<<ListboxSelect>>", lambda _e: self._selection_changed())

        # right: the settings in a compact strip above the chart
        main = ttk.Frame(win)
        main.pack(side="left", fill="both", expand=True)
        controls = ttk.Frame(main, padding=(6, 12, 14, 4))
        controls.pack(fill="x")
        controls.columnconfigure(3, weight=1)
        ttk.Label(controls, text="Variable", style="Bold.TLabel").grid(row=0, column=0, sticky="w")
        self.column_var = tk.StringVar(value=columns[0])
        box = ttk.Combobox(
            controls, textvariable=self.column_var, values=columns, state="readonly", width=24
        )
        box.grid(row=0, column=1, sticky="w", padx=(8, 24), pady=2)
        box.bind("<<ComboboxSelected>>", lambda _e: guarded(self._reload)())
        ttk.Label(controls, text="Time axis", style="Bold.TLabel").grid(row=0, column=2, sticky="w")
        self.x_var = tk.StringVar(value=chart.BY_DATE)
        self._radios(
            controls,
            0,
            (("By file date", chart.BY_DATE), ("By version", chart.BY_VERSION)),
            self.x_var,
        )
        ttk.Label(controls, text="Curves", style="Bold.TLabel").grid(row=1, column=0, sticky="w")
        self.mode_var = tk.StringVar(value=chart.PER_KEY)
        modes = ttk.Frame(controls)
        modes.grid(row=1, column=1, sticky="w", padx=(8, 24), pady=2)
        for text, value in (
            ("One per key", chart.PER_KEY),
            ("Average", chart.AVERAGE),
            ("Sum", chart.TOTAL),
        ):
            ttk.Radiobutton(
                modes, text=text, value=value, variable=self.mode_var, command=self._redraw
            ).pack(side="left", padx=(0, 10))
        ttk.Label(controls, text="Rows", style="Bold.TLabel").grid(row=1, column=2, sticky="w")
        self.bar = FilterBar(
            controls, lambda: filter_columns, choices, self._refilter, compact=True
        )
        self.bar.frame.grid(row=1, column=3, sticky="ew", padx=(8, 0), pady=2)

        self.canvas = tk.Canvas(main, background="#ffffff", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, padx=(6, 14), pady=(4, 12))
        self.canvas.bind("<Configure>", lambda _e: self._later())
        self.canvas.bind("<Motion>", self._hover)
        self.canvas.bind("<Leave>", lambda _e: self._describe())

        guarded(self._reload)()

    def _radios(
        self,
        parent: ttk.Frame,
        row: int,
        items: tuple[tuple[str, str], ...],
        variable: tk.StringVar,
    ) -> None:
        """A row of radio buttons in the settings strip (after the "Time axis" label)."""
        holder = ttk.Frame(parent)
        holder.grid(row=row, column=3, sticky="w", padx=(8, 0), pady=2)
        for text, value in items:
            ttk.Radiobutton(
                holder, text=text, value=value, variable=variable, command=self._redraw
            ).pack(side="left", padx=(0, 10))

    # --- data --------------------------------------------------------------

    def _reload(self) -> None:
        """Read the chosen column over all versions and pick the keys to start with."""
        column = self.column_var.get()
        self.data = run_blocking(
            self._parent,
            f"Reading {column} of every version",
            lambda _p: self._load(column, self.where),
        )
        self._chosen = set(chart.movers(self.data, _TOP)) or {
            s.key for s in self.data.series[:_TOP]
        }
        self.search_var.set("")
        self._fill_keys()
        self._redraw()

    def _refilter(self, where: Filter | None) -> None:
        """Read the data again for a new row filter; keep the old one if that fails."""
        before = self.where
        self.where = where
        try:
            self._reload()
        except ExactlyError as exc:
            self.where = before
            self.bar.set(before)
            messagebox.showerror(TITLE, str(exc), parent=self.frame)

    def _fill_keys(self) -> None:
        """List the keys that match the search; keep the chosen ones selected."""
        data = self.data
        if data is None:
            return
        needle = self.search_var.get().strip().lower()
        names = {s.key: s.name for s in data.series}
        self._shown = [s.key for s in data.series if not needle or needle in s.name.lower()]
        self.keys.delete(0, "end")
        for key in self._shown:
            self.keys.insert("end", names[key])
        for index, key in enumerate(self._shown):
            if key in self._chosen:
                self.keys.selection_set(index)

    def _selection_changed(self) -> None:
        """Take the listbox selection as the chosen keys (of those shown)."""
        picked = {self._shown[i] for i in self.keys.curselection()}  # type: ignore[no-untyped-call]
        self._chosen = (self._chosen - set(self._shown)) | picked
        self._redraw()

    def _pick(self, keys: list[str]) -> None:
        """Choose exactly these keys."""
        self._chosen = set(keys)
        self._fill_keys()
        self._redraw()

    def _pick_movers(self) -> None:
        """Choose the keys whose value moved most."""
        if self.data is not None:
            self._pick(chart.movers(self.data, _TOP))

    def _pick_changed(self) -> None:
        """Choose every key whose value changed at least once."""
        if self.data is not None:
            self._pick(chart.changed_keys(self.data))

    def _pick_all(self) -> None:
        """Choose every key in the list."""
        self._pick(list(self._shown))

    def _pick_none(self) -> None:
        """Choose nothing."""
        self._pick([])

    # --- drawing -----------------------------------------------------------

    def _lines(self) -> list[chart.Line]:
        """The curves for the current choices."""
        if self.data is None:
            return []
        return chart.make_lines(self.data, sorted(self._chosen), self.mode_var.get())

    def _later(self) -> None:
        """Redraw shortly after the window was resized (not on every pixel)."""
        if self._redraw_job is not None:
            self.canvas.after_cancel(self._redraw_job)
        self._redraw_job = self.canvas.after(80, self._redraw)

    def _redraw(self) -> None:
        """Draw the chart."""
        self._redraw_job = None
        canvas = self.canvas
        canvas.delete("all")
        data = self.data
        if data is None:
            return
        self.key_count.set(
            f"{len(self._chosen)} chosen  ·  {len(self._shown)} of {len(data.series)} keys shown"
        )
        width, height = max(canvas.winfo_width(), 320), max(canvas.winfo_height(), 240)
        lines = self._lines()
        scene = chart.build_scene(
            data, lines, self.x_var.get(), width, height, len(lines) <= chart.LEGEND_LIMIT
        )
        self._scene = scene
        left, top, right, bottom = scene.plot
        for y, text in scene.y_ticks:
            canvas.create_line(left, y, right, y, fill="#e5e7eb")
            canvas.create_text(left - 6, y, text=text, anchor="e", fill="#374151")
        for x, text in scene.x_ticks:
            canvas.create_line(x, bottom, x, bottom + 4, fill="#9ca3af")
            canvas.create_text(x, bottom + 16, text=text, anchor="n", fill="#374151")
        canvas.create_rectangle(left, top, right, bottom, outline="#9ca3af")
        canvas.create_text(
            8,
            4,
            text=scene.y_label,
            anchor="nw",
            fill="#111827",
            font=("TkDefaultFont", 10, "bold"),
        )
        for line in scene.lines:
            for segment in line.segments:
                if len(segment) > 1:
                    flat = [c for point in segment for c in point]
                    canvas.create_line(*flat, fill=line.colour, width=2)
            for x, y, _index, _value in line.points:
                canvas.create_oval(
                    x - 3, y - 3, x + 3, y + 3, fill=line.colour, outline=line.colour
                )
        for number, (name, colour) in enumerate(scene.legend):
            y = top + 8 + number * 16
            canvas.create_rectangle(
                scene.legend_x, y - 4, scene.legend_x + 12, y + 4, fill=colour, outline=colour
            )
            canvas.create_text(scene.legend_x + 18, y, text=name, anchor="w", fill="#374151")
        self._describe()

    def _describe(self) -> None:
        """Say what is shown (when the mouse is not over a point)."""
        data = self.data
        if data is None:
            return
        shown = len(self._lines())
        note = f" (only the first {chart.MAX_LINES} are drawn)" if shown > chart.MAX_LINES else ""
        self.info.set(
            f"{shown} curve(s) of {len(data.series)} keys over {len(data.versions)} versions{note}"
        )

    def _hover(self, event: tk.Event) -> None:  # type: ignore[type-arg]
        """Show the value of the point nearest to the mouse."""
        scene, data = self._scene, self.data
        if scene is None or data is None:
            return
        best: tuple[float, str] | None = None
        for line in scene.lines:
            for x, y, index, value in line.points:
                distance = (x - event.x) ** 2 + (y - event.y) ** 2
                if distance <= 144 and (best is None or distance < best[0]):
                    version = data.versions[index]
                    text = version.label or version.when.strftime("%Y-%m-%d")
                    best = (distance, f"{line.label}  ·  {text}  ·  {chart.format_number(value)}")
        if best is not None:
            self.info.set(best[1])
        else:
            self._describe()

    # --- saving ------------------------------------------------------------

    def save_svg(self) -> None:
        """Save the chart as an SVG picture."""
        if self.data is None:
            return
        chosen = filedialog.asksaveasfilename(
            parent=self.frame,
            title="Save chart",
            defaultextension=".svg",
            initialfile=f"{self.data.dataset}-{self.data.column}.svg",
            filetypes=[("SVG picture", "*.svg")],
        )
        if chosen:
            lines = self._lines()
            scene = chart.build_scene(
                self.data, lines, self.x_var.get(), 1000, 600, len(lines) <= chart.LEGEND_LIMIT
            )
            Path(chosen).write_text(chart.to_svg(scene), encoding="utf-8")

    def save_csv(self) -> None:
        """Save the values of the shown curves as a CSV file."""
        if self.data is None:
            return
        chosen = filedialog.asksaveasfilename(
            parent=self.frame,
            title="Save data",
            defaultextension=".csv",
            initialfile=f"{self.data.dataset}-{self.data.column}.csv",
            filetypes=[("CSV", "*.csv")],
        )
        if chosen:
            with open(chosen, "w", encoding="utf-8-sig", newline="") as handle:
                handle.write(chart.to_csv(self.data, self._lines()))
