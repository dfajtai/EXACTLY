# ruff: noqa: E501  (the help texts are prose; the window wraps them)
"""Help texts and a small window to read them."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from exactly.gui.common import TITLE, fit

QUICK_START = """\
EXACTLY keeps every saved copy of an Excel table as a version and shows what changed from one version to the next, like Track Changes in Word, computed afterwards.

1. Add versions
   File > Add versions... Choose the saved copies of your workbook (many at once). They are ordered by the date they were saved, and that date becomes the version's name. The first time you check what each column means (text, number, date) and which column identifies a row, for example an ID. The key column is required: rows are matched by it, not by position.

2. Check the columns
   Project > Definition... changes the meaning of the columns later. Save (Ctrl+S) keeps it for the next versions.

3. Review the changes
   Changes shows what was added, removed or modified between two versions, cell by cell. Open a row to see before and after. Filter... narrows the rows; Open report makes an HTML page you can send around.

4. Analyse
   Search finds rows of a version that match a filter and contain a text (in all columns, or in the one you choose). Chart draws a numeric column over the versions, one curve per key (for example per person).

Row names: in the column check (Definition…) tick "Part of the row name" for the columns that tell people apart (for example Name and Department). They are shown with the key (an ID) in Changes, Chart and the reports. Untick "Searched when no column is chosen" for columns the text search should skip.

Also: Catalog (the home page) lists your projects and the workbooks they follow; Delete (or the right mouse button) removes a project from the list or stops tracking a workbook, after asking; Log shows what the program did (useful when something goes wrong); Project > Backups restores earlier copies of the project file.

The lamp at the bottom left: green = ready, yellow = working, or something to look at (a warning, a definition not saved), red = the last action failed. Next to it the current step; a bar shows how far a long task is.

"Unfollow and delete…" (Versions page, Project menu, Catalog) removes a dataset's versions from the project for good, after you type its name; a backup copy is made first and your workbooks are never touched. "Stop tracking" only ends the following and keeps the versions.

Versions, Changes, Search and Chart are greyed out until a project is open (open or create one in the Catalog).

The project is one file (.exactly). Nothing is changed in your workbooks.
"""

FILTER_HELP = """\
A filter keeps the rows that match its conditions. It works the same in Changes, Search and Chart.

Every row of the filter window is one condition: a column, a test and a value.
  equals, greater than, greater or equal, less than, less or equal
  is one of (list): tick the values in a list; use the search box to find them
  in range: a minimum and a maximum (both included; either may stay empty)
  contains text, is empty

Joining conditions
  Each row after the first is joined to the one above with AND or OR.
  AND is applied before OR, so  A AND B OR C AND D  means  (A and B) or (C and D).

Negation
  NOT on a row turns that one condition around (this is how you get "not equal" and "not in").
  NOT at the bottom turns the whole filter around.

Details
  Text is compared ignoring upper and lower case. Numbers are compared as numbers (a decimal comma is fine).
  An empty cell matches only "is empty", or a condition with NOT.
  In Changes, a modified row is shown if its old or its new version matches, so rows that left the filter are still reported.
  In Chart, a key is drawn if it matches in at least one version.
"""


def show_text(parent: tk.Misc, title: str, text: str) -> None:
    """Show a long text in a window of its own (read only)."""
    win = tk.Toplevel(parent)
    win.title(f"{TITLE}: {title}")
    fit(win, 760, 600)
    win.minsize(480, 320)
    body = ttk.Frame(win, padding=14)
    body.pack(fill="both", expand=True)
    ttk.Button(body, text="Close", command=win.destroy).pack(
        side="bottom", anchor="e", pady=(10, 0)
    )
    box = tk.Text(
        body,
        wrap="word",
        relief="flat",
        background="#ffffff",
        foreground="#111827",
        padx=12,
        pady=10,
        spacing3=4,
    )
    scroll = ttk.Scrollbar(body, orient="vertical", command=box.yview)
    box.configure(yscrollcommand=scroll.set)
    box.insert("1.0", text)
    box.configure(state="disabled")
    box.pack(side="left", fill="both", expand=True)
    scroll.pack(side="right", fill="y")
    win.bind("<Escape>", lambda _e: win.destroy())
    win.transient(parent.winfo_toplevel())
