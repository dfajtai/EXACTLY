"""The main window: a project with its versions and what changed in each.

Only widgets and event wiring; the logic is in ``project``, ``workflow`` and
``editor``.
"""

from __future__ import annotations

import logging
import re
import shutil
import tempfile
import tkinter as tk
import webbrowser
from collections.abc import Callable, Sequence
from dataclasses import replace
from functools import partial
from pathlib import Path
from tkinter import filedialog, font, messagebox, simpledialog, ttk

from exactly import display_version
from exactly.domain.catalog import CatalogEntry
from exactly.domain.definition import TableDef
from exactly.domain.filters import Filter
from exactly.domain.models import SnapshotInfo
from exactly.errors import ExactlyError, InputError
from exactly.gui.about import AboutDialog
from exactly.gui.backup_dialog import BackupsDialog
from exactly.gui.catalog import ProjectIndex
from exactly.gui.catalog_panel import CatalogPanel
from exactly.gui.changes import ChangeModel, build_model
from exactly.gui.changes_page import ChangesActions, ChangesPage
from exactly.gui.chart_panel import ChartPanel
from exactly.gui.common import (
    STRIPE,
    TITLE,
    apply_icon,
    apply_style,
    guarded,
    local_text,
    set_error_reporter,
)
from exactly.gui.dialogs import (
    DEFINITIONS,
    WORKBOOKS,
    AddRequest,
    AddVersionsDialog,
    DefinitionDialog,
    ProjectChoiceDialog,
    SheetChoiceDialog,
)
from exactly.gui.editor import DefinitionEditor
from exactly.gui.help import FILTER_HELP, QUICK_START, show_text
from exactly.gui.lamp import ERROR, OK, WARN
from exactly.gui.log_panel import LogPanel
from exactly.gui.logbuffer import LogBuffer
from exactly.gui.project import ProjectView
from exactly.gui.search_panel import SearchPanel
from exactly.gui.settings_dialog import SettingsDialog
from exactly.gui.shell import Page, Sidebar, Steps
from exactly.gui.statusbar import StatusBar
from exactly.gui.tasks import Progress, run_blocking, set_activity_listener
from exactly.gui.workflow import (
    AddResult,
    Status,
    Version,
    add_versions,
    plan_sheet_versions,
    plan_versions,
    summarize,
)
from exactly.infrastructure.catalog import default_catalog_path
from exactly.infrastructure.reporting import format_text
from exactly.infrastructure.settings import load_settings, save_settings, settings_path
from exactly.services.project import (
    create_project,
    rename_snapshot,
    save_table_definition,
)
from exactly.services.project import purge_dataset as delete_dataset_versions
from exactly.services.search import ColumnValues, SearchResult, column_values, search_snapshot
from exactly.services.series import collect_series, numeric_columns
from exactly.services.sheets import FILE_MODE, SHEETS_MODE
from exactly.services.snapshot import snapshot_log

logger = logging.getLogger(__name__)

_POLL_MILLISECONDS = 5000
_LOG_POLL_MILLISECONDS = 400
PROJECT_PAGES = frozenset({"versions", "changes", "search", "chart"})
_PROJECTS = [("EXACTLY projects", "*.exactly"), ("All files", "*.*")]
_START = (
    "Welcome. A project is one file that keeps every version of your tables. "
    "Create a new project, or open one you have. You can also go straight to "
    "'Add versions…': the program asks where to save the project."
)
ALL_DATASETS = "All datasets"
SECTIONS = [
    ("catalog", "Catalog"),
    ("versions", "Versions"),
    ("changes", "Changes"),
    ("search", "Search"),
    ("chart", "Chart"),
    ("log", "Log"),
]
PAGES = [
    (
        "versions",
        "Versions",
        "Every saved copy of your workbook, oldest first. Select one and press 'Show changes'.",
    ),
    (
        "changes",
        "Changes",
        "What was added, removed or modified between two versions. Open a row to see before "
        "and after; use Filter... to narrow the rows.",
    ),
    (
        "search",
        "Search",
        "Find the rows of one version that match a filter, for example one department with "
        "a salary in a range. Save the result as CSV.",
    ),
    (
        "chart",
        "Chart",
        "One curve per key (for example per person) for a numeric column over the versions.",
    ),
    (
        "catalog",
        "Catalog",
        "Your projects, and the workbooks each one follows. Open a project to work in it, or "
        "check them all at once and store a new version for every workbook that changed.",
    ),
    (
        "log",
        "Log",
        "What the program did, step by step. Useful to find out why something went wrong.",
    ),
]


