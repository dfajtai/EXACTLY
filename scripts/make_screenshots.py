"""Make the screenshots of the tutorials in ``docs`` by walking through two scenarios.

Usage (needs tkinter, Pillow, openpyxl, ImageMagick's ``import`` and an X display)::

    PYTHONPATH=. python3 scripts/make_screenshots.py [OUTPUT_DIR]

The real window is driven the way a person would use it, on small invented workbooks in
a temporary folder (the settings and the catalog are redirected there as well, so nothing
of the user's is touched or shown):

* ``staff``: a monthly staff list. Add four months, check the columns, review the changes,
  filter, search, chart, and then a new month arrives.
* ``sheets``: one workbook with a sheet per month and a formula column; the sheets are the
  versions, and a new sheet appears next month.

Only the program's own windows are captured, one by one. Each is drawn with the same title
bar and the same margin on a black background, so all pictures look alike.
"""

from __future__ import annotations

import gc
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tkinter as tk
import zipfile
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Any

WORK = Path(tempfile.gettempdir()) / "exactly-demo"
shutil.rmtree(WORK, ignore_errors=True)
WORK.mkdir(parents=True)
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "docs/screenshots")
OUT.mkdir(parents=True, exist_ok=True)
os.environ["EXACTLY_SETTINGS"] = str(WORK / "settings.json")

from openpyxl import Workbook  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from exactly.domain.definition import ColumnRole  # noqa: E402
from exactly.domain.filters import Condition, Filter, Join, Op  # noqa: E402
from exactly.gui import dialogs as dl  # noqa: E402
from exactly.gui import filter_dialog as fd  # noqa: E402
from exactly.gui.app import App  # noqa: E402

WINDOW = "1180x720+40+40"
MARGIN = 44
TITLE_BAR = 30
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


# --- pictures ---------------------------------------------------------------


def frame(picture: Image.Image, title: str) -> Image.Image:
    """Put a window picture under a title bar, on the black background."""
    try:
        font = ImageFont.truetype(FONT, 13)
    except OSError:
        font = ImageFont.load_default()
    width, height = picture.size
    window = Image.new("RGB", (width, height + TITLE_BAR), (214, 214, 214))
    bar = ImageDraw.Draw(window)
    bar.rectangle((0, 0, width, TITLE_BAR), fill=(238, 238, 240))
    bar.line((0, TITLE_BAR - 1, width, TITLE_BAR - 1), fill=(190, 190, 195))
    bar.text((14, 7), title, fill=(40, 40, 45), font=font)
    bar.text((width - 76, 6), "–    □    ✕", fill=(90, 90, 95), font=font)
    window.paste(picture.convert("RGB"), (0, TITLE_BAR))
    canvas = Image.new("RGB", (width + 2 * MARGIN, height + TITLE_BAR + 2 * MARGIN), (0, 0, 0))
    canvas.paste(window, (MARGIN, MARGIN))
    ImageDraw.Draw(canvas).rectangle(
        (MARGIN - 1, MARGIN - 1, MARGIN + width, MARGIN + height + TITLE_BAR),
        outline=(70, 70, 75),
    )
    return canvas


# --- workbooks --------------------------------------------------------------

PEOPLE = {
    "E001": ["Anna Kovács", "Sales", 420000],
    "E002": ["Béla Nagy", "IT", 560000],
    "E003": ["Csilla Szabó", "HR", 380000],
    "E004": ["Dénes Tóth", "Finance", 610000],
    "E005": ["Emese Varga", "IT", 530000],
    "E006": ["Ferenc Kiss", "Sales", 450000],
}


def stamp(path: Path, when: datetime) -> None:
    """Set the time the file was saved."""
    os.utime(path, (when.timestamp(), when.timestamp()))


def staff_workbook(path: Path, people: dict[str, list[Any]], when: datetime) -> Path:
    """Write one monthly staff list."""
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Employees"
    sheet.append(["Id", "Name", "Dept", "Salary"])
    for key in sorted(people):
        sheet.append([key, *people[key]])
    workbook.save(path)
    stamp(path, when)
    return path


