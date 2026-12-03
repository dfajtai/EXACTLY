"""Make the screenshots in ``docs/screenshots`` from small, made-up scenarios.

Usage (needs tkinter, Pillow, openpyxl and ImageMagick's ``import``; X display)::

    PYTHONPATH=. python3 scripts/make_screenshots.py [OUTPUT_DIR]

Only the program's own windows are captured, one by one, and each is placed on a
black background. All data is generated in a temporary folder, and the settings and
the catalog are redirected there, so nothing of the user's is touched or shown.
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
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Any

WORK = Path(tempfile.gettempdir()) / "exactly-demo"
shutil.rmtree(WORK, ignore_errors=True)
WORK.mkdir(parents=True)
os.environ["EXACTLY_SETTINGS"] = str(WORK / "settings.json")
os.environ["EXACTLY_CATALOG"] = str(WORK / "catalog.db")
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "docs/screenshots")
OUT.mkdir(parents=True, exist_ok=True)

from openpyxl import Workbook  # noqa: E402
from PIL import Image  # noqa: E402

from exactly.domain.definition import ColumnDef, ColumnRole, ColumnType, TableDef  # noqa: E402
from exactly.domain.filters import Condition, Filter, Join, Op  # noqa: E402
from exactly.gui import dialogs as dl  # noqa: E402
from exactly.gui import filter_dialog as fd  # noqa: E402
from exactly.gui import help as hp  # noqa: E402
from exactly.gui.app import App  # noqa: E402
from exactly.gui.editor import DefinitionEditor  # noqa: E402
from exactly.services.project import save_table_definition  # noqa: E402
from exactly.services.snapshot import take_snapshot  # noqa: E402

MARGIN = 56
PEOPLE = [
    ("E001", "Anna Kovács", "Sales", 420000),
    ("E002", "Béla Nagy", "IT", 560000),
    ("E003", "Csilla Szabó", "HR", 380000),
    ("E004", "Dénes Tóth", "Finance", 610000),
    ("E005", "Emese Varga", "IT", 530000),
    ("E006", "Ferenc Kiss", "Sales", 450000),
]


def employees() -> Path:
    """Four monthly copies of a small staff list; returns the project file."""
    people = {k: [n, d, s] for k, n, d, s in PEOPLE}
    project = WORK / "hr.exactly"
    for number, month in enumerate((1, 2, 3, 4), 1):
        if number == 2:
            people["E007"] = ["Gábor Molnár", "IT", 500000]  # added
            people["E002"][2] = 590000
            people["E005"][2] = 550000
        if number == 3:
            people.pop("E004")  # removed
            people["E002"][1] = "Finance"  # moved
            people["E001"][2] = 440000
            people["E006"][2] = 470000
        if number == 4:
            people["E003"][2] = 400000
            people["E007"][2] = 520000
            people["E002"][2] = 620000
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Employees"
        sheet.append(["Id", "Name", "Dept", "Salary"])
        for key in sorted(people):
            sheet.append([key, *people[key]])
        when = datetime(2024, month, 15)
        path = WORK / f"employees_2024-{month:02d}.xlsx"
        workbook.save(path)
        os.utime(path, (when.timestamp(), when.timestamp()))
        take_snapshot(project, path, ["Id"], dataset="employees", label=f"{when:%Y-%m-%d}")
    # People are shown by name and department, not by their bare Id.
    columns = (
        ColumnDef("Id", ColumnType.TEXT, ColumnRole.KEY),
        ColumnDef("Name", ColumnType.TEXT),
        ColumnDef("Dept", ColumnType.TEXT),
        ColumnDef("Salary", ColumnType.INTEGER),
    )
    save_table_definition(
        project, "employees", TableDef("employees", columns, label_columns=("Name", "Dept"))
    )
    return project


def orders_book(name: str, rows: list[tuple[str, str, int, int]], when: datetime) -> Path:
    """A workbook whose Total column is a formula with a stored result."""
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Orders"
    sheet.append(["Id", "Customer", "Qty", "Price", "Total"])
    results = {}
    for row, (key, customer, qty, price) in enumerate(rows, start=2):
        sheet.append([key, customer, qty, price, f"=C{row}*D{row}"])
        results[f"E{row}"] = qty * price
    plain = WORK / f"{name}.plain.xlsx"
    workbook.save(plain)
    final = WORK / f"{name}.xlsx"
    with zipfile.ZipFile(plain) as old, zipfile.ZipFile(final, "w", zipfile.ZIP_DEFLATED) as new:
        for item in old.infolist():
            data = old.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                text = data.decode()
                for ref, value in results.items():
                    text = re.sub(
                        rf'(<c r="{ref}"[^>]*><f>[^<]*</f>)(?:<v\s*/>|<v></v>)',
                        rf"\g<1><v>{value}</v>",
                        text,
                    )
                data = text.encode()
            new.writestr(item, data)
    os.utime(final, (when.timestamp(), when.timestamp()))
    return final


root = tk.Tk()
root.geometry("1180x720+40+40")
app = App(root)
messagebox.showinfo = lambda *a, **k: None  # type: ignore[assignment]


def pump(times: int = 25) -> None:
    """Let the window draw."""
    for _ in range(times):
        root.update()
        time.sleep(0.03)


def shot(window: tk.Misc, name: str) -> None:
    """Capture one window of the program and put it on a black background."""
    pump(10)
    time.sleep(0.4)
    window.update()
    raw = WORK / "capture.png"
    subprocess.run(["import", "-window", str(window.winfo_id()), str(raw)], check=True)
    with Image.open(raw) as picture:
        canvas = Image.new(
            "RGB", (picture.width + 2 * MARGIN, picture.height + 2 * MARGIN), (0, 0, 0)
        )
        canvas.paste(picture.convert("RGB"), (MARGIN, MARGIN))
        canvas.save(OUT / name, optimize=True)
    print("wrote", name)


def find(cls: type) -> Any:  # noqa: ANN401
    """The newest live object of a class (to reach into a modal dialog)."""
    return [o for o in gc.get_objects() if isinstance(o, cls)][-1]


def modal(opener: Any, driver: Any) -> None:  # noqa: ANN401
    """Run ``driver`` shortly after ``opener`` has opened a modal window."""
    root.after(900, driver)
    opener()


def newest_window() -> tk.Toplevel:
    """The topmost extra window of the program."""
    return [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)][-1]


def main() -> None:
    """Make all the screenshots."""
    shot(root, "01-welcome.png")
    project = employees()

    app.project.open_project(project)
    app._remember(project)
    app._refresh_list()
    app.catalog.refresh()
    app.tree.selection_set("2")
    pump()
    shot(root, "02-versions.png")

    app.show_changes()
    pump()
    page = app.changes_page
    page.panel.tree.focus("r0")
    page.panel.tree.item("r0", open=True)
    page.panel._open()
    shot(root, "03-changes.png")
    wanted = Filter(
        (Condition("Dept", Op.IN, ("IT", "Sales")), Condition("Salary", Op.RANGE, ("500000", ""))),
        (Join.AND,),
    )
    page.bar.set(wanted)
    page._refilter(wanted)
    pump()
    shot(root, "04-changes-filtered.png")

    app.show_page("search")
    pump()
    found = Filter(
        (Condition("Dept", Op.EQUALS, ("IT",)), Condition("Salary", Op.GREATER_EQUAL, ("500000",))),
        (Join.AND,),
    )
    app.search_panel.bar.set(found)
    app.search_panel.text_var.set("a")
    app.search_panel.in_var.set("Name")
    app.search_panel._refilter(found)
    pump()
    shot(root, "05-search.png")

    app.show_page("changes")
    page.bar.set(None)
    page._refilter(None)
    pump()
    page.panel.search_var.set("finance")
    page.panel.in_var.set("Dept")
    page.panel._fill()
    pump()
    shot(root, "17-changes-search-in-column.png")
    page.panel.search_var.set("")
    page.panel.in_var.set("(all columns)")
    page.panel._fill()

    app.show_page("chart")
    pump(60)
    shot(root, "06-chart.png")
    app.show_page("catalog")
    pump()
    shot(root, "07-catalog.png")
    app.show_page("log")
    pump()
    shot(root, "08-log.png")
    app.show_page("versions")
    pump()

    editor = DefinitionEditor()
    editor.open_workbook(WORK / "employees_2024-04.xlsx")
    stored = app.project.stored_definition("employees")
    if stored is not None:
        editor.apply_table_definition(stored)
    editor.set_searchable(0, False)  # the Id is not searched, the names are

    def d_rows() -> None:
        dialog = find(dl.DefinitionDialog)
        dialog.columns_tree.selection_set("1")
        dialog._select()
        shot(dialog.window, "18-row-names.png")
        dialog.window.destroy()

    modal(lambda: dl.DefinitionDialog(root, editor), d_rows)

    def d_filter() -> None:
        dialog = find(fd.FilterDialog)
        dialog._clear()
        first = dialog._rows[0]
        first.column_var.set("Dept")
        first.op_var.set("is one of (list)")
        first._op_changed()
        first.picked = {"IT", "Sales"}
        first._summarize()
        dialog._add()
        second = dialog._rows[1]
        second.join_var.set("AND")
        second.column_var.set("Salary")
        second.op_var.set("in range (min, max)")
        second._op_changed()
        second.low_var.set("450000")
        second.high_var.set("600000")
        dialog._add()
        third = dialog._rows[2]
        third.join_var.set("OR")
        third.not_var.set(True)
        third.column_var.set("Name")
        third.op_var.set("contains text")
        third._op_changed()
        third.text_var.set("a")
        dialog._preview()
        shot(dialog.window, "09-filter.png")

        def pick() -> None:
            picker = find(fd._PickList)
            picker._toggle(0)
            picker._toggle(1)
            shot(picker.window, "10-pick-values.png")
            picker.window.destroy()

        root.after(300, pick)
        first._choose()
        dialog.window.destroy()

    app.show_page("search")
    pump()
    modal(app.search_panel.bar._edit, d_filter)
    app.show_page("versions")

    hp.show_text(root, "Quick start", hp.QUICK_START)
    pump(20)
    window = newest_window()
    shot(window, "11-quick-start.png")
    window.destroy()

    formulas()

    def d_open() -> None:
        dialog = find(dl.ProjectChoiceDialog)
        shot(dialog.window, "16-open-project.png")
        dialog.window.destroy()

    modal(app.open_project, d_open)

    def d_about() -> None:
        window = newest_window()
        shot(window, "13-about.png")
        window.destroy()

    modal(app._about, d_about)


def formulas() -> None:
    """A second project whose Total column holds formulas."""
    first = orders_book(
        "orders_2024-01",
        [("O1", "Acme", 2, 50), ("O2", "Bolt", 5, 20), ("O3", "Cobra", 1, 300)],
        datetime(2024, 1, 20),
    )
    second = orders_book(
        "orders_2024-02",
        [
            ("O1", "Acme", 3, 50),
            ("O2", "Bolt", 5, 25),
            ("O3", "Cobra", 1, 300),
            ("O4", "Delta", 4, 10),
        ],
        datetime(2024, 2, 20),
    )
    filedialog.asksaveasfilename = lambda **k: str(WORK / "orders.exactly")  # type: ignore
    handled: set[int] = set()

    def poll() -> None:
        for obj in list(gc.get_objects()):
            try:
                if id(obj) in handled:
                    continue
                if isinstance(obj, dl.AddVersionsDialog) and obj.window.winfo_exists():
                    handled.add(id(obj))
                    shot(obj.window, "12-add-versions.png")
                    obj._accept()
                elif isinstance(obj, dl.DefinitionDialog) and obj.window.winfo_exists():
                    handled.add(id(obj))
                    if not obj.editor.has_key:
                        obj.editor.set_role(0, ColumnRole.KEY)
                    obj.editor.set_in_label(1, True)  # the customer names the order
                    obj.editor.set_searchable(0, False)  # the order number is not searched
                    obj._refresh()
                    shot(obj.window, "15-definition.png")
                    obj._accept()
            except tk.TclError:
                pass
        root.after(300, poll)

    root.after(300, poll)
    app.new_project()
    app.add_versions([first, second])
    app.tree.selection_set("1")
    pump()
    app.show_changes()
    pump()
    page = app.changes_page
    for item in page.panel.tree.get_children():
        page.panel.tree.focus(item)
        page.panel.tree.item(item, open=True)
        page.panel._open()
    shot(root, "14-formula-columns.png")


if __name__ == "__main__":
    main()
