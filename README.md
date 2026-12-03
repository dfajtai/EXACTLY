# EXACTLY

**EX**cel **A**rchiving and **C**hange **T**racking **L**og for **Y**ears

Track changes for Excel tables, like Word's *Track Changes* but computed
after the fact: feed EXACTLY successive versions of a workbook and it tells
you which rows were added, removed or modified, cell by cell, and keeps a
history you can query years later.

> Status: **proof of concept**. The command line tool and a tkinter window
> work (milestones M0 to M8, tested on Linux with Python 3.8). The Windows
> executable is built by `scripts\windows\build.bat`; its test on Windows 7
> is still open (M9). See [ARCHITECTURE.md](ARCHITECTURE.md) for the design
> and the milestone list, and [CHANGELOG.md](CHANGELOG.md) for what has changed.

## Goals (MVP)

- Compare two versions of an Excel table, matching rows by a **key column**
  (not by row number, so inserted or re-sorted rows are not false changes).
- Store each version as a snapshot in a single local SQLite file.
- Report changes between any two stored versions: added, removed, modified
  rows with old and new cell values.
- Ship as a single Windows `.exe` built with Nuitka. No Python and no Excel
  installation needed on the target machine.

## Non-goals (for now)

- The window (`exactly gui`) is a convenience on top of the same services;
  the command line stays complete and is what scheduled runs use.
- No live Excel integration (no COM, no add-in, no macros).
- No `.xls` (BIFF) files, only `.xlsx` / `.xlsm`.
- No formula tracking: the values Excel stored in the file are compared, not the formulas.
  Columns that hold formulas are marked (ƒ) so a changed value is known to be a result.
- No multi-user or server mode.

## Compatibility

| Item | Support |
| --- | --- |
| Files written by Excel | 2010 (baseline), 2013, 2016, 2019, 2021, 365 |
| File formats | `.xlsx`, `.xlsm` (Office Open XML) |
| Run on | Windows 7 SP1 (with updates, see below), 8.1, 10, 11 |
| Python | 3.8 (the last version that runs on Windows 7) |