def staff_months() -> list[dict[str, list[Any]]]:
    """The staff list at the end of January to April, and in May."""
    people = {k: list(v) for k, v in PEOPLE.items()}
    months = [{k: list(v) for k, v in people.items()}]
    people["E007"] = ["Gábor Molnár", "IT", 500000]  # hired
    people["E002"][2] = 590000
    people["E005"][2] = 550000
    months.append({k: list(v) for k, v in people.items()})
    people.pop("E004")  # left
    people["E002"][1] = "Finance"  # moved
    people["E001"][2] = 440000
    people["E006"][2] = 470000
    months.append({k: list(v) for k, v in people.items()})
    people["E003"][2] = 400000
    people["E007"][2] = 520000
    people["E002"][2] = 620000
    months.append({k: list(v) for k, v in people.items()})
    people["E008"] = ["Hanna Farkas", "Sales", 430000]  # hired in May
    people["E003"][2] = 410000
    people["E006"][2] = 480000
    months.append({k: list(v) for k, v in people.items()})
    return months


Rows = list[tuple[str, str, int, int]]


def sales_workbook(path: Path, sheets: dict[str, Rows]) -> Path:
    """A workbook with a sheet per month; Total is a formula with its stored result."""
    workbook = Workbook()
    workbook.remove(workbook.active)
    for name, rows in sheets.items():
        sheet = workbook.create_sheet(name)
        sheet.append(["Order", "Customer", "Qty", "Price", "Total"])
        for number, (order, customer, qty, price) in enumerate(rows, start=2):
            sheet.append([order, customer, qty, price, f"=C{number}*D{number}"])
    workbook.save(path)
    plain = path.with_suffix(".plain")
    path.replace(plain)
    with zipfile.ZipFile(plain) as old, zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as new:
        for item in old.infolist():
            data = old.read(item.filename)
            match = re.fullmatch(r"xl/worksheets/sheet(\d+)\.xml", item.filename)
            if match:
                text = data.decode()
                for number, (_o, _c, qty, price) in enumerate(
                    list(sheets.values())[int(match.group(1)) - 1], start=2
                ):
                    text = re.sub(
                        rf'(<c r="E{number}"[^>]*><f>[^<]*</f>)(?:<v\s*/>|<v></v>)',
                        rf"\g<1><v>{qty * price}</v>",
                        text,
                    )
                data = text.encode()
            new.writestr(item, data)
    plain.unlink()
    return path


SALES: dict[str, Rows] = {
    "2024-01": [("O-1", "Acme", 2, 50), ("O-2", "Bolt", 5, 20), ("O-3", "Cobra", 1, 300)],
    "2024-02": [
        ("O-1", "Acme", 2, 50),
        ("O-2", "Bolt", 5, 25),
        ("O-3", "Cobra", 1, 300),
        ("O-4", "Delta", 4, 10),
    ],
    "2024-03": [
        ("O-1", "Acme", 3, 50),
        ("O-2", "Bolt", 5, 25),
        ("O-4", "Delta", 4, 12),
        ("O-5", "Echo", 2, 80),
    ],
}


# --- driving the window ------------------------------------------------------


def _fail(*args: Any, **kwargs: Any) -> None:  # noqa: ANN401
    """A message box would wait for a click: stop with its text instead."""
    raise SystemExit(f"error box: {args[1:]}")


