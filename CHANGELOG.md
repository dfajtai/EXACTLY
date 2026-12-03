# Changelog

All notable changes to this project are documented here.
Format based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
versioning follows [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- Two tutorials with screenshots (`docs/tutorial-staff-list.md`, `docs/tutorial-monthly-sheets.md`);
  `scripts/make_screenshots.py` now walks through them in the real window, and every picture has
  the same title bar and margin on a black background. The old numbered pictures are gone.

### Changed

- Add versions: the list of sheets is as tall as its frame and wide, so many sheets can be seen.
- Catalog: the buttons of the tracked workbooks are in two rows (the last one was cut off),
  some column titles are wider, and the most recently used project is selected so its workbooks show.
- "Check and update" stores the day the file was saved as the label of the new version (as "Add
  versions" does).

### Fixed

- After "Check and update" in the Catalog, the Versions page of the open project showed the old
  versions until the project was opened again.

## [0.1.7] - 2026-12-03

### Added

- Row names: columns of a definition can be marked "part of the row name" (JSON: `label` on the
  table). Their values are shown with the key (`Dénes Tóth · Finance (Id="E004")`) in Changes, the
  chart's key list and legend, and the text and HTML reports. They come from the dataset's current
  definition, so they apply to old versions too.
- Searched columns: a column can be left out of the text search (`searchable: false`). The Search
  page has a "Find text" box with an "in" list (all columns, or one column) next to the filter; the
  search box of Changes has the same list.
- `scripts/make_screenshots.py` makes the documentation screenshots from small invented tables, each
  program window on a black background; README has a screenshot gallery.

### Changed

- Open project...: offers the projects the catalog knows (double-click to open) instead of a file
  dialog; Browse... is still there for a project that is not listed, and the file dialog opens
  directly when the catalog has none.
- Definition... (Versions page, Project menu): reads the columns from the tracked workbook of the
  dataset (or a stored one next to it) instead of asking for a file; the file dialog only opens
  when none of them is on disk.
- About window: larger (and resizable), so the long name and the texts are shown whole.
- Filter dialog: wider, so the range hint is shown whole.
- Chart: the legend (the names of the curves) now has a margin of its own right of the plot, so
  it no longer covers curves; it is also in the SVG export. With more than 12 curves there is
  still no legend.
- Chart: the list of keys has the whole height of the page (about 13 rows visible instead of 4),
  with a count of the chosen and shown keys under it; the other settings (variable, time axis,
  curves, row filter) are in a compact strip above the chart.

## [0.1.6] - 2026-12-02

### Changed

- The window no longer opens a console window. `build.bat` (and `dev-build.bat`) now
  build a second program, `exactly-gui.exe`, with `--windows-console-mode=disable`;
  `exactly.exe` keeps its console for scripts. The shortcut, `gui.bat` and `run-gui.bat`
  start the window without a console (`pythonw`), and `scripts\windows\run-gui.vbs`
  starts it from source with no window but the program's own. Errors, `--help` and
  `--version` of the window program are shown in a message box (`exactly/gui_entry.py`).
- Windows scripts are kept with CRLF line endings (`.gitattributes`).

- "Add versions" now asks clearly which table the files belong to: *more versions of
  the existing dataset* or *a new dataset*. The suggestion comes from the file names
  (`hr_2024-03` goes to the dataset whose newest file is `hr_2024-02`; `orders_...` does
  not); a new name drops a trailing date (`hr_2024-01.xlsx` becomes `hr`). Before, the
  last existing dataset was the default, which could mix two different tables.

### Added

- Unfollow and delete: "Unfollow and delete..." (Versions page, Project menu, and in the
  Catalog for a tracked workbook) deletes a dataset and all its versions from the project
  file, and ends the following of its workbook(s). The source workbooks are never touched.
  Safeguards: the dataset's name has to be typed, a backup copy of the project is made first
  (Backups can restore it), the deletion is one transaction, and the file is compacted
  afterwards. "Stop tracking" still only ends the following and keeps the versions.

### Changed

- Status bar: a lamp (green = ready, yellow = working or something to look at such as a
  warning or an unsaved definition, red = the last action failed), the current step or the
  last message, and a progress bar for long tasks (reading, storing, comparing). Errors,
  warnings logged by background work, and every catalog action (removing from the list,
  stopping tracking, notes, switching on or off) now show in it; the questions say exactly
  what is removed and that nothing is deleted from disk.
- Versions, Changes, Search and Chart are greyed out (and the Project menu items disabled)
  until a project is open; clicking one says why. The Catalog and the Log are always available.
- The Catalog is the first section of the side bar and the page the program opens with
  (Ctrl+1); with no project yet it shows a welcome with New project, Add versions, Open
  project and Find projects in folder. The other sections move down by one (Ctrl+2 to Ctrl+6).
- Catalog: removing is easier to find: Delete or the right mouse button on a project ("Remove
  from list...") or on a tracked workbook ("Stop tracking..."), with the same question as the
  buttons. The buttons below the two lists are no longer cut off when the window is small.

### Added

- The Versions page can stop following the current workbook: "Stop tracking..." next to
  "Set current..." (and Project > Stop tracking current workbook...). It asks first, names the
  dataset and file, and only ends the tracking: the file and the stored versions stay.
- Columns computed by formulas are marked. The program still compares the values Excel
  stored (the results), but a column whose cells are formulas gets a ƒ in the definition
  editor and in the changes view, and the text and HTML reports list them ("Computed by
  formulas"). Each stored version remembers its formula columns (an additive column of the
  project, no schema version change). They are found by a quick scan of the sheet's XML
  (only the first 5,000 data rows; no extra time for a sheet without formulas).
- Help > About is a proper About window: icon, name, the long name with the letters that
  spell EXACTLY highlighted, the version (with the commit id), Python and Tk versions, the
  catalog location, the description from the README, and buttons for Quick start and
  "Copy details" (for bug reports).
- The Versions page has a "Show" filter for a project with several datasets, the side bar
  shows the project's dataset and version counts, and File > Open recent lists the
  projects of the catalog.
- File > New project... (Ctrl+N): creates an empty project file and opens it. An empty
  project is allowed (it lists no versions; `exactly log` still reports that there is nothing).
- A workbook whose sheets are the versions is now followed by the catalog (entry mode
  `sheets`): when the file changes, "Update now" and `update` store the sheets that are
  not versions yet (a new month's tab), in date order when the sheet names are dates.
- Catalog tab: the tracked workbooks show their dataset and sheet, and "Track another
  sheet..." adds more sheets of an already tracked workbook (each as a table of its own:
  columns checked, first version stored, workbook followed for it).

## [0.1.5] - 2026-12-02

### Added

- Several sheets in one workbook. "Add versions" offers three ways when the workbook has
  more than one sheet: *one table* (the usual way, each file is a version; optionally a
  chosen sheet), *several tables* (every ticked sheet becomes a dataset named
  `<dataset> / <sheet>` and every file adds a version to each, each with its own column
  definition) and *the sheets are the versions* (the ticked sheets of one workbook are
  versions of one table; named and ordered by the sheet names when they are dates).
  The sheet of every version is stored and shown in the list.
- The catalog (schema version 3, a copy `catalog.db.v2.bak` is made when it is upgraded)
  can follow one workbook for several datasets; each dataset gets its own exported
  definition (`<project>.<dataset>.definition.json`). A workbook whose sheets are the
  versions is not followed as a whole.
- An application icon (a table with a changed, an added and a removed cell in front of
  an older sheet): window and taskbar icon, `assets/exactly.ico` for `exactly.exe` and
  the shortcut (`build.bat`, `dev-build.bat`, `shortcut.bat`). `scripts/make_icon.py`
  draws it again (needs Pillow).

## [0.1.4] - 2026-12-02

### Changed

- GUI: new window layout. A menu bar (File, Project, View, Help) and a side bar with
  the sections Versions, Changes, Search, Chart, Catalog and Log (Ctrl+1 to Ctrl+6).
  Changes, Search and Chart are pages, not separate windows; Changes has two version
  pickers. Every page has a title and a short hint, an empty project shows a welcome
  message with buttons, and the Versions page has a clickable four-step guide
  (Add versions, Check columns, Review changes, Analyse). Help > Quick start and
  Help > How filters work explain the program.

### Added

- Row filters (`domain/filters.py`): conditions on columns (equals, greater / less
  than with or without equality, is one of a list, in range with minimum and
  maximum, contains, is empty), joined with AND / OR without brackets (AND binds
  tighter), NOT on a condition and on the whole filter. Text is compared ignoring
  case, numbers as numbers.
- GUI: a filter window (conditions as rows; "is one of" opens a pick list with check
  marks, search and counts) used in three places: *Show changes* (a modified row is
  shown if its old or new version matches; reports follow the filter), *Chart* (keys
  that match in any version) and the new *Search...* window (rows of a version that
  match, saved as CSV).
- GUI: Backups window (list with check, back up now, restore, delete, check the project,
  open folder). Restoring keeps the replaced project as `<project>.before-restore`.
  Setting: back up before storing new versions (off by default).

## [0.1.3] - 2026-12-01

### Added

- GUI: time chart (`Chart...`): one curve per key for a numeric column over the
  versions (or average / sum of chosen keys), by file date or version, with key
  search and quick choices; saves as SVG and CSV.

## [0.1.2] - 2026-12-01

The graphical interface: from a first editor to a project-centred window with a
catalog, settings, log and background work.

### Added

- GUI (M8, tkinter): `exactly gui` with a definition editor (preview, sheet and
  range, type and role per column, problems, save/load definition, take
  snapshot) and a project browser (snapshot list, HTML report in the browser,
  export definition).

- Packaging (M9, prepared): `build.bat` adds the tk-inter plugin and Windows
  version information; `scripts\windows\smoke_test.bat` and
  `scripts/smoke_test.sh` run the whole flow on the sample files and check
  every exit code. The Windows build and the Windows 7 test are still open.
- `scripts\windows\run-gui.bat` starts the GUI from source without a build.
- `scripts\windows\gui.bat` starts the GUI; `shortcut.bat` (called by `build.bat`
  and `dev-build.bat`) creates `EXACTLY GUI.lnk`.
- `scripts\windows\local-copy.bat`: copies the project to a local disk
  (default `C:\EXACTLY`) for building when the sources are on a network drive.
- `scripts\windows\dev-build.bat`: faster development build (`--standalone`,
  no LTO) into `dist-dev\`.

- GUI reworked around the project: "Add versions" stores many workbooks at once,
  ordered by file date with the date as label; one list of versions with the
  changes of the selected one; the column editor is a dialog shown when needed
  (always for a new dataset). Cleaner look with larger fonts (built-in themes).

- GUI: Catalog tab = index of projects (listed automatically, add/find/note/
  remove) with the tracked workbooks of the selected project (check and update,
  reports, enable/disable). Adding versions tracks the newest workbook.
- GUI: Settings dialog and `settings.json` (catalog location, backup copies,
  author names, time in labels); the catalog location order is `--catalog` >
  `EXACTLY_CATALOG` > settings > user data folder. Catalog schema version 2
  (project list; version 1 files are upgraded).

- GUI: slow work (reading workbooks, storing, comparing, catalog updates) runs on
  a helper thread with a progress window, so the window no longer freezes.
- `scripts/make_big_sample.py` writes large synthetic workbooks for speed and
  memory measurements.

- GUI: new changes view (colours, openable rows with before and after, filters,
  search, switch to the text report) and a Log tab (level filter, copy, save).
- Fixed a start-up crash of the window on Python 3.8.

- GUI: saved indicator ("Everything is saved" / "Not saved: ...", `*` in the title),
  Save (Ctrl+S) for a changed definition without a new version, and a question on
  closing. The project stores it per dataset (`dataset_definition`).

- GUI: the changes of a version open in a modal window (Show changes, or double-click),
  versions can be renamed, and the project has a current workbook (state shown
  above the list, checked every 5 seconds, "Update now", "Set current...").

## [0.1.1] - 2026-12-01

Definitions, the project file and the catalog (milestones M5 to M7).

### Added

- Definitions (M5): a JSON file with the table range, a type
  (`text`, `integer`, `decimal`, `date`, `datetime`, `boolean`, `mixed`) and a
  role (`key`, `data`, `ignore`, `exclude`) per column.
- `exactly define FILE`: suggests a definition from the values (identifier-like
  numbers become text, a column with the same date in every row is ignored,
  a single unique column becomes the key) with a reason for each column.
- `--definition FILE [--table ID]` for `snapshot` and `diff`; `--range A1:AB500`
  for `define`, `snapshot` and `diff`.
- Ignored columns are stored but left out of comparisons and of the content
  hash; excluded columns are not stored. Reports list the ignored columns.
- Sample definition `sample/hr.definition.json` for the HR sample files.
- HTML diff report (`diff --format html`, or `--output report.html`): one
  self-contained page, old values struck through, new values highlighted,
  added and removed rows coloured.

- Project file (M6): schema version 3 stores the definition with every snapshot
  (`diff 1 2` uses it to skip ignored columns). Older version 2 files are
  upgraded by writing commands after a backup.
- Safe saving: `exactly compact` writes and checks a copy before replacing the
  file; backups `.bak1` to `.bakN` (`--backups N`, `EXACTLY_BACKUPS`, default 3).
- Lock file `<project>.lock` for `snapshot` and `compact`; stale locks of dead
  processes are replaced, `--break-lock` overrides; exit code 5.
- `exactly export-definition OUTPUT`: writes the stored definition as JSON.

- Catalog and batch mode (M7): `exactly catalog add|list|edit|remove` keeps a
  list of tracked workbooks (fingerprint, project, definition, note);
  `exactly update [ID ... | --all] [--dry-run]` snapshots every changed one,
  `exactly compare ... --output-dir DIR` writes a report per entry. One failing
  entry does not stop the others; exit code 6 if any failed. Catalog file:
  `--catalog` / `EXACTLY_CATALOG`, default in the user data folder.

### Changed

- Default project file is `project.exactly` (was `exactly.db`; use `--db`).
- Version display is `v0.1.0.<commit id>` (`exactly --version`, debug log). The
  base version is raised by hand; the commit id is written by the `post-commit`
  hook and by `build.bat`. The automatic patch counter was removed.
- ARCHITECTURE.md section 15: design of definitions (table range, column types
  and roles), type suggestion, project file and GUI. Milestones renumbered
  (M5 definition, M6 project, M7 catalog and batch, M8 GUI, M9 packaging).
- ARCHITECTURE.md: the database is the project file (ZIP postponed), backups
  and safe saving (15.5.1), lock file (15.5.2), catalog and batch mode (16).

## [0.1.0] - 2026-11-30

### Added

- Project restart in Python (3.8, see below) with planning documents:
  `README.md`, `ARCHITECTURE.md`, `CHANGELOG.md`.
- `requirements.txt` (runtime), `requirements-dev.txt` (tests, lint, Nuitka)
  and `pyproject.toml` (ruff, mypy, pytest configuration only).
- New `.gitignore` for Python, Nuitka output and local databases.
- Layered package structure (`cli`, `domain`; `services` and
  `infrastructure` follow in M1+), core types in `domain/models.py`.
- Logging: `exactly/logging_setup.py`, global options `-v` / `-vv` and
  `--log-file PATH`.
- Error handling: exception hierarchy in `exactly/errors.py`; the CLI turns
  expected errors into one line on stderr with a specific exit code (2, 3, 4,
  130) and contains unexpected exceptions without a traceback.
- Content fingerprint (`domain/fingerprint.py`): a hash of the table data,
  independent of row order, column order and how the file was saved. Storing
  data equal to the latest snapshot is refused (`--force` overrides).
- Provenance per snapshot: file size and modification time, and the document
  properties stored in the workbook (creator, last modified by, created,
  modified, title, keywords). `exactly log --details` shows them, `log` and
  `history` show who saved a version. `snapshot --no-author` omits names.
- Snapshot store (SQLite, `infrastructure/storage.py`) and the commands
  `exactly snapshot`, `log`, `history`; `exactly diff 1 2` compares two stored
  snapshots. Options `--db`, `--dataset`, `--label`, `--force`. Snapshots are
  stored atomically; identical files, a changed key, foreign or newer
  databases and read access to a missing database are refused with clear
  messages. Services `snapshot`, `history`; text reports for log and history.
- `exactly diff OLD NEW --key COLUMN`: compares two Excel files and prints a
  text report (added, removed, modified rows, column changes, rows excluded
  for empty or duplicate keys). Options `--sheet`, `--header-row`,
  `--output`, `--exit-code`. Core in `domain/differ.py`, report in
  `infrastructure/reporting.py`, workflow in `services/compare.py`.
- `-v` and `--log-file` accepted after the command name as well.
- Console output replaces characters the console cannot encode instead of
  crashing.
- Excel reader `infrastructure/excel.py`: reads one worksheet of an
  `.xlsx` / `.xlsm` file into a `Table`. Sheet and header-row selection,
  empty-row skipping, header validation (blank and duplicate names), clear
  errors for missing, legacy (`.xls`, `.xlsb`), corrupt and password-protected
  files.
- Cell normalization `domain/normalize.py` (text, integral floats, dates,
  non-finite numbers).
- `types-openpyxl` in `requirements-dev.txt` for type checking.
- Package skeleton `exactly/` with `python -m exactly --version`, and the
  first tests. `pytest`, `ruff` and `mypy --strict` pass on Python 3.8.
- Windows helper scripts in `scripts/windows/` (`install.bat`, `run.bat`, `build.bat`).
- `VERSION` file; the release is tagged `v0.1.0`.

### Changed

- Database schema is now version 2 (provenance columns). Version 1 databases
  from development builds are refused with a clear message.

- Language level set to **Python 3.8** because Windows 7 support is required
  (3.8 is the last Python that runs on it). Code style, tooling pins and
  packaging notes updated accordingly.
- The previous C# / Avalonia code base was moved to the
  `archive/csharp-avalonia` branch (tag `archive-csharp-avalonia`).
  `main` starts from an empty history.