class App:
    """Main window."""

    def __init__(self, root: tk.Tk) -> None:
        """Build the window.

        Args:
            root: The Tk root window.
        """
        self.root = root
        self.project = ProjectView()
        self.settings = load_settings()
        self._rows: list[tuple[str, int]] = []
        self._pending: dict[tuple[str, str], TableDef] = {}
        root.title(f"{TITLE} {display_version()}")
        root.geometry("1180x720")
        root.minsize(900, 520)
        apply_style(root)
        apply_icon(root)
        self.log_buffer = LogBuffer()
        package_logger = logging.getLogger("exactly")
        package_logger.setLevel(
            logging.DEBUG
        )  # the log tab filters; console handlers have their own level
        package_logger.addHandler(self.log_buffer)
        root.bind("<Destroy>", lambda e: self._detach_log() if e.widget is root else None)
        self._seen: set[str] = set()
        self._status_mark = 0
        self._wanted: tuple[str, int, int] | None = None
        self._context: dict[str, tuple[object, ...]] = {}
        self.statusbar = StatusBar(root)
        self.statusbar.frame.pack(side="bottom", fill="x")
        self.saved_label = self.statusbar.saved_label
        set_activity_listener(self._activity)
        set_error_reporter(lambda message: self._say(f"Error: {message}", ERROR))
        frame = ttk.Frame(root)
        frame.pack(fill="both", expand=True)
        self.sidebar = Sidebar(frame, TITLE, SECTIONS, self.show_page)
        self.sidebar.frame.pack(side="left", fill="y")
        tk.Frame(frame, width=1, background="#c5ccd8").pack(side="left", fill="y")
        self.stage = ttk.Frame(frame)
        self.stage.pack(side="left", fill="both", expand=True)
        self.pages: dict[str, Page] = {
            key: Page(self.stage, title, hint) for key, title, hint in PAGES
        }
        self._current_page = ""
        self._build_versions(self.pages["versions"].body)
        self.changes_page = ChangesPage(
            self.pages["changes"].body,
            ChangesActions(
                load=self._load_changes,
                open_report=self.show_report,
                save_report=self.save_report,
                columns=self._columns_of,
                choices=lambda dataset, seqs: self._choices_for(dataset, seqs),
            ),
        )
        self.changes_page.frame.pack(fill="both", expand=True)
        self.search_panel = SearchPanel(
            self.pages["search"].body, self._run_search, self._search_choices
        )
        self.search_panel.frame.pack(fill="both", expand=True)
        self.chart_panel: ChartPanel | None = None
        self.catalog = CatalogPanel(
            self.pages["catalog"].body,
            ProjectIndex(),
            self._say,
            self._show_project,
            self.track_more_sheets,
            self.unfollow_entry_and_delete,
            self._reload_project,
        )
        self.log_panel = LogPanel(self.pages["log"].body, self.log_buffer)
        self._build_menu()
        self._refresh_list()
        self.show_page("catalog")
        root.after(_LOG_POLL_MILLISECONDS, self._poll_log)
        root.bind("<Control-n>", lambda _e: guarded(self.new_project)())
        root.bind("<Control-o>", lambda _e: guarded(self.open_project)())
        root.bind("<Control-a>", lambda _e: guarded(self.add_versions)())
        root.bind("<Control-s>", lambda _e: guarded(self.save)())
        for number, (key, _label) in enumerate(SECTIONS, start=1):
            root.bind(f"<Control-Key-{number}>", partial(self._key_page, key))
        root.protocol("WM_DELETE_WINDOW", self._close)
        self._update_saved()
        root.after(_POLL_MILLISECONDS, self._poll_current)
        logger.info("EXACTLY %s started", display_version())

    # --- saving ------------------------------------------------------------

    def _key(self, dataset: str) -> tuple[str, str]:
        """Key of a definition that is waiting to be saved: the project and the dataset."""
        return (str(self.project.path or ""), dataset)

    def _update_saved(self) -> None:
        """Show whether anything is waiting to be saved."""
        waiting = [dataset for _project, dataset in self._pending]
        self.statusbar.set_pending(bool(waiting))
        if waiting:
            self.saved_label.configure(
                text="● Not saved: definition of " + ", ".join(f"'{d}'" for d in waiting),
                style="Modified.TLabel",
            )
            self.root.title(f"* {TITLE} {display_version()}")
            self.save_button.state(["!disabled"])
            self._file_menu.entryconfigure("Save", state="normal")
        else:
            self.saved_label.configure(text="✓ Everything is saved", style="Added.TLabel")
            self.root.title(f"{TITLE} {display_version()}")
            self.save_button.state(["disabled"])
            self._file_menu.entryconfigure("Save", state="disabled")

    def save(self) -> None:
        """Save the definitions that were changed but not yet stored in their project."""
        if not self._pending:
            self._say("Nothing to save: everything is already in the project.")
            return
        pending = dict(self._pending)

        def work(progress: Progress) -> None:
            for (project, dataset), table in pending.items():
                progress(f"Saving the definition of '{dataset}'", None)
                save_table_definition(Path(project), dataset, table)

        run_blocking(self.root, "Saving", work)
        for key in pending:
            self._pending.pop(key, None)
        self._update_saved()
        self._say("Saved. The next versions use the new definition.")

    def _close(self) -> None:
        """Close the window; ask first if something is not saved."""
        if self._pending:
            answer = messagebox.askyesnocancel(
                TITLE, "The definition was changed and is not saved.\nSave it before closing?"
            )
            if answer is None:
                return
            if answer:
                guarded(self.save)()
                if self._pending:  # saving failed: stay
                    return
        self.root.destroy()

    def _detach_log(self) -> None:
        """Stop collecting log entries and listening for tasks when the window goes away."""
        logging.getLogger("exactly").removeHandler(self.log_buffer)
        set_activity_listener(None)
        set_error_reporter(None)

    def _say(self, text: str, level: str = OK) -> None:
        """Show a message in the status bar (the lamp follows ``level``) and keep it in the log.

        A message that says "fine" still turns the lamp yellow when a warning was logged
        since the last message: the warning would be lost under it otherwise.
        """
        unseen = self.log_buffer.lines(after=self._status_mark, minimum=logging.WARNING)
        if level == OK and unseen:
            level = WARN
            text += "  ·  there are warnings: see the Log page"
        self.statusbar.say(text, level)
        {OK: logger.info, WARN: logger.warning, ERROR: logger.error}[level]("%s", text)
        self._status_mark = self.log_buffer.last_number

    def _activity(self, event: str, text: str, value: float | bool | None) -> None:
        """Show what a background task is doing (called by ``run_blocking``)."""
        if event == "start":
            self.statusbar.start(text)
        elif event == "step":
            fraction = value if isinstance(value, float) else None
            self.statusbar.step(text, fraction)
        else:
            self.statusbar.finish(text, bool(value))

    def _poll_log(self) -> None:
        """Turn warnings and errors logged by background work into the lamp and a message."""
        try:
            if not self.statusbar.busy:
                lines = self.log_buffer.lines(after=self._status_mark, minimum=logging.WARNING)
                if lines:
                    self._status_mark = lines[-1].number
                    worst = max(line.level for line in lines)
                    match = re.match(r"\S+\s+\w+\s+(.*)", lines[-1].text)
                    message = match.group(1).splitlines()[0] if match else lines[-1].text
                    level = ERROR if worst >= logging.ERROR else WARN
                    self.statusbar.say(message, level)
        finally:
            self.root.after(_LOG_POLL_MILLISECONDS, self._poll_log)

    # --- construction ------------------------------------------------------

    def _build_versions(self, parent: tk.Misc) -> None:
        """Create the step guide, the toolbar, the version list and its buttons."""
        self.steps = Steps(
            parent,
            [
                ("Add versions", guarded(self.add_versions)),
                ("Check columns", guarded(self.edit_definition)),
                ("Review changes", guarded(self._step_changes)),
                ("Analyse", guarded(self._step_analyse)),
            ],
        )
        self.steps.frame.pack(fill="x", pady=(0, 10))
        bar = ttk.Frame(parent)
        bar.pack(fill="x")
        ttk.Button(
            bar, text="Add versions…", style="Accent.TButton", command=guarded(self.add_versions)
        ).pack(side="left")
        ttk.Button(bar, text="Definition…", command=guarded(self.edit_definition)).pack(
            side="left", padx=8
        )
        self.save_button = ttk.Button(bar, text="Save", command=guarded(self.save))
        self.save_button.pack(side="left")
        ttk.Button(bar, text="Update now", command=guarded(self.update_current)).pack(side="right")
        ttk.Button(bar, text="Set current…", command=guarded(self.set_current)).pack(
            side="right", padx=6
        )
        ttk.Button(bar, text="Stop tracking…", command=guarded(self.stop_tracking)).pack(
            side="right"
        )
        cur = ttk.Frame(parent)
        cur.pack(fill="x", pady=(8, 4))
        ttk.Label(cur, text="Current workbook", style="Bold.TLabel").pack(side="left")
        self.current_label = ttk.Label(cur, text="", style="Muted.TLabel")
        self.current_label.pack(side="left", padx=10)

        self._list_frame = ttk.Frame(parent)
        frame = self._list_frame
        frame.pack(fill="both", expand=True, pady=(4, 0))
        self.filter_row = ttk.Frame(parent)
        ttk.Label(self.filter_row, text="Show", style="Bold.TLabel").pack(side="left")
        self.filter_var = tk.StringVar(value=ALL_DATASETS)
        self.filter_box = ttk.Combobox(
            self.filter_row, textvariable=self.filter_var, state="readonly", width=34
        )
        self.filter_box.pack(side="left", padx=8)
        self.filter_box.bind("<<ComboboxSelected>>", lambda _e: guarded(self._refresh_list)())
        ttk.Label(
            self.filter_row,
            text="A project can hold several datasets (tables); pick one to see only its versions.",
            style="Muted.TLabel",
        ).pack(side="left", padx=8)
        names = ("dataset", "seq", "saved", "file", "sheet", "rows", "label", "state")
        self.tree = ttk.Treeview(frame, columns=names, show="headings", selectmode="extended")
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        for ident, title, width in (
            ("dataset", "Dataset", 120),
            ("seq", "#", 36),
            ("saved", "File saved", 130),
            ("file", "File", 200),
            ("sheet", "Sheet", 100),
            ("rows", "Rows", 60),
            ("label", "Name", 150),
            ("state", "", 80),
        ):
            self.tree.heading(ident, text=title)
            self.tree.column(ident, width=width, anchor="w")
        self.tree.tag_configure("stripe", background=STRIPE)
        self.tree.tag_configure("current", font=self._bold_font())
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", lambda _e: guarded(self.show_changes)())
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._refresh_current())

        buttons = ttk.Frame(parent)
        buttons.pack(fill="x", pady=(8, 0))
        ttk.Button(
            buttons,
            text="Show changes",
            style="Accent.TButton",
            command=guarded(self.show_changes),
        ).pack(side="left")
        ttk.Button(buttons, text="Rename…", command=guarded(self.rename)).pack(side="left", padx=6)
        ttk.Button(buttons, text="Backups…", command=guarded(self.open_backups)).pack(side="left")
        ttk.Button(
            buttons, text="Unfollow and delete…", command=guarded(self.unfollow_and_delete)
        ).pack(side="left", padx=6)
        ttk.Button(
            buttons, text="Export definition…", command=guarded(self.export_definition)
        ).pack(side="left", padx=6)
        ttk.Label(
            buttons,
            text="Double-click: show changes",
            style="Muted.TLabel",
        ).pack(side="left", padx=12)

    def _build_menu(self) -> None:
        """Create the menu bar."""
        root = self.root
        bar = tk.Menu(root)
        files = tk.Menu(bar, tearoff=False)
        files.add_command(
            label="New project…", accelerator="Ctrl+N", command=guarded(self.new_project)
        )
        files.add_command(
            label="Open project…", accelerator="Ctrl+O", command=guarded(self.open_project)
        )
        self._recent_menu = tk.Menu(files, tearoff=False, postcommand=self._fill_recent)
        files.add_cascade(label="Open recent", menu=self._recent_menu)
        files.add_command(
            label="Add versions…", accelerator="Ctrl+A", command=guarded(self.add_versions)
        )
        files.add_command(label="Save", accelerator="Ctrl+S", command=guarded(self.save))
        files.add_separator()
        files.add_command(label="Settings…", command=guarded(self.open_settings))
        files.add_separator()
        files.add_command(label="Exit", command=self._close)
        self._file_menu = files
        project = tk.Menu(bar, tearoff=False)
        self._project_menu = project
        project.add_command(label="Definition…", command=guarded(self.edit_definition))
        project.add_command(label="Export definition…", command=guarded(self.export_definition))
        project.add_separator()
        project.add_command(label="Set current workbook…", command=guarded(self.set_current))
        project.add_command(
            label="Stop tracking current workbook…", command=guarded(self.stop_tracking)
        )
        project.add_command(
            label="Unfollow and delete dataset…", command=guarded(self.unfollow_and_delete)
        )
        project.add_command(
            label="Update from current workbook", command=guarded(self.update_current)
        )
        project.add_command(label="Rename version…", command=guarded(self.rename))
        project.add_separator()
        project.add_command(label="Backups…", command=guarded(self.open_backups))
        view = tk.Menu(bar, tearoff=False)
        self._view_menu = view
        for number, (key, label) in enumerate(SECTIONS, start=1):
            view.add_command(
                label=label,
                accelerator=f"Ctrl+{number}",
                command=partial(self.show_page, key),
            )
        help_menu = tk.Menu(bar, tearoff=False)
        help_menu.add_command(
            label="Quick start", command=lambda: show_text(root, "Quick start", QUICK_START)
        )
        help_menu.add_command(
            label="How filters work", command=lambda: show_text(root, "Filters", FILTER_HELP)
        )
        help_menu.add_separator()
        help_menu.add_command(label="About", command=self._about)
        for label, menu in (
            ("File", files),
            ("Project", project),
            ("View", view),
            ("Help", help_menu),
        ):
            bar.add_cascade(label=label, menu=menu)
        root.configure(menu=bar)

    def _update_enabled(self) -> None:
        """Make the project sections and menu items available only with a project open."""
        has = self.project.path is not None
        self.sidebar.set_enabled(PROJECT_PAGES, has)
        state = "normal" if has else "disabled"
        for index in range((self._project_menu.index("end") or 0) + 1):
            if self._project_menu.type(index) == "command":
                self._project_menu.entryconfigure(index, state=state)
        for key, label in SECTIONS:
            if key in PROJECT_PAGES:
                self._view_menu.entryconfigure(label, state=state)

    def _fill_recent(self) -> None:
        """List the projects of the catalog, most recently used first."""
        menu = self._recent_menu
        menu.delete(0, "end")
        try:
            found = [r for r in self.catalog.index.summaries() if r.status == "ok"][:8]
        except ExactlyError as exc:
            logger.warning("Could not list recent projects: %s", exc)
            found = []
        for row in found:
            path = Path(row.record.path)
            menu.add_command(
                label=f"{path.name}    ({path.parent})",
                command=guarded(partial(self.open_project, path)),
            )
        if not found:
            menu.add_command(label="(no projects yet)", state="disabled")

    def _about(self) -> None:
        """Show the About window."""
        AboutDialog(
            self.root,
            self.catalog.index.path,
            settings_path(),
            lambda: show_text(self.root, "Quick start", QUICK_START),
        )

    @staticmethod
    def _bold_font() -> font.Font:
        """The default font in bold."""
        bold = font.nametofont("TkDefaultFont").copy()
        bold.configure(weight="bold")
        return bold

    def show_page(self, key: str) -> None:
        """Show one section of the window."""
        if key in PROJECT_PAGES and self.project.path is None:
            self._say("Open or create a project first (see the Catalog).", WARN)
            return
        if key != self._current_page and self._current_page:
            self.pages[self._current_page].frame.pack_forget()
        self._current_page = key
        self.pages[key].frame.pack(fill="both", expand=True)
        self.sidebar.select(key)
        enter = {
            "changes": self._enter_changes,
            "search": self._enter_search,
            "chart": self._enter_chart,
            "catalog": self._enter_catalog,
        }.get(key)
        if enter is not None:
            guarded(enter)()

    def _key_page(self, key: str, _event: object) -> None:
        """Keyboard shortcut for a section."""
        self.show_page(key)

    def _show_project(self, path: Path) -> None:
        """Open a project and switch to the versions page."""
        self.open_project(path)
        self.show_page("versions")

    def _need_dataset(self, page: str) -> tuple[Path, str, list[SnapshotInfo]] | None:
        """The open project, dataset and its versions, or an empty-state message on ``page``."""
        project = self.project.path
        dataset = self._current_dataset() if project else None
        infos = [i for i in self.project.snapshots() if i.dataset == dataset]
        if project is None or dataset is None or not infos:
            self.pages[page].show_empty(
                "Open a project, or add versions of a workbook, to get started.",
                [
                    ("Add versions…", guarded(self.add_versions)),
                    ("Open project…", guarded(self.open_project)),
                ],
            )
            return None
        self.pages[page].show_body()
        return project, dataset, infos

    def _enter_catalog(self) -> None:
        """The home page: the projects, or a welcome when there is none yet."""
        try:
            known = self.catalog.index.summaries()
        except ExactlyError as exc:
            logger.warning("Could not read the catalog: %s", exc)
            known = []
        if not known and self.project.path is None:
            self.pages["catalog"].show_empty(
                _START,
                [
                    ("New project…", guarded(self.new_project)),
                    ("Add versions…", guarded(self.add_versions)),
                    ("Open project…", guarded(self.open_project)),
                    ("Find projects in folder…", guarded(self.catalog.add_folder)),
                ],
            )
            return
        self.pages["catalog"].show_body()
        self.catalog.refresh()

    def _enter_changes(self) -> None:
        """Fill the Changes page: the chosen pair, else the newest against the one before."""
        found = self._need_dataset("changes")
        if found is None:
            return
        _project, dataset, infos = found
        if len(infos) < 2 and self._wanted is None:
            self.pages["changes"].show_empty(
                f"'{dataset}' has only one version, so there is nothing to compare yet. "
                "Add the next saved copy of the workbook.",
                [("Add versions…", guarded(self.add_versions))],
            )
            return
        seqs = tuple(i.seq for i in infos)
        key = (str(self.project.path), dataset, seqs)
        wanted, self._wanted = self._wanted, None
        if wanted is None:
            if self._context.get("changes") == key:
                return
            wanted = (dataset, seqs[-2], seqs[-1])
        self._context["changes"] = key
        names = {i.seq: i.label or local_text(i.source.modified_at) for i in infos}
        self.changes_page.show(wanted[0], names, wanted[1], wanted[2])
        self._seen.add("changes")
        self._update_steps()

    def _enter_search(self) -> None:
        """Fill the Search page for the selected dataset."""
        found = self._need_dataset("search")
        if found is None:
            return
        _project, dataset, infos = found
        key = (str(self.project.path), dataset, tuple(i.seq for i in infos))
        if self._context.get("search") != key:
            self._context["search"] = key
            selected = self._selection()
            start = selected[0][1] if selected else infos[-1].seq
            self.search_panel.show(dataset, infos, start)
        self._seen.add("analyse")
        self._update_steps()

    def _enter_chart(self) -> None:
        """Build the chart of a numeric column of the selected dataset."""
        found = self._need_dataset("chart")
        if found is None:
            return
        project, dataset, infos = found
        key = (str(project), dataset, tuple(i.seq for i in infos))
        self._seen.add("analyse")
        self._update_steps()
        if self._context.get("chart") == key:
            return
        columns = run_blocking(
            self.root, "Looking for numeric columns", lambda _p: numeric_columns(project, dataset)
        )
        if not columns:
            self.pages["chart"].show_empty(
                f"'{dataset}' has no numeric column to chart.",
                [("Back to the versions", lambda: self.show_page("versions"))],
            )
            self._context.pop("chart", None)
            return
        if self.chart_panel is not None:
            self.chart_panel.frame.destroy()
            self.chart_panel = None
        seqs = [i.seq for i in infos]
        self.chart_panel = ChartPanel(
            self.pages["chart"].body,
            dataset,
            columns,
            lambda column, where: collect_series(project, dataset, column, where),
            self._columns_of(dataset, seqs[-1:]),
            self._choices_for(dataset, seqs[-1:]),
        )
        self.chart_panel.frame.pack(fill="both", expand=True)
        self._context["chart"] = key

    def _step_changes(self) -> None:
        """The "Review changes" step: open the Changes page."""
        self.show_page("changes")

    def _step_analyse(self) -> None:
        """The "Analyse" step: open the Search page."""
        self.show_page("search")

    def _update_steps(self) -> None:
        """Mark the finished steps of the guide and the next one."""
        has = bool(self.project.snapshots())
        reviewed = "changes" in self._seen
        analysed = "analyse" in self._seen
        self.steps.update(
            [
                "done" if has else "next",
                "done" if has else "todo",
                "done" if reviewed else ("next" if has else "todo"),
                "done" if analysed else ("next" if reviewed else "todo"),
            ]
        )

    # --- projects ----------------------------------------------------------

    def new_project(self) -> None:
        """Create an empty project file and open it, ready for the first versions."""
        if self._pending and not messagebox.askyesno(
            TITLE, "The definition was changed and is not saved. Leave it and start a new project?"
        ):
            return
        chosen = filedialog.asksaveasfilename(
            title="New project: where should it be saved?",
            defaultextension=".exactly",
            filetypes=_PROJECTS,
            initialfile="project.exactly",
            confirmoverwrite=False,
        )
        if not chosen:
            return
        path = Path(chosen)
        create_project(path)
        self._pending.clear()
        self._update_saved()
        self.project.open_project(path)
        self._remember(path)
        self._refresh_list()
        self.show_page("versions")
        self._say(f"Created {path.name}. Add the first versions.")

    def open_project(self, path: Path | None = None) -> None:
        """Open a project (the catalog's list is offered first) and list its versions."""
        if path is None:
            path = self._choose_project()
            if path is None:
                return
        self.project.open_project(path)
        self._remember(path)
        self._refresh_list()
        self._say(f"Opened {path.name}")

    def _choose_project(self) -> Path | None:
        """Pick a project from the catalog, or browse when none is listed or asked for."""
        try:
            listed = [r for r in self.catalog.index.summaries() if r.status == "ok"]
        except ExactlyError as exc:
            logger.warning("Could not list projects: %s", exc)
            listed = []
        if listed:
            dialog = ProjectChoiceDialog(
                self.root,
                [
                    (
                        Path(r.record.path),
                        f"{Path(r.record.path).name}    ({Path(r.record.path).parent})",
                    )
                    for r in listed
                ],
            )
            if dialog.chosen is not None:
                return dialog.chosen
            if not dialog.browse:
                return None
        chosen = filedialog.askopenfilename(title="Open project", filetypes=_PROJECTS)
        return Path(chosen) if chosen else None

    def _track_newest(self, project: Path, request: AddRequest) -> None:
        """Track the newest workbook of a batch so the catalog can watch it."""
        newest = request.versions[-1].path
        try:
            run_blocking(
                self.root,
                "Adding the workbook to the catalog",
                lambda _progress: self.catalog.index.track(
                    project,
                    newest,
                    request.dataset,
                    SHEETS_MODE if request.mode == "sheets" else FILE_MODE,
                ),
            )
            self.catalog.refresh()
        except ExactlyError as exc:
            logger.warning("Could not track %s: %s", newest, exc)

    def open_settings(self) -> None:
        """Show the settings and apply what was changed."""
        old = self.settings
        result = SettingsDialog(self.root, old).result
        if result is None or result == old:
            return
        save_settings(result)
        self.settings = result
        new_path = default_catalog_path()
        if new_path != self.catalog.index.path:
            self._move_catalog(self.catalog.index.path, new_path)
            self.catalog.use_catalog(new_path)
        self._say("Settings saved.")

    def _move_catalog(self, old: Path, new: Path) -> None:
        """Offer to copy the catalog to its new place."""
        if (
            old.is_file()
            and not new.exists()
            and messagebox.askyesno(TITLE, f"Copy the existing catalog to\n{new} ?")
        ):
            try:
                new.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(old, new)
            except OSError as exc:
                raise InputError(f"Cannot copy the catalog: {exc.strerror or exc}.") from exc

    def _remember(self, project: Path) -> None:
        """List the project in the catalog; a catalog problem must not block the work."""
        try:
            self.catalog.index.register(project)
            self.catalog.refresh()
        except ExactlyError as exc:
            logger.warning("Could not update the catalog: %s", exc)
            self._say(f"Catalog not updated: {exc}")

    def _reload_project(self) -> None:
        """Read the open project again (versions were stored by the catalog)."""
        path = self.project.path
        if path is None or not path.is_file():
            return
        self.project.open_project(path)
        self._refresh_list()

    def _refresh_list(self, select: tuple[str, int] | None = None) -> None:
        """Show the project's versions; optionally select one."""
        path = self.project.path
        snapshots = self.project.snapshots()
        datasets = self.project.datasets()
        if path is None:
            self.sidebar.set_project("No project open")
        else:
            counts = (
                "empty"
                if not snapshots
                else f"{len(datasets)} dataset{'s' if len(datasets) != 1 else ''} · "
                f"{len(snapshots)} versions"
            )
            self.sidebar.set_project(f"{path.name}\n{counts}")
        self._update_enabled()
        values = [ALL_DATASETS, *datasets]
        self.filter_box.configure(values=values)
        if select is not None and select[0] in datasets:
            self.filter_var.set(select[0])  # show where the new version went
        if self.filter_var.get() not in values:
            self.filter_var.set(ALL_DATASETS)
        if len(datasets) > 1:
            self.filter_row.pack(fill="x", pady=(0, 4), before=self._list_frame)
        else:
            self.filter_row.pack_forget()
            self.filter_var.set(ALL_DATASETS)
        newest = {info.dataset: info.seq for info in snapshots}
        chosen = self.filter_var.get()
        shown = [i for i in snapshots if chosen == ALL_DATASETS or i.dataset == chosen]
        self.tree.delete(*self.tree.get_children())
        self._rows = []
        for index, info in enumerate(shown):
            self._rows.append((info.dataset, info.seq))
            is_current = newest[info.dataset] == info.seq
            tags = ["stripe"] if index % 2 else []
            if is_current:
                tags.append("current")
            self.tree.insert(
                "",
                "end",
                iid=str(index),
                tags=tuple(tags),
                values=(
                    info.dataset,
                    info.seq,
                    local_text(info.source.modified_at),
                    info.source.name,
                    info.source.sheet or "",
                    info.row_count,
                    info.label or "",
                    "● current" if is_current else "",
                ),
            )
        self._context.clear()
        self._update_steps()
        if self._rows:
            self.pages["versions"].show_body()
            target = self._rows.index(select) if select in self._rows else len(self._rows) - 1
            self.tree.selection_set(str(target))
            self.tree.see(str(target))
        else:
            if path is None:
                self.pages["versions"].show_empty(
                    _START,
                    [
                        ("New project…", guarded(self.new_project)),
                        ("Add versions…", guarded(self.add_versions)),
                        ("Open project…", guarded(self.open_project)),
                    ],
                )
            else:
                self.pages["versions"].show_empty(
                    f"{path.name} is empty. Add the first versions: the saved copies of "
                    "your workbook, oldest to newest.",
                    [("Add versions…", guarded(self.add_versions))],
                )
        self._refresh_current()

    def _chosen_project(self, first_file: Path) -> Path:
        """The open project, or ask where a new one should be saved."""
        if self.project.path is not None:
            return self.project.path
        chosen = filedialog.asksaveasfilename(
            title="Where should the project be saved? (an existing one is added to)",
            defaultextension=".exactly",
            filetypes=_PROJECTS,
            initialdir=str(first_file.parent),
            initialfile="project.exactly",
            confirmoverwrite=False,
        )
        if not chosen:
            raise _CancelledError
        path = Path(chosen)
        if path.is_file():
            self.project.open_project(path)
        return path

    # --- adding versions ---------------------------------------------------

    def add_versions(self, paths: Sequence[Path] | None = None) -> None:
        """Choose workbooks (unless given), order them by date and store them.

        Args:
            paths: Workbooks to add; ask the user when not given.
        """
        if paths is None:
            chosen = filedialog.askopenfilenames(
                title="Choose the workbook versions", filetypes=WORKBOOKS
            )
            if not chosen:
                return
            paths = [Path(p) for p in chosen]
        versions = plan_versions(paths, self.settings.label_with_time)
        try:
            project = self._chosen_project(versions[0].path)
        except _CancelledError:
            return
        latest: dict[str, str] = {}
        for info in self.project.snapshots():
            latest[info.dataset] = info.source.name  # snapshots are in order: the last wins
        dialog = AddVersionsDialog(
            self.root, versions, self.project.datasets(), versions[0].path.parent, latest
        )
        request = dialog.result
        if request is None:
            return
        if request.mode == "tables":
            self._add_tables(project, request)
            return
        if request.mode == "sheets":
            sheet_versions = plan_sheet_versions(request.versions[0].path, request.sheets)
            request = replace(request, versions=tuple(sheet_versions))
        editor = self._definition_for(request)
        if editor is None:
            return
        self._store(project, request, editor)

    def track_more_sheets(self, entry: CatalogEntry) -> None:
        """Track more sheets of an already tracked workbook, each as a table of its own."""
        if entry.mode == SHEETS_MODE:
            raise InputError(
                "The sheets of this workbook are the versions of one table, so there are no "
                "other tables in it to add."
            )
        workbook = Path(entry.source_path)
        if not workbook.is_file():
            raise InputError(f"Workbook '{workbook}' is missing.")
        free = run_blocking(
            self.root,
            "Looking at the sheets",
            lambda _p: self.catalog.index.untracked_sheets(entry),
        )
        if not free:
            raise InputError("Every sheet of this workbook is tracked already.")
        base = (entry.dataset or workbook.stem).split(" / ")[0]
        dialog = SheetChoiceDialog(self.root, workbook.name, free, base)
        if dialog.result is None:
            return
        prefix, sheets = dialog.result
        request = AddRequest(
            tuple(plan_versions([workbook], self.settings.label_with_time)),
            prefix,
            True,
            "tables",
            sheets,
        )
        self._add_tables(Path(entry.project_path), request)
        self.catalog.refresh()

    def _add_tables(self, project: Path, request: AddRequest) -> None:
        """Add every ticked sheet as a dataset of its own, one definition each."""
        results: list[AddResult] = []
        for sheet in request.sheets:
            part = replace(
                request, dataset=f"{request.dataset} / {sheet}", mode="file", sheets=(sheet,)
            )
            editor = self._definition_for(part)
            if editor is None:
                if messagebox.askyesno(TITLE, f"Skip the sheet '{sheet}' and go on with the next?"):
                    continue
                break
            results.extend(self._store(project, part, editor, quiet=True))
        if results:
            failed = any(r.status is Status.FAILED for r in results)
            shown = messagebox.showwarning if failed else messagebox.showinfo
            shown(TITLE, summarize(results))
            stored = sum(1 for r in results if r.status is Status.STORED)
            self._say(f"Stored {stored} versions in {len(request.sheets)} tables.")

    def _definition_for(self, request: AddRequest) -> DefinitionEditor | None:
        """Prepare the definition for the new versions, asking if needed.

        Returns:
            An editor holding the definition, or ``None`` if the user cancelled.
        """
        first = request.versions[0].path
        editor = DefinitionEditor()

        def load(progress: Progress) -> TableDef | None:
            progress(f"Reading {first.name}", None)
            editor.open_workbook(first)
            if request.sheets and request.mode != "sheets":
                editor.set_layout(request.sheets[0], "", "")
            elif request.mode == "sheets":
                editor.set_layout(request.versions[0].sheet, "", "")
            editor.table_id = request.dataset
            stored = self._pending.get(self._key(request.dataset))
            if stored is None and request.dataset in self.project.datasets():
                stored = self.project.stored_definition(request.dataset)
            if stored is not None:
                editor.apply_table_definition(stored)
                editor.table_id = request.dataset
            return stored

        stored = run_blocking(self.root, "Reading the workbook", load)
        if (stored is None or request.review) and not DefinitionDialog(self.root, editor).accepted:
            return None
        return editor

    def _known_workbook(self, dataset: str) -> Path | None:
        """A workbook of the dataset still on disk: the tracked one, else a stored one next to it.

        The catalog and the stored versions remember where the files are, so the user
        is not asked to browse for them.
        """
        project = self.project.path
        if project is None:
            return None
        try:
            current = self.catalog.index.current(str(project.resolve()), dataset)
        except ExactlyError as exc:
            logger.warning("Could not read the catalog: %s", exc)
            current = None
        candidates = [Path(current[0].source_path)] if current else []
        folders = [c.parent for c in candidates] + [project.parent]
        names = [i.source.name for i in reversed(self.project.snapshots()) if i.dataset == dataset]
        candidates += [folder / name for name in names for folder in folders]
        for path in candidates:
            if path.is_file():
                return path
        return None

    def edit_definition(self) -> None:
        """Change the column definition used for the next versions of a dataset."""
        datasets = self.project.datasets()
        selected = self._selection()
        if not datasets:
            raise InputError("Open a project or add versions first.")
        if selected:
            dataset = selected[0][0]
        elif len(datasets) == 1:
            dataset = datasets[0]
        else:
            raise InputError("Select a version of the dataset first.")
        workbook = self._known_workbook(dataset)
        if workbook is None:
            chosen = filedialog.askopenfilename(
                title=f"Choose any workbook of '{dataset}' to show its columns",
                filetypes=WORKBOOKS,
            )
            if not chosen:
                return
            workbook = Path(chosen)
        editor = DefinitionEditor()

        def load(progress: Progress) -> None:
            progress(f"Reading {workbook.name}", None)
            editor.open_workbook(workbook)
            stored = self._pending.get(self._key(dataset)) or self.project.stored_definition(
                dataset
            )
            if stored is not None:
                editor.apply_table_definition(stored)
            editor.table_id = dataset

        run_blocking(self.root, "Reading the workbook", load)
        if DefinitionDialog(self.root, editor).accepted:
            self._pending[self._key(dataset)] = editor.table_definition()
            self._update_saved()
            self._say(f"Definition of '{dataset}' changed; save it or add versions.")

    def _store(
        self, project: Path, request: AddRequest, editor: DefinitionEditor, quiet: bool = False
    ) -> list[AddResult]:
        """Store the versions and show how it went (``quiet``: the caller shows it)."""
        table = editor.table_definition()
        if request.mode == "sheets":
            table = replace(table, sheet=None)  # every version names its own sheet

        def work(progress: Progress) -> list[AddResult]:
            def report(index: int, total: int, version: Version) -> None:
                progress(f"Storing {index + 1} of {total}: {version.path.name}", index / total)

            return add_versions(
                project,
                table,
                request.dataset,
                request.versions,
                backups_keep=self.settings.backups_keep,
                include_author=self.settings.include_author,
                backup_first=self.settings.backup_before_store,
                progress=report,
            )

        results = run_blocking(self.root, "Storing versions", work)
        self.project.open_project(project)
        self._remember(project)
        if any(r.status is not Status.FAILED for r in results):
            self._track_newest(project, request)
        stored = [r for r in results if r.status is Status.STORED]
        newest = None
        if stored:
            infos = [i for i in self.project.snapshots() if i.dataset == request.dataset]
            newest = (request.dataset, infos[-1].seq)
        self._pending.pop(self._key(request.dataset), None)  # stored with the versions
        self._update_saved()
        self._refresh_list(select=newest)
        if quiet:
            return results
        failed = any(r.status is Status.FAILED for r in results)
        shown = messagebox.showwarning if failed else messagebox.showinfo
        shown(TITLE, summarize(results))
        self._say(f"Stored {len(stored)} of {len(results)} versions.")
        return results

    # --- changes -----------------------------------------------------------

    def _selection(self) -> list[tuple[str, int]]:
        """The selected versions as ``(dataset, number)``, in list order."""
        return [self._rows[i] for i in sorted(int(x) for x in self.tree.selection())]

    def _pair(self) -> tuple[str, int | None, int]:
        """What to compare: one version with the one before it, or two chosen.

        Raises:
            InputError: If the selection does not describe a comparison.
        """
        selected = self._selection()
        if len(selected) == 1:
            dataset, seq = selected[0]
            return dataset, (seq - 1 if seq > 1 else None), seq
        if len(selected) == 2 and selected[0][0] == selected[1][0]:
            return selected[0][0], selected[0][1], selected[1][1]
        raise InputError("Select one version, or two versions of the same dataset.")

    def show_changes(self) -> None:
        """Show what changed in the selected version (or between two) on the Changes page."""
        dataset, first, second = self._pair()
        if first is None:
            raise InputError("The first version has nothing to compare with.")
        self._wanted = (dataset, first, second)
        self.show_page("changes")

    def _load_changes(
        self, dataset: str, first: int, second: int, where: Filter | None
    ) -> tuple[ChangeModel, Callable[[], str]]:
        """Compare two versions (only the rows of a filter) for the Changes page."""
        name, result = run_blocking(
            self.root,
            "Comparing versions",
            lambda _progress: self.project.diff(dataset, first, second, where),
        )
        model = run_blocking(self.root, "Preparing the view", lambda _p: build_model(result))

        def text_report() -> str:
            return run_blocking(
                self.root,
                "Preparing the text report",
                lambda _p: format_text(result, f"{name} #{first}", f"{name} #{second}"),
            )

        return model, text_report

    def _columns_of(self, dataset: str, seqs: Sequence[int]) -> list[str]:
        """The column names of some versions of a dataset (all of them, in order)."""
        names: dict[str, None] = {}
        for info in self.project.snapshots():
            if info.dataset == dataset and info.seq in seqs:
                names.update(dict.fromkeys(info.columns))
        return list(names)

    def _choices_for(self, dataset: str, seqs: Sequence[int]) -> Callable[[str], ColumnValues]:
        """A function that lists the values of a column for the filter pick lists."""
        project = self.project.path

        def choices(column: str) -> ColumnValues:
            if project is None:
                raise InputError("Open a project first.")
            return run_blocking(
                self.root,
                f"Reading the values of {column}",
                lambda _p: column_values(project, dataset, seqs, column),
            )

        return choices

    def _search_choices(self, seq: int) -> Callable[[str], ColumnValues]:
        """Pick-list values for the Search page (one version)."""
        return self._choices_for(self.search_panel.dataset, [seq])

    def _run_search(
        self, seq: int, where: Filter | None, text: str = "", column: str | None = None
    ) -> SearchResult:
        """Find the rows of a version that match a filter and contain a text."""
        project = self.project.path
        if project is None:
            raise InputError("Open a project first.")
        dataset = self.search_panel.dataset
        return run_blocking(
            self.root,
            "Searching",
            lambda _p: search_snapshot(project, dataset, seq, where, text=text, column=column),
        )

    def open_backups(self) -> None:
        """Open the window with the backup copies of the project."""
        project = self.project.path
        if project is None:
            raise InputError("Open a project first.")
        BackupsDialog(self.root, project, self.settings.backups_keep, self._project_replaced)

    def _project_replaced(self) -> None:
        """Read the project again after it was replaced by a backup."""
        project = self.project.path
        if project is not None:
            self.project.open_project(project)
            self._refresh_list()
            self.catalog.refresh()
            self._say(f"{project.name} was restored from a backup.")

    def rename(self) -> None:
        """Give the selected version another name."""
        project = self.project.path
        selected = self._selection()
        if project is None or len(selected) != 1:
            raise InputError("Select exactly one version.")
        dataset, seq = selected[0]
        current = next(
            (
                i.label or ""
                for i in self.project.snapshots()
                if (i.dataset, i.seq) == (dataset, seq)
            ),
            "",
        )
        name = simpledialog.askstring(
            TITLE, f"Name of version {seq} of '{dataset}':", initialvalue=current
        )
        if name is None:
            return
        rename_snapshot(project, dataset, seq, name)
        self.project.open_project(project)
        self._refresh_list(select=(dataset, seq))
        self._say(f"Version {seq} of '{dataset}' renamed.")

    # --- the current workbook ----------------------------------------------

    def _current_dataset(self) -> str | None:
        """The dataset the current-workbook bar is about."""
        selected = self._selection()
        if selected:
            return selected[0][0]
        if self.filter_var.get() != ALL_DATASETS:
            return self.filter_var.get()
        datasets = self.project.datasets()
        return datasets[0] if len(datasets) == 1 else None

    def _refresh_current(self) -> None:
        """Show the state of the current workbook of the selected dataset."""
        project = self.project.path
        dataset = self._current_dataset() if project else None
        if project is None or dataset is None:
            self.current_label.configure(text="open a project first", style="Muted.TLabel")
            return
        try:
            found = self.catalog.index.current(str(project.resolve()), dataset)
        except ExactlyError as exc:
            logger.debug("Cannot read the catalog: %s", exc)
            found = None
        if found is None:
            self.current_label.configure(
                text=f"none for '{dataset}'. 'Set current…' picks the file you work in.",
                style="Muted.TLabel",
            )
            return
        entry, state = found
        texts = {
            "unchanged": ("up to date", "Added.TLabel"),
            "changed": ("changed since the last version: press Update now", "Modified.TLabel"),
            "new": ("not stored yet: press Update now", "Modified.TLabel"),
            "missing": ("the file is missing", "Removed.TLabel"),
            "disabled": ("switched off in the catalog", "Muted.TLabel"),
        }
        note, style = texts.get(state, (state, "Muted.TLabel"))
        where = Path(entry.source_path)
        self.current_label.configure(
            text=f"{where.name} ({where.parent.name or where.parent})  ·  {note}", style=style
        )

    def _poll_current(self) -> None:
        """Look at the current workbook now and then (a cheap size and time check)."""
        try:
            self._refresh_current()
        finally:
            self.root.after(_POLL_MILLISECONDS, self._poll_current)

    def set_current(self) -> None:
        """Choose the workbook that is worked in; later versions come from it."""
        project = self.project.path
        dataset = self._current_dataset()
        if project is None or dataset is None:
            raise InputError("Open a project and select a version of the dataset first.")
        chosen = filedialog.askopenfilename(
            title=f"The workbook you keep working in for '{dataset}'", filetypes=WORKBOOKS
        )
        if not chosen:
            return
        source = Path(chosen)
        run_blocking(
            self.root,
            "Setting the current workbook",
            lambda _p: self.catalog.index.set_current(project, dataset, source),
        )
        self.catalog.refresh()
        self.project.open_project(project)
        self._refresh_list()
        self._say(f"'{source.name}' is now the current workbook of '{dataset}'.")

    def unfollow_and_delete(self, project: Path | None = None, dataset: str | None = None) -> None:
        """Stop following a dataset and delete all its versions from the project.

        Asks for the dataset's name to be typed, makes a backup copy first and never touches
        the workbook files the versions were read from.

        Args:
            project: The project; the open one if not given.
            dataset: The dataset; the selected one if not given.
        """
        project = project or self.project.path
        dataset = dataset or self._current_dataset()
        if project is None or dataset is None:
            raise InputError("Open a project and select a version of the dataset first.")
        log = snapshot_log(project, dataset)[0]
        versions = len(log.snapshots)
        rows = sum(info.row_count for info in log.snapshots)
        question = (
            f"Delete the dataset '{dataset}' from {project.name}?\n\n"
            f"This permanently removes its {versions} version(s) ({rows} stored rows) from the\n"
            "project and stops following its workbook(s).\n"
            "The workbook files themselves are NOT touched.\n\n"
            "A backup copy of the project is made first\n"
            "(Project > Backups… can bring the data back).\n\n"
            "Type the dataset name to confirm:"
        )
        typed = simpledialog.askstring(TITLE, question)
        if typed is None:
            return
        if typed.strip() != dataset:
            self._say("The name did not match: nothing was deleted.", WARN)
            return
        result = run_blocking(
            self.root,
            "Deleting the versions",
            lambda _p: delete_dataset_versions(project, dataset, self.settings.backups_keep),
        )
        followed = [
            entry
            for entry, _state in self.catalog.index.tracked(str(project.resolve()))
            if entry.dataset == dataset
        ]
        for entry in followed:
            self.catalog.index.untrack(entry.id)
        if self.project.path is not None and self.project.path.resolve() == project.resolve():
            self._pending.pop(self._key(dataset), None)
            self._update_saved()
            self.project.open_project(project)
            self._refresh_list()
        self.catalog.refresh()
        self._say(
            f"Deleted '{dataset}': {result.versions} versions removed from {project.name}, "
            "the workbook files are untouched. "
            + ("A backup copy was made (Project > Backups…)." if result.backup else "")
        )

    def unfollow_entry_and_delete(self, entry: CatalogEntry) -> None:
        """Delete the versions of the dataset a tracked workbook feeds (from the catalog)."""
        if entry.dataset is None:
            raise InputError(
                "No version of this workbook is stored yet, so there is nothing to delete. "
                "Use Stop tracking."
            )
        self.unfollow_and_delete(Path(entry.project_path), entry.dataset)

    def stop_tracking(self) -> None:
        """Stop following the current workbook of the selected dataset (after asking).

        Only the tracking ends: the workbook, the stored versions and the project stay.
        """
        project = self.project.path
        dataset = self._current_dataset()
        found = (
            self.catalog.index.current(str(project.resolve()), dataset)
            if project and dataset
            else None
        )
        if project is None or dataset is None or found is None:
            raise InputError("There is no current workbook to stop tracking.")
        entry = found[0]
        question = (
            f"Stop tracking '{Path(entry.source_path).name}' for '{dataset}'?\n\n"
            "The file and the stored versions stay; only the following ends. "
            "You can set a current workbook again later."
        )
        if not messagebox.askyesno(TITLE, question, default="no"):
            return
        self.catalog.index.untrack(entry.id)
        self.catalog.refresh()
        self._refresh_current()
        self._say(f"Stopped tracking '{Path(entry.source_path).name}' for '{dataset}'.")

    def update_current(self) -> None:
        """Store the current workbook as a new version if it has changed."""
        project = self.project.path
        dataset = self._current_dataset()
        found = (
            self.catalog.index.current(str(project.resolve()), dataset)
            if project and dataset
            else None
        )
        if project is None or dataset is None or found is None:
            raise InputError("There is no current workbook. Use 'Set current…' first.")
        entry = found[0]
        results = run_blocking(
            self.root,
            "Checking the current workbook",
            lambda _p: self.catalog.index.update((entry.id,)),
        )
        self.project.open_project(project)
        self._refresh_list()
        self.catalog.refresh()
        self._say(f"{entry.name}: {results[0].status} ({results[0].message})")

    def _report(self, dataset: str, first: int, second: int, where: Filter | None) -> str:
        """HTML report of two versions (only the rows of a filter, if given)."""
        return run_blocking(
            self.root,
            "Preparing the report",
            lambda _progress: self.project.report_html(dataset, first, second, where),
        )

    def show_report(self, dataset: str, first: int, second: int, where: Filter | None) -> None:
        """Open the HTML report of two versions in the browser."""
        report = self._report(dataset, first, second, where)
        with tempfile.NamedTemporaryFile(
            "w", suffix=".html", prefix="exactly-", delete=False, encoding="utf-8"
        ) as handle:
            handle.write(report)
        webbrowser.open(Path(handle.name).as_uri())

    def save_report(self, dataset: str, first: int, second: int, where: Filter | None) -> None:
        """Save the HTML report of two versions as a file."""
        report = self._report(dataset, first, second, where)
        chosen = filedialog.asksaveasfilename(
            title="Save report", defaultextension=".html", filetypes=[("HTML", "*.html")]
        )
        if chosen:
            Path(chosen).write_text(report, encoding="utf-8")
            self._say(f"Saved {chosen}")

    def export_definition(self) -> None:
        """Save the definition stored with the selected version."""
        selected = self._selection()
        if len(selected) != 1:
            raise InputError("Select exactly one version.")
        chosen = filedialog.asksaveasfilename(
            title="Export definition", defaultextension=".json", filetypes=DEFINITIONS
        )
        if chosen:
            self.project.export_definition(selected[0][0], selected[0][1], Path(chosen))
            self._say(f"Saved {chosen}")


class _CancelledError(Exception):
    """The user closed a chooser; nothing to report."""


def run_gui(workbook: Path | None = None, project: Path | None = None) -> None:
    """Open the window and run until it is closed.

    Args:
        workbook: Workbooks to add at start (opens the "add versions" list).
        project: A project to open at start.

    Raises:
        InputError: If no display is available.
    """
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        raise InputError(f"Cannot open a window: {exc}.") from exc
    app = App(root)
    if project is not None:
        guarded(lambda: app.open_project(project))()
    if workbook is not None:
        guarded(lambda: app.add_versions([workbook]))()
    root.mainloop()