class Session:
    """One program window on a fresh catalog, with helpers to drive and photograph it."""

    def __init__(self, name: str) -> None:
        """Start the program with its own catalog."""
        self.name = name
        self.count = 0
        self.handlers: dict[type, Callable[[Any], None]] = {}
        self._seen: set[int] = set()
        os.environ["EXACTLY_CATALOG"] = str(WORK / f"{name}-catalog.db")
        self.root = tk.Tk()
        self.root.geometry(WINDOW)
        self.app = App(self.root)
        self._job = self.root.after(250, self._poll)
        messagebox.showinfo = lambda *a, **k: None  # type: ignore[assignment]
        messagebox.showwarning = lambda *a, **k: None  # type: ignore[assignment]
        messagebox.askyesno = lambda *a, **k: True  # type: ignore[assignment]
        messagebox.showerror = _fail  # type: ignore[assignment]

    def close(self) -> None:
        """Close the window."""
        self.root.after_cancel(self._job)
        self.root.destroy()

    def pump(self, times: int = 20) -> None:
        """Let the window draw."""
        for _ in range(times):
            self.root.update()
            time.sleep(0.03)

    def shot(self, window: tk.Misc | None, label: str) -> None:
        """Photograph a window of the program (the main one by default)."""
        target = window or self.root
        self.pump(10)
        time.sleep(0.35)
        target.update()
        self.count += 1
        raw = WORK / "capture.png"
        subprocess.run(["import", "-window", str(target.winfo_id()), str(raw)], check=True)
        title = "EXACTLY" if window is None else str(window.title())  # type: ignore[attr-defined]
        name = f"{self.name}-{self.count:02d}-{label}.png"
        with Image.open(raw) as picture:
            frame(picture, title).save(OUT / name, optimize=True)
        print("wrote", name)

    def on(self, cls: type, handler: Callable[[Any], None]) -> None:
        """Run ``handler(dialog)`` once for the next dialog of this class that opens."""
        self.handlers[cls] = handler

    def _poll(self) -> None:
        """Find newly opened dialogs and run their handlers."""
        for cls, handler in list(self.handlers.items()):
            for obj in [o for o in gc.get_objects() if type(o) is cls]:
                try:
                    alive = obj.window.winfo_exists()
                except (tk.TclError, AttributeError):
                    continue
                if alive and id(obj) not in self._seen:
                    self._seen.add(id(obj))
                    del self.handlers[cls]
                    handler(obj)
                    break
        self._job = self.root.after(250, self._poll)

    def show(self, page: str) -> None:
        """Go to a page and let it draw."""
        self.app.show_page(page)
        self.pump()

    def open_rows(self) -> None:
        """Open every row of the changes table."""
        panel = self.app.changes_page.panel
        for item in panel.tree.get_children():
            panel.tree.focus(item)
            panel.tree.item(item, open=True)
            panel._open()
        self.pump()


def save_as(path: Path) -> None:
    """Answer the 'save the new project as' question with this file."""
    filedialog.asksaveasfilename = lambda **k: str(path)  # type: ignore[assignment]


def column_row(dialog: dl.DefinitionDialog, name: str) -> int:
    """Index of a column in the column check."""
    return [c.name for c in dialog.editor.columns].index(name)


# --- scenario 1: a monthly staff list ----------------------------------------


def staff() -> None:
    """Four months of a staff list, then a fifth arrives."""
    folder = WORK / "staff"
    folder.mkdir()
    months = staff_months()
    files = [
        staff_workbook(folder / f"employees_2024-{n:02d}.xlsx", people, datetime(2024, n, 28, 17))
        for n, people in enumerate(months[:4], start=1)
    ]
    s = Session("staff")
    app = s.app
    save_as(folder / "hr.exactly")
    s.pump()
    s.shot(None, "welcome")

    def adding(dialog: dl.AddVersionsDialog) -> None:
        s.shot(dialog.window, "add-versions")
        dialog._accept()

    def columns(dialog: dl.DefinitionDialog) -> None:
        editor = dialog.editor
        editor.set_role(column_row(dialog, "Id"), ColumnRole.KEY)
        editor.set_in_label(column_row(dialog, "Name"), True)
        editor.set_in_label(column_row(dialog, "Dept"), True)
        editor.set_searchable(column_row(dialog, "Id"), False)
        dialog._refresh(keep=column_row(dialog, "Name"))
        dialog._select()
        s.shot(dialog.window, "columns")
        dialog._accept()

    s.on(dl.AddVersionsDialog, adding)
    s.on(dl.DefinitionDialog, columns)
    app.add_versions(files)
    s.pump(30)
    app.tree.selection_set("3")
    s.show("versions")
    s.shot(None, "versions")

    app.tree.selection_set("2")  # version 3 against version 2
    app.show_changes()
    s.pump(30)
    s.open_rows()
    s.shot(None, "changes")

    def filtering(dialog: fd.FilterDialog) -> None:
        dialog._clear()
        first = dialog._rows[0]
        first.column_var.set("Dept")
        first.op_var.set("equals =")
        first._op_changed()
        first.text_var.set("Sales")
        dialog._add()
        second = dialog._rows[1]
        second.join_var.set("AND")
        second.column_var.set("Salary")
        second.op_var.set("greater or equal >=")
        second._op_changed()
        second.text_var.set("460000")
        dialog._preview()
        s.shot(dialog.window, "filter")
        dialog.window.destroy()

    s.on(fd.FilterDialog, filtering)
    s.root.after(600, lambda: None)
    app.changes_page.bar._edit()
    wanted = Filter(
        (
            Condition("Dept", Op.EQUALS, ("Sales",)),
            Condition("Salary", Op.GREATER_EQUAL, ("460000",)),
        ),
        (Join.AND,),
    )
    app.changes_page.bar.set(wanted)
    app.changes_page._refilter(wanted)
    s.pump(30)
    s.open_rows()
    s.shot(None, "changes-filtered")

    s.show("search")
    found = app.search_panel
    found.text_var.set("sales")
    found.in_var.set("Dept")
    found._refilter(None)
    s.pump(20)
    s.shot(None, "search")

    s.show("chart")
    s.pump(60)
    s.shot(None, "chart")

    s.show("catalog")
    s.shot(None, "catalog")

    # May: the list is saved again over the same file.
    staff_workbook(files[-1], months[4], datetime(2024, 5, 29, 17))
    app.catalog.refresh()
    s.pump()
    s.shot(None, "catalog-changed")
    app.catalog.update_all(selected_project=True)
    s.pump(30)
    app.tree.selection_set("4")
    s.show("versions")
    s.shot(None, "versions-after-update")
    s.close()