Excel is never launched, so the installed Office version does not matter.
Only the version of the *file* does. Details and caveats are in
[ARCHITECTURE.md](ARCHITECTURE.md#excel-compatibility).

Python is needed only on the machine that builds the executable. A
Windows 7 target only runs the finished `exactly.exe`; it needs Service Pack 1
and, most likely, the Universal C Runtime update (KB2999226).

## Projects and the catalog

A **project** (`*.exactly`) is the file that keeps the data: every stored version of
your tables, and the column definitions. A project can hold several **datasets** (a
dataset is one table followed over time, for example `hr` or `orders`); they are kept
apart in the lists. Keep tables that belong together in one project. File > New project
creates an empty one; adding versions without a project asks where to save one.

The **catalog** (`catalog.db`, a separate file in your user data folder) is the list of
your projects and the workbooks each one follows (which file feeds which dataset). It can
be deleted without losing any project; only the list and the following would have to be
set up again.

## Usage

```text
exactly define sales.xlsx --output sales.json                  # suggest column types, key, ignored columns
exactly snapshot sales.xlsx --definition sales.json            # store a version using the definition
exactly snapshot sales.xlsx --key OrderId --label "2024 Q1"   # store a version
exactly log                                                   # list versions
exactly diff 1 2                                              # compare two versions
exactly history 10042                                         # follow one row
exactly diff old.xlsx new.xlsx --key OrderId                  # compare files, no database
exactly diff 1 2 --output report.html                         # HTML report (.html or --format html)
```

- The database is the file `project.exactly` in the current folder (`--db PATH`).
- A dataset is named after the file unless `--dataset NAME` is given. The key
  column is needed once; later snapshots of the dataset reuse it.
- Repeat `--key` for a composite key. Use `--sheet` and `--header-row` to pick
  the table inside the workbook.
- Saving the same data again (even re-sorted, or re-saved by Excel) is
  recognized by a content hash and refused unless `--force`.
- Each snapshot also records the file size, its modification time and the
  properties stored in the file (author, last saved by, dates, title, tags).
  `exactly log --details` shows them. Author names are personal data:
  `snapshot --no-author` leaves them out.
- `exactly diff ... --exit-code` returns 1 if there are differences, for
  scripts. `--output PATH` writes the report to a file.
- The project file holds the definition used for each snapshot and all
  snapshots. Writing commands take a lock file (`project.exactly.lock`); if it
  is left by a crashed run on this machine it is replaced, otherwise use
  `--break-lock` after making sure nobody is working (exit code 5).
- `exactly compact` rewrites the file safely and keeps `--backups N` copies
  (`.bak1` newest, default 3, `0` = none). `exactly export-definition out.json`
  writes the stored definition.
- Many workbooks, one run: register them with `exactly catalog add FILE
  --project P.exactly --key ID`, then `exactly update --all` snapshots those
  that changed and `exactly compare --all --output-dir reports` writes a report
  for each (`--dry-run` shows what would happen). Suitable for the Windows Task
  Scheduler; exit code 6 means some entries failed. The catalog file is set with
  `--catalog` or `EXACTLY_CATALOG`.
- The window opens **without a console window**. The build makes two programs:
  `exactly.exe` (command line, for scripts and the Task Scheduler) and `exactly-gui.exe`
  (the window). `build.bat` also creates `EXACTLY GUI.lnk` in the project folder, which
  points to `exactly-gui.exe`; copy it to the desktop (`shortcut.bat` makes it again).
  `scripts\windows\gui.bat` starts the window from the build, else from source.
  Without a build: double-click `scripts\windows\run-gui.vbs` (nothing but the window
  appears), or run `run-gui.bat`; `scripts\windows\run.bat ARGS` runs any command line
  command. Problems are shown in a message box; for the details run
  `run.bat gui -vv`, or `exactly.exe gui -vv` in a console.
- `scripts\windows\try-big.bat [ROWS]` writes two large sample workbooks and opens
  the window, to try big tables.
- `exactly gui` opens the window (screenshots in `docs/screenshots`). A side bar switches
  between *Catalog* (the home page: your projects), *Versions*, *Changes*, *Search*, *Chart* and
  *Log*; "Unfollow and delete" removes a dataset's versions from the project (after typing its name, with a backup first; the workbook files are never touched), whereas "Stop tracking" only ends the following;
  Versions, Changes, Search and Chart stay greyed out until a project is open, and the lamp at
  the bottom left shows whether all is well (green), something is going on or needs a look (yellow),
  or the last action failed (red), with the current step and a progress bar; the menu bar has
  the rest (File, Project, View, Help > Quick start). "Add versions..." takes any number
  of saved copies of a workbook, orders them by the date they were saved (the date is
  the default label), lets you check the column meanings once (the key column is
  needed) and stores them all. A workbook with several sheets can be one table, several tables
  (a dataset per sheet) or have its sheets as the versions. *Changes* compares two versions (colours, openable rows
  with before and after, HTML report). *Search* and the filter of *Changes* and *Chart*
  keep the rows that match conditions joined by AND / OR, with NOT, lists and ranges; *Search* also
  finds a text, in all searched columns or in one chosen column. In the column check (Definition…)
  columns can be part of the *row name* (for example a name and a department, shown with the ID in
  Changes, Chart and the reports) and can be left out of the text search.
  *Chart* draws a numeric column over the versions, one curve per key (SVG and CSV).
  *Catalog* is the index of projects with the workbooks tracked in each ("Check and
  update" stores a version for every changed one). *Settings...* (File menu) sets the
  catalog location, backups and more (`settings.json` in `%APPDATA%\EXACTLY`). *Backups...*
  lists, makes and restores backup copies of the project. Needs tkinter, part of the
  normal Windows Python installer.
- Add `-v` for progress messages, `-vv` for debugging, `--log-file PATH` for a
  full log. Run `exactly COMMAND --help` for all options.

## Screenshots

Made from small invented tables (a staff list over four months, an orders list with a
formula column) by `scripts/make_screenshots.py`.

| | |
| --- | --- |
| ![Welcome](docs/screenshots/01-welcome.png) | ![Versions](docs/screenshots/02-versions.png) |
| Welcome: nothing is open yet, so only the Catalog and Log pages are active | Versions of a dataset |
| ![Changes](docs/screenshots/03-changes.png) | ![Changes, filtered](docs/screenshots/04-changes-filtered.png) |
| Changes between two versions, a row opened | The same, narrowed by a filter |
| ![Search](docs/screenshots/05-search.png) | ![Chart](docs/screenshots/06-chart.png) |
| Search in one version | A column over the versions, one curve per key |
| ![Catalog](docs/screenshots/07-catalog.png) | ![Log](docs/screenshots/08-log.png) |
| The catalog: projects and tracked workbooks | The log |
| ![Filter](docs/screenshots/09-filter.png) | ![Pick values](docs/screenshots/10-pick-values.png) |
| The row filter: conditions, NOT, AND / OR, ranges | Choosing values from a list |
| ![Add versions](docs/screenshots/12-add-versions.png) | ![Columns](docs/screenshots/15-definition.png) |
| Adding versions of a workbook | What each column means |
| ![Formula columns](docs/screenshots/14-formula-columns.png) | ![Open project](docs/screenshots/16-open-project.png) |
| Columns computed by formulas are marked (ƒ) | Open project: the projects the catalog knows |
| ![Row names](docs/screenshots/18-row-names.png) | ![Search in a column](docs/screenshots/17-changes-search-in-column.png) |
| Row names (name and department shown with the ID) and the columns a text search skips | Changes: the search box limited to one column |
| ![Quick start](docs/screenshots/11-quick-start.png) | ![About](docs/screenshots/13-about.png) |
| Quick start | About |

## Development setup

```text
py -3.8 -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
pytest
ruff check .
mypy
```

## Building the executable

```text
python -m nuitka --onefile --assume-yes-for-downloads --output-dir=dist exactly
python -m nuitka --onefile --assume-yes-for-downloads --windows-console-mode=disable ^
    --output-filename=exactly-gui.exe --output-dir=dist exactly_gui.py
```

`scripts\windows\build.bat` builds both (`build.bat cli` or `build.bat gui` only one;
with the GUI plugin, icon and version information). The window program is a second
build because a program without a console cannot be used from a command line: its
output and exit code would be lost. If the sources are on a network drive, run `scripts\windows\local-copy.bat`
first (copies to `C:\EXACTLY`) and build there; builds on network drives are
very slow.
`scripts\windows\dev-build.bat` is a faster build for development (a folder
instead of one exe, `dist-dev\exactly.dist\exactly.exe` and
`dist-dev\exactly_gui.dist\exactly-gui.exe`; not for releases).
Check the result with `scripts\windows\smoke_test.bat` (finds `dist\exactly.exe` or the dev build), also on
the target machine. See [ARCHITECTURE.md](ARCHITECTURE.md#packaging) for
details and for what is still unverified on Windows 7.

The screenshots in `docs/screenshots` are made by `scripts/make_screenshots.py` (needs tkinter,
Pillow, openpyxl, ImageMagick's `import` and an X display; only the program's own windows are
captured, on a black background).

The icon is drawn by `scripts/make_icon.py` (needs Pillow) into `assets/` and
`exactly/gui/icon_data.py`.

## History

An earlier C# / Avalonia prototype is preserved on the
`archive/csharp-avalonia` branch (tag `archive-csharp-avalonia`).
This repository restarts from scratch in Python.

## License

Not decided yet.