# --- scenario 2: one workbook, a sheet per month -----------------------------


def sheets() -> None:
    """The sheets of one workbook are the versions; a new sheet appears next month."""
    folder = WORK / "sales"
    folder.mkdir()
    book = sales_workbook(folder / "sales_2024.xlsx", SALES)
    stamp(book, datetime(2024, 3, 31, 17))
    s = Session("sheets")
    app = s.app
    save_as(folder / "sales.exactly")
    s.pump()

    def adding(dialog: dl.AddVersionsDialog) -> None:
        dialog.mode_var.set("sheets")
        dialog._mode_changed()
        dialog.new_var.set("sales")
        s.shot(dialog.window, "add-versions")
        dialog._accept()

    def columns(dialog: dl.DefinitionDialog) -> None:
        editor = dialog.editor
        editor.set_role(column_row(dialog, "Order"), ColumnRole.KEY)
        editor.set_in_label(column_row(dialog, "Customer"), True)
        dialog._refresh(keep=column_row(dialog, "Total"))
        dialog._select()
        s.shot(dialog.window, "columns")
        dialog._accept()

    s.on(dl.AddVersionsDialog, adding)
    s.on(dl.DefinitionDialog, columns)
    app.add_versions([book])
    s.pump(30)
    app.tree.selection_set("2")
    s.show("versions")
    s.shot(None, "versions")

    app.tree.selection_set("1")
    app.show_changes()
    s.pump(30)
    s.open_rows()
    s.shot(None, "changes")

    s.show("chart")
    chart = app.chart_panel
    if chart is not None:
        chart.column_var.set("Total")
        chart._reload()
        s.pump(40)
    s.shot(None, "chart")

    # April: a new sheet is added to the workbook.
    more = dict(SALES)
    more["2024-04"] = [("O-1", "Acme", 3, 50), ("O-4", "Delta", 4, 12), ("O-6", "Foxtrot", 6, 15)]
    sales_workbook(book, more)
    stamp(book, datetime(2024, 4, 30, 17))
    s.show("catalog")
    app.catalog.refresh()
    s.pump()
    s.shot(None, "catalog-new-sheet")
    app.catalog.update_all(selected_project=True)
    s.pump(30)
    app.tree.selection_set("3")
    s.show("versions")
    s.shot(None, "versions-after-update")
    s.close()


def main() -> None:
    """Make all the screenshots."""
    wanted = sys.argv[2:] or ["staff", "sheets"]
    for scenario in wanted:
        for old in OUT.glob(f"{scenario}-*.png"):
            old.unlink()
    if "staff" in wanted:
        staff()
    if "sheets" in wanted:
        sheets()


if __name__ == "__main__":
    main()
