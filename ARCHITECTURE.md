# Architecture

Design for the EXACTLY proof of concept (MVP). Keep it small: one
runtime dependency, one database file, one executable.

## 1. Problem

People keep one Excel table for years and overwrite it, or save copies like
`sales_v2_final.xlsx`. Nobody can tell later what changed, when, and from
what value. EXACTLY takes a **snapshot** of the table every time you give it
a file and can **diff** any two snapshots.

## 2. Scope of the MVP

In scope:

- Read one sheet of an `.xlsx` / `.xlsm` file as a table (header row + rows).
- Identify rows by one or more **key columns**.
- Store snapshots in SQLite.
- Diff two snapshots (or two files, without a database).
- Text and HTML reports.
- Windows executable via Nuitka, running on Windows 7 SP1 and newer.

Out of scope: see [README](README.md#non-goals-for-now).

## 3. Core concepts

| Term | Meaning |
| --- | --- |
| Table | One sheet read as header + data rows. |
| Key | Column(s) whose values uniquely identify a row across versions. |
| Snapshot | Immutable copy of a table's normalized cell values at one moment. |
| Dataset | A named series of snapshots of the same logical table. |
| Change | One difference between two snapshots (see below). |

Change kinds:

- `ADDED`: key exists only in the newer snapshot.
- `REMOVED`: key exists only in the older snapshot.
- `MODIFIED`: key exists in both and at least one column value differs.
  Reported per cell as `(column, old, new)`.
- Columns added or removed between versions are reported as schema changes
  and are not treated as mass cell modifications.

## 4. Data flow

```text
.xlsx file
   |  infrastructure/excel.py (openpyxl, read-only, cached values)
   v
Table  ---- normalize ---->  Snapshot (in memory)
                                |
              +-----------------+------------------+
              | infrastructure/storage.py (SQLite)  | domain/differ.py
              v                                    v
        persisted snapshot                  list[Change]
                                                   |
                                                   v
                                         infrastructure/reporting.py (text / HTML)
```

`diff old.xlsx new.xlsx` skips the store: both files go straight through
reader and differ.

## 5. Modules

Four layers, one responsibility per module, no framework, no plugin system.
`(done)` marks what exists today; the rest arrives with its milestone.

```text
exactly/
    __init__.py         version, NullHandler on the "exactly" logger     (done)
    __main__.py         python -m exactly / Nuitka entry point           (done)
    errors.py           ExactlyError, InputError, StorageError           (done)
    logging_setup.py    configure_logging(), reset_logging()             (done)

    cli/                PRESENTATION: the only layer that talks to the user
        __init__.py     exports main                                     (done)
        parser.py       argparse definition, no behavior                 (done)
        app.py          main(): logging, dispatch, error handling        (done)
        exit_codes.py   exit code constants, exception -> code           (done)
        commands/       one module per subcommand: snapshot, log, diff,
                        history                                          (done)

    services/           APPLICATION: use cases, orchestrates the layers
        compare.py      two files -> DiffResult                          (done)
        snapshot.py     file -> stored snapshot; snapshot listing        (done)
        history.py      one row across all snapshots                     (done)

    domain/             DOMAIN: pure data and logic, no I/O
        models.py       Table, Change, DiffResult, SnapshotInfo, ...     (done)
        differ.py       two tables -> DiffResult                         (done)
        normalize.py    cell value normalization                         (done)
        fingerprint.py  content hash of a table                          (done)

    infrastructure/     I/O adapters, one technology each
        excel.py        xlsx -> Table (only place importing openpyxl)  (done)
        storage.py      SQLite (only place importing sqlite3)            (done)
        files.py        file hash, size, modification time               (done)
        reporting.py    diff -> text / HTML; log, history -> text (done)
tests/
    data/               small synthetic .xlsx fixtures
    test_*.py
```

Dependency direction (imports only point downwards):

```text
cli -> services -> domain
           |          ^
           +-> infrastructure
errors, logging_setup: usable from every layer
```

Rules:

- `domain` is pure: no files, database, console or logging configuration.
  It is the part worth testing heavily.
- `infrastructure` modules wrap exactly one technology and translate its
  exceptions into `ExactlyError` subclasses (see 5.1).
- `services` contain the workflow and no technology specifics.
- Only `cli` prints, reads `sys.argv` or returns exit codes.
- Plain functions and frozen dataclasses. Classes only where state is real
  (the database connection in `infrastructure/storage.py`). No abstract base
  classes until a second implementation exists.

### 5.1 Error handling

- `errors.py` defines `ExactlyError` and two subclasses: `InputError` (bad
  file, option or content) and `StorageError` (database). Their message is
  a complete sentence meant for the user.
- Lower layers raise these, chaining the cause: `raise InputError("...")
  from exc`. They never print and never call `sys.exit`.
- `cli.app.main()` is the single catch point and never lets an exception
  escape:

  | Caught | User sees on stderr | Exit code |
  | --- | --- | --- |
  | `InputError` | `exactly: error: <message>` | 2 |
  | `StorageError` | `exactly: error: <message>` | 3 |
  | `LockedError` | `exactly: error: <message>` | 5 |
  | other `ExactlyError` | `exactly: error: <message>` | 4 |
  | `KeyboardInterrupt` | `exactly: error: Interrupted.` | 130 |
  | any other exception | generic "unexpected error, this is a bug" + hint | 4 |

- Tracebacks are never shown by default. They are logged at `DEBUG`: visible
  with `-vv`, and always in the file given by `--log-file`.
- Expected problems found while processing data (a row with an empty key,
  an unreadable cell) are logged as warnings and counted, and processing
  continues where that is safe. They only become errors when the result
  would otherwise be wrong.

### 5.2 Logging

- Every module uses `logger = logging.getLogger(__name__)`. No module
  configures handlers; `exactly/__init__.py` installs a `NullHandler` so the
  package stays silent when used as a library.
- `cli.app.main()` calls `configure_logging(verbosity, log_file)` once.
  Console (stderr): `WARNING` by default, `-v` for `INFO`, `-vv` for `DEBUG`.
  File (`--log-file PATH`): always `DEBUG`, timestamped, UTF-8.
- Command results go to stdout with `print`; logging is for diagnostics only.
- Levels: `DEBUG` internals and tracebacks, `INFO` milestones of a command
  (file opened, N rows read), `WARNING` recoverable data problems, `ERROR`
  is not used for command failures (those are reported by the CLI, once).
- Never log cell contents at `INFO` or above, only counts and names:
  the data may be confidential.

### Sketch of the main types

```python
from __future__ import annotations

CellValue = Optional[Union[str, int, float, bool]]   # runtime alias: typing, not "|"

@dataclass(frozen=True)
class Table:
    columns: tuple[str, ...]
    rows: tuple[tuple[CellValue, ...], ...]

@dataclass(frozen=True)
class Change:
    kind: ChangeKind               # ADDED | REMOVED | MODIFIED
    key: tuple[CellValue, ...]
    column: str | None = None      # set for MODIFIED, one Change per cell
    old: CellValue = None
    new: CellValue = None
```

## 6. Reading and normalizing cells

- Open with `openpyxl.load_workbook(path, read_only=True, data_only=True)`.
  `data_only=True` yields the values Excel cached on last save, never
  formulas. If a file was generated by a tool that never calculated it,
  formula cells read as `None`. This is not detected in the MVP (see 14).
- The file is read into memory and parsed from there, so no handle stays open
  on the original file.
- The header row is a CLI option (default: first non-empty row). Header
  names are stripped; duplicate or empty names are an error.
- Normalization, so cosmetic differences are not changes:
  - strings: strip, normalize Unicode to NFC; empty string becomes `None`;
  - integral floats become `int` (`1.0` equals `1`);
  - floats compared with a small relative tolerance in the differ;
  - dates and times become ISO 8601 strings (`2024-05-01`,
    `2024-05-01T13:30:00`); the 1900/1904 date system is read from the file;
  - booleans stay `bool`; Excel error values (`#N/A`, ...) become the
    literal string, so an error appearing is a visible change.
- Rows that are completely empty are skipped. Rows with an empty or
  duplicate key are reported and excluded, never silently merged.

## 7. Diff algorithm

Key-based, `O(n + m)`, implemented in `domain/differ.py`:

1. Index both tables as `dict[key, row]`. Key columns must exist in both.
   A key is the tuple of the key columns' values, compared exactly: `1` and
   `"1"` are different keys.
2. Rows with a blank key cell, and rows whose key occurs more than once on
   either side, are **excluded from both sides** and listed in
   `DiffResult.key_problems`. They are never merged or guessed, and they
   never show up as false added/removed rows.
3. `ADDED` = keys only in new; `REMOVED` = keys only in old.
4. For keys in both, compare the shared columns cell by cell; emit one
   `MODIFIED` change per differing cell. Columns present on one side only
   are schema changes (`added_columns`, `removed_columns`), not cell changes.
5. Cell equality: `None` equals only `None`; booleans only booleans; numbers
   within a relative tolerance of 1e-9 or an absolute one of 1e-12 (so
   `0.1 + 0.2` equals `0.3`); everything else exactly.
6. Output order: rows of the newer table (added and modified) in file order,
   then removed rows in the order of the older table.

Not in the MVP: detecting that a key itself was renamed (it appears as one
`REMOVED` plus one `ADDED`) and detecting moved rows (order is ignored on
purpose).

## 8. Storage

One SQLite file (default `project.exactly` in the working directory, `--db` to
change). Standard library `sqlite3`, parameterized queries only.

```sql
CREATE TABLE dataset (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    key_columns TEXT NOT NULL            -- JSON array of column names
);

CREATE TABLE snapshot (
    id          INTEGER PRIMARY KEY,
    dataset_id  INTEGER NOT NULL REFERENCES dataset(id),
    seq         INTEGER NOT NULL,        -- 1, 2, 3 ... per dataset
    taken_at    TEXT NOT NULL,           -- UTC, ISO 8601
    label       TEXT,
    source_name TEXT NOT NULL,           -- file name only, no path
    source_sha256 TEXT NOT NULL,         -- hash of the file bytes
    content_sha256 TEXT NOT NULL,        -- hash of the data, see 8.1
    source_size INTEGER NOT NULL,        -- bytes
    source_modified TEXT NOT NULL,       -- file system mtime, UTC
    doc_creator TEXT,                    -- properties stored inside the file
    doc_last_modified_by TEXT,
    doc_created TEXT,
    doc_modified TEXT,
    doc_title   TEXT,
    doc_keywords TEXT,                   -- the "tags" field
    columns     TEXT NOT NULL,           -- JSON array, in file order
    UNIQUE (dataset_id, seq)
);

CREATE TABLE snapshot_row (
    snapshot_id INTEGER NOT NULL REFERENCES snapshot(id),
    row_no      INTEGER NOT NULL,        -- 1-based position among the data rows
    row_key     TEXT NOT NULL,           -- JSON array of key values (not unique)
    cells       TEXT NOT NULL,           -- JSON array, same order as columns
    PRIMARY KEY (snapshot_id, row_no)
);
CREATE INDEX idx_snapshot_row_key ON snapshot_row (snapshot_id, row_key);

CREATE TABLE schema_version (version INTEGER NOT NULL);
```

Decisions:

- **Full snapshots, not deltas.** Simpler and robust; a diff is computed on
  demand. For tables of a few thousand rows over some years the size is
  negligible. Revisit only if real files prove otherwise.
- Storing data whose `content_sha256` equals the latest snapshot's is refused
  unless `--force`. The message says whether the file is byte-identical or
  was only saved again.
- Changes are not stored, they are always derived. No second source of truth.
- `schema_version` allows later migrations without guessing. A database with
  another version is refused with a clear message. Version 2 is upgraded to
  3 by writing commands (15.5.3); version 3 adds the `definition` table
  (`id`, `body` JSON unique, `created_at`) and `snapshot.definition_id`.
- `row_key` is deliberately not unique: rows with a blank or duplicated key
  are stored as they are, so no data is lost, and excluded only when
  comparing.
- Values are stored as JSON, so numbers, booleans, text and blanks keep their
  type. This is why `history 10042` looks up both the number and the text.
- Adding a snapshot is one transaction: nothing is written if any check fails.
- Read commands never create a database; a typo in `--db` is an error.
- A file that is not an EXACTLY database (other SQLite file, junk, empty
  file) is rejected, never modified.
- Schema version is 2. Databases of version 1 (development builds before the
  first release) are refused with an explicit message, not migrated.
- The dataset's key columns are fixed when it is created. Later snapshots
  must use the same key (or omit `--key` to reuse it); another key needs
  another `--dataset` name.

### 8.1 Fingerprints and provenance

Three kinds of information identify and describe a snapshot's source:

- **File hash** (`source_sha256`): SHA-256 of the bytes. Changes whenever the
  workbook is saved again, even without edits, so it only proves "this exact
  file".
- **Content hash** (`content_sha256`, `domain/fingerprint.py`): SHA-256 over
  the normalized data. Row order and column order are ignored, values keep
  their type, duplicate rows count. Equal content hashes mean the diff would
  show no differences (the differ's float tolerance does not apply to the
  hash, which is stricter). This is what detects "saved again, nothing
  changed".
- **Provenance**, stored as information, never as proof:
  - *Document properties* read from the file: creator, last modified by,
    created, modified, title, keywords. These are what Windows Explorer shows
    as author, dates and tags. They travel with the file, but anyone can edit
    or blank them.
  - *File system facts* at snapshot time: size and modification time. Copying
    a file often resets the modification time.

Not stored: the file owner (needs Windows-specific code or an extra
dependency, and changes when a file is copied) and the folder path.

Privacy: author names are personal data. `snapshot --no-author` leaves
`creator` and `last modified by` out. The database is a plain local file; keep
it as protected as the workbooks themselves.

## 9. Command line

```text
exactly define FILE   [--sheet NAME] [--header-row N] [--range A1:AB] [--name N]
                      [--output FILE]       # suggest a definition (JSON)
exactly snapshot FILE --key COL [--key COL ...] [--sheet NAME] [--dataset NAME]
                      [--label TEXT] [--header-row N] [--range A1:AB] [--db PATH]
                      [--force] [--no-author] [--definition FILE [--table ID]]
exactly log           [--dataset NAME] [--db PATH] [--details]
exactly diff A B      A, B = snapshot numbers  -> uses the database
exactly diff A.xlsx B.xlsx --key COL ...        -> no database  (implemented)
                      [--sheet NAME] [--header-row N] [--range A1:AB]
                      [--definition FILE [--table ID]] [--output PATH]
                      [--exit-code] [--format text|html]
                      (default: html if --output ends in .html, else text)
exactly history KEY   [--dataset NAME] [--db PATH]   # all changes of one row
```

- `--key` is repeated for a composite key (`--key A --key B`), so column
  names may contain commas.
- Dataset name defaults to the file stem.
- Global options: `--version`, `-v` / `-vv`, `--log-file PATH`. `-v` and
  `--log-file` work before and after the command name.
- Reports go to stdout, or to a UTF-8 file with `--output`. Console output
  never crashes on characters the console code page cannot show; they are
  replaced.
- Exit codes: `0` ok, `1` changes found (only for `diff --exit-code`),
  `2` usage or input error, `3` database error, `4` unexpected error,
  `5` project is locked, `6` a batch run had failing entries, `130` interrupted. Errors go to stderr as one clear line; see 5.1.

## 10. Excel compatibility

The tool never starts Excel and never uses COM, so the installed Office
version is irrelevant. What matters is the file.

- **Baseline Excel 2010.** Files are Office Open XML (`.xlsx`, `.xlsm`),
  readable by `openpyxl`. Test fixtures are produced to mimic 2010 output
  (shared strings, 1900 date system, cached formula values).
- **Excel 2013 to 365.** Same container format. Newer features (dynamic
  arrays, `XLOOKUP`, ...) matter only through their cached values, which
  are read normally. Newer features that `openpyxl` cannot read (some
  charts, slicers, ...) are ignored because only cell values are used.
- **Not supported:** legacy `.xls` (BIFF8), `.xlsb`, password-protected
  files, ODS. Input is rejected with a clear message. Revisit `.xls` after
  the MVP if it is actually needed (`xlrd` would be the candidate).
- Files currently open in Excel may be locked on Windows. The reader reads
  the file into memory in one go, so it works whenever the operating system
  allows reading; otherwise it reports that the file is locked.
- Password-protected workbooks (an OLE container instead of a zip) are
  recognized and rejected with a clear message.

## 11. Packaging

- Build with Nuitka and **Python 3.8 (64-bit)** with a C compiler (MinGW64,
  downloaded by Nuitka on first use if `--assume-yes-for-downloads`):

  ```text
  python -m nuitka --onefile --assume-yes-for-downloads --output-dir=dist exactly
  ```

  Entry point is the `exactly` package (`__main__.py`).
- Result: one `exactly.exe`, no Python or Office on the target machine.
- **Windows 7 is a hard requirement.** The executable bundles the Python
  runtime, so the Python version decides the minimum OS. 3.8 is the last
  release that supports Windows 7; 3.9 and newer do not start there. The
  build must therefore be made with 3.8, not just tested with it.
  Python 3.8 is end-of-life: acceptable for an offline local tool, but do
  not add network features without revisiting this.
- **Python is only needed on the build machine, never on the Windows 7
  target.** The 3.8 installer refuses to run on a Windows 7 that lacks all
  updates, but that is irrelevant for the target: it only has to run the
  finished `exactly.exe`. Build on Windows 10/11 (or any machine where
  3.8 installs) and copy the exe over.
- Whether the exe starts on a Windows 7 SP1 machine depends on the Universal
  C Runtime (KB2999226). A missing `api-ms-win-crt-*.dll` error at start
  means it is absent. Unverified: whether Nuitka bundles these DLLs
  itself. If target machines cannot be updated, M0/M9 must prove the exe
  runs on a Windows 7 SP1 without that update, or bundle the UCRT DLLs.
- If Windows Update is stuck on such a machine, the usual cause is an old
  servicing stack and missing SHA-2 support; the standalone packages
  KB4490628 and KB4474419 from the Microsoft Update Catalog normally fix it.
- The final smoke test must run on a real Windows 7 machine or VM.
- Reproducibility: pin the Nuitka version used for a release in the release
  notes. Antivirus false positives on `--onefile` are a known risk; fall
  back to `--standalone` (a folder) if that happens.

### 11.1 State of M9 and how to finish it

Prepared:

- `scripts\windows\build.bat` builds `dist\exactly.exe` with
  `--onefile`, the `tk-inter` plugin (for `exactly gui`, needs tkinter in
  the build Python, which the normal Windows installer includes) and
  Windows version information taken from `VERSION`.
- `scripts\windows\smoke_test.bat [exe]` and `scripts/smoke_test.sh [exe]`
  run the whole flow with the files in `sample/`: version, define,
  snapshot (twice, and a refused repeat), log, diff with exit code and HTML
  report, export-definition, compact, catalog add/update/compare, and a
  locked project (exit code 5). Each step checks its exit code. The shell
  version was run against `python -m exactly` on Linux and passes; the batch
  version was run on Windows against the build and passed (which build, onefile or
  the `dev-build` folder, was not recorded).

Verified by the user on Windows 7 SP1 (a VM), by hand: the build, the smoke test
and the GUI; the user reports that the open points of this section (which build
was tested, the Universal C Runtime update KB2999226 and the antivirus
behaviour of `--onefile`) are resolved. The details were not recorded here, so
for a release note one sentence is enough: built with Nuitka (version to be
copied from the build log) and Python 3.8, tested on Windows 7 SP1.

The window program has no console: `build.bat` makes a second executable,
`exactly-gui.exe`, from the root script `exactly_gui.py` with
`--windows-console-mode=disable`; `exactly.exe` stays a console program because a
program without a console loses output and exit codes (smoke tests, Task Scheduler).
`exactly/gui_entry.py` is the entry of the windowless program (also
`pythonw -m exactly.gui_entry`): it replaces the missing standard streams with a
small capture, runs the normal `gui` command, and shows the captured text in a message
box only when it matters (a failure, or `--help` / `--version`), so a problem is never
silent. The import of the command line is late, so an import problem is shown too.
`run-gui.bat`, `gui.bat`, the shortcut and `run-gui.vbs` start it without a console.
Batch files and `.vbs` are kept with CRLF (`.gitattributes`). The fallback for antivirus
trouble with `--onefile` is `--standalone` (`dev-build.bat` builds that).

Steps: run `install.bat`, `build.bat`, then `smoke_test.bat` on the build
machine; copy `dist\exactly.exe` and the `sample` folder to the Windows 7
machine and run `smoke_test.bat dist\exactly.exe` there. Record the Nuitka
version used in the release notes.

## 12. Conventions

- **Python 3.8 is the language level** (Windows 7 support). Every module
  starts with `from __future__ import annotations`, so annotations may use
  `str | None` and `list[int]`. This only works in annotations: anything
  evaluated at runtime (type aliases, `isinstance`, `cast`, dataclass
  field defaults, `TypedDict` bodies) must use `typing.Optional`,
  `typing.Union`, `typing.List` and friends.
- Forbidden because they need newer than 3.8: `match`, parenthesized
  multi-item `with`, `dict | dict`, `str.removeprefix/removesuffix`,
  `functools.cache`, `zoneinfo`, `zip(strict=True)`, `@dataclass(slots=True,
  kw_only=True)`, `list[int]` outside annotations, `math.lcm`. `ruff` with
  `target-version = "py38"` catches most of these.
- Code is also run through the test suite on Python 3.12 when available, to
  keep an easy upgrade path once Windows 7 is dropped. 3.8 is authoritative.
- PEP 8, PEP 484 typing. Full type hints on all functions; `mypy --strict`
  clean.
- Google-style docstrings on every public module, class and function.
- `ruff` for lint and formatting (configuration in `pyproject.toml`).
- Standard library `logging`, not `print`, except in `cli.py` output.
- Paths via `pathlib`. Text I/O always with explicit `encoding="utf-8"`.
- Tests with `pytest`: pure modules tested directly; reader tested against
  small fixtures in `tests/data`; store tested against a temporary database.

## 13. Milestones

| # | Result | Done when |
| --- | --- | --- |
| M0 | Skeleton + Windows 7 proof | Package, tests and lint run; `exactly --version` works; a Nuitka `--onefile` build made with Python 3.8 starts on a Windows 7 machine. |
| M1 | Reader | A fixture workbook becomes a normalized `Table`; edge cases covered (dates, empty cells, duplicate keys). |
| M2 | Differ + text report | `exactly diff old.xlsx new.xlsx --key ID` prints added, removed, modified. This is the first demo. **Done.** |
| M3 | Store | `snapshot`, `log`, `diff 1 2`, `history` work against SQLite. **Done.** |
| M4 | HTML report | Self-contained HTML file (no scripts, no external resources), highlights changed cells. **Done.** |
| M5 | Definition | A definition (table range, column types, key, ignored columns) can be inferred, saved as JSON and used by `snapshot` and `diff`. See section 15. **Done** (stored definition: M6; per-column tolerance and case options: later). |
| M6 | Project | The database file is the project: definition stored with the snapshots, safe saving with backups, lock file. See section 15.5. **Done** (see 15.5.3). |
| M7 | Catalog + batch | Registered workbooks and their projects; `update` and `compare` run for all of them unattended. See section 16. **Done** (see 16.7). |
| M8 | GUI | Versions, catalog, definition editor, settings and report viewer on top of the same services (tkinter). See section 15.6. **Done** (see 15.6.1 and 16.8); tried by the user on Windows (works well, one start-up crash on 3.8 was found and fixed). |
| M9 | Packaging | `exactly.exe` built by Nuitka, smoke-tested on a clean Windows machine (was M5). **Done** (reported by the user): build, smoke test and the GUI were run by hand on Windows 7 SP1 (VM); the UCRT update and antivirus questions are reported as resolved (see 11.1). |

## 14. Risks and open questions

- **Key quality.** The whole approach depends on a stable unique key.
  Mitigation: strict key validation with a clear report. Question: do the
  real tables have such a column, or does a composite key have to be built?
- **Multiple tables per sheet or merged header cells.** Not handled; the
  MVP expects one rectangular table. Collect real examples first.
- **Formulas.** Only cached values are compared. A changed formula with the
  same result is invisible. Columns whose cells are formulas are marked
  (`Table.formula_columns`, `ƒ` in the GUI, a line in the reports) so a reader knows
  the value is a result. `infrastructure/formulas.py` finds them by streaming the sheet's
  XML for `<f>` elements (after a fast byte check that skips sheets without any), within the
  first 5,000 data rows; it never fails the read. The set is stored per version
  (`snapshot.formula_columns`, additive), compared nowhere and not part of the content hash.
  Measured on 50,000 rows by 30 columns: +0.5 s over an 11 to 17 s read.
- **Large files.** Measured on Linux, Python 3.8, with synthetic tables of 100,000
  rows and 30 columns (a 20 MB `.xlsx`, `scripts/make_big_sample.py`):
  reading and storing one snapshot takes about 35 s and 210 MB of memory
  (about 80 % of the time is openpyxl parsing; 10,000 rows take 3.5 s);
  comparing two snapshots with about 1 % changed rows takes 3 s and 370 MB;
  `log`, `history` and `compact` take under 1.2 s. Comparing two files whose
  rows all differ is the worst case: 20 s and 2.2 GB for the HTML report
  (a 266 MB file), so a report of "everything changed" is not practical.
  Storage grows by about 31 MB per snapshot of such a table (every snapshot is
  stored in full), so yearly or monthly versions of very large tables need
  disk space; storing only the changed rows is a possible later optimization.
  The GUI does slow work (reading workbooks, storing versions, comparing,
  batch updates) on a helper thread (`gui/tasks.py`, `run_blocking`): the window
  keeps responding, and after 0.3 s a small modal window with a progress bar
  blocks other input until the work is done.
- **Privacy.** The database contains the full table contents. It is a local
  file and is excluded in `.gitignore`; sample data in `tests/data` must be
  synthetic.
- **Python 3.8 end-of-life.** No security fixes. Fine for an offline tool
  that only reads local files; revisit if the Windows 7 requirement goes
  away (then move to a supported Python).
- **Windows 7 build and tooling.** Some tools (recent mypy, pytest) no
  longer run on 3.8, so development pins older versions in
  `requirements-dev.txt`. Nuitka on 3.8 needs verification in M0, before any
  other work depends on it.
- **License** is undecided.

## 15. Definitions, types and the project file (design for M5 to M8)

Status: **implemented in M7** except for the points listed in 16.7. Written down before any code, so the data model is
settled first and the GUI becomes a thin layer on top of it.

### 15.1 Why

Real tables (for example an HR sheet with 28 columns) need more than
`--key`:

- Some columns change on their own (a "current date" or "age" column), which
  buries real changes in noise.
- Identifiers such as tax or social security numbers must stay text, while
  amounts must compare as numbers.
- Some columns are sensitive and should not be stored at all.
- A workbook can hold several tables, and a table is often only part of a
  sheet.

A **definition** answers these once, in a file, instead of in command line
options on every run.

### 15.2 Definition model

A definition describes one or more tables. It is plain JSON (standard
library only, readable, diff-able, easy for a GUI to read and write):

```json
{
  "format": 1,
  "name": "HR",
  "tables": [
    {
      "id": "hr",
      "source": { "sheet": "Munka1", "header_row": 1, "range": "A1:AB" },
      "columns": [
        { "name": "Adóazonosító jel", "type": "text",    "role": "key" },
        { "name": "Alapbér",          "type": "integer", "role": "data" },
        { "name": "Aktuális dátum",   "type": "date",    "role": "ignore" },
        { "name": "TAJ-szám",         "type": "text",    "role": "exclude" }
      ]
    }
  ]
}
```

- **source**: sheet, header row and range. The range may be open-ended
  (`A1:AB` = to the last non-empty row). Without a range the whole used area
  is taken, as today. Header names pass through `normalize_name` (see
  section 6).
- **Matching** is by column name. Columns missing from the definition are
  reported as new columns and treated as `mixed` / `data` until the
  definition is updated. A defined column missing from the file is reported
  as removed.
- **role** is one of:

| Role | Stored | Compared | Typical use |
| --- | --- | --- | --- |
| `key` | yes | identifies the row | tax id, order id |
| `data` | yes | yes | default |
| `ignore` | yes | no | volatile columns such as "current date" |
| `exclude` | no | no | sensitive data that must not enter the database |

  `ignore` is applied when comparing, so it can be changed later and applies
  to old snapshots too. `exclude` is applied when storing and cannot be
  undone for snapshots already taken.
- **Row name** (`label`, a list of column names on the table) and **searched**
  (`searchable: false` on a column, written only when false) are display and search
  settings. A key such as `E004` says little, so the values of the label columns
  (`domain/labels.py`, joined with " · ") are shown with it: `Dénes Tóth · Finance (Id="E004")`
  in Changes, the chart's key list and legend, and the text and HTML reports. They are read
  from the dataset's *current* definition, not from the one a snapshot was taken with, so
  changing them applies to old versions too and needs no new snapshot. A label column cannot be
  excluded. A search text without a chosen column looks in all columns except the ones with
  `searchable: false`; with a chosen column it looks only there (Search page, and the search box of
  Changes, which can only see the columns that changed).
- **Per-column options** (`tolerance` for decimals, `ignore_case` for text)
  are not part of the format yet; the reader rejects unknown keys, so adding
  them later is a deliberate format change.

### 15.3 Types

| Type | Meaning | Conversion when reading |
| --- | --- | --- |
| `text` | any text; identifiers | numbers become text without a trailing `.0` |
| `integer` | whole numbers | integral numbers; text of digits only |
| `decimal` | numbers with decimals | numbers; compared with the existing tolerance |
| `date` | calendar date | dates and date-times (time dropped); ISO text |
| `datetime` | date and time | dates and date-times; ISO text |
| `boolean` | true or false | booleans |
| `mixed` | anything; **default** | no conversion, strict as today |

Rules:

- A value that cannot be converted is **kept as it is** and counted. The
  run logs a warning with the column and the number of rows; nothing is
  silently dropped or guessed.
- Empty cells stay empty for every type.
- Conversion happens before storing, so the database holds converted values.
  The type also settles the known weakness that a key `1` and `"1"` differ:
  with `type: text` both become `"1"`.
- No locale guessing (decimal comma, dotted dates). Text that is not clean
  stays unconverted and is reported; a per-column `decimal_separator` may be
  added later if real files need it.
- `mixed` columns are stored in JSON like any other value. Per row, the
  store already keeps all cells as one JSON array, which keeps types
  (`1`, `"1"`, `true`). A row stored as a JSON object keyed by column name
  was considered; it would survive column reordering, but the current array
  plus the column list per snapshot does the same, so it stays.

### 15.4 Suggesting a definition

`exactly define FILE` reads the table and proposes a definition, which the
user edits. The suggestion is a function of the values only (pure, in
`domain`, tested without Excel):

1. Classify every non-empty cell: integer, decimal, boolean, date,
   date-time, text.
2. One class only gives that type. Integer plus decimal gives `decimal`.
   Anything else gives `mixed`, with the share of the majority class as
   confidence.
3. Digit-only text, or numbers that look like identifiers (more than 9
   digits, or text with leading zeros), are suggested as `text`.
4. Key candidates reuse `key_candidates` (unique, non-empty columns).
5. **Volatile columns**: a date column whose value is identical in every row
   and close to the file's modification date is suggested as `ignore`.
6. Each suggestion carries a reason and sample values, so the user (and the
   GUI) can see why.

Done (see section 14, Formulas): columns that hold formulas are flagged, by scanning the
sheet's XML rather than reading the sheet a second time without `data_only`.

Command line (M5):

```text
exactly define data.xlsx [--sheet NAME] [--range A1:AB] [--output def.json]
exactly snapshot data.xlsx --definition def.json     # key etc. from the file
exactly diff old.xlsx new.xlsx --definition def.json
exactly diff 1 2                                      # uses the stored definition
```

`--key` keeps working for quick use; a definition replaces it.

### 15.4.1 What M5 implements

- Modules: `domain/definition.py` (model, range parsing, validation, dict
  conversion), `domain/convert.py` (types, excluded columns, problem report),
  `domain/suggest.py` (suggestion), `infrastructure/definition_io.py` (JSON
  file), `services/definitions.py` (layout resolution, applying and logging).
  The reader takes an optional `CellRange`.
- `--sheet`, `--header-row` and `--range` given on the command line win over
  the definition's `source`.
- The default dataset name is the definition's table id (not the file name),
  so monthly files with different names land in one dataset.
- A key chosen by `define` only when exactly one column qualifies (text or
  whole numbers, filled, unique); otherwise the candidates are listed.
- Since M6 the definition is stored with every snapshot, so `diff 1 2` leaves
  ignored columns out by itself; `--definition` overrides it.

### 15.5 Storage and the project file (M6)

- Schema version 3: a `definition` table (id, JSON, created) and
  `snapshot.definition_id`. Every snapshot remembers the definition it was
  taken with, so history stays reproducible.
- Changing a definition affects **new snapshots**. Stored values were
  converted when they were taken. Comparing two snapshots with different
  definitions logs a warning (types or key may differ); `ignore` roles come
  from the newer snapshot's definition.
- The content hash (section 8.1) is computed over columns that are
  neither `ignore` nor `exclude`, so a changing "current date" column no
  longer makes identical data look new.
- **Project file: the database is the project (decided).** One SQLite file
  holds the definition(s) and all snapshots, so it can be reopened and
  moved as a unit. No unpacking, atomic transactions.
  `exactly definition export/import` exchanges the definition as JSON for
  sharing. A ZIP container (manifest, `definition.json`, `project.exactly`) is
  **postponed**; it can be added later as an export of the project, for
  example when attachments or reports should travel with the history.
  Default extension for new projects: `.exactly` (any path still works).

### 15.5.1 Saving safely and backups

SQLite already makes every write a transaction: a snapshot is stored
completely or not at all, also when the program or the machine dies. That
covers the normal flow (`snapshot`, `update`), so those do **not** copy the
whole file. A temporary file plus replace is used where the whole file is
rewritten or where a mistake would be expensive:

- **Backup before risky operations**: schema migration, compacting
  (`VACUUM`), bulk deletion and importing a definition. The backup is made
  with SQLite's online backup API (`sqlite3.Connection.backup`), which gives a
  consistent copy even while the file is open.
- **Rotation**: `project.exactly.bak1` (newest) to `.bakN`. How many are kept
  is configuration: `backups_keep`, default 3, `0` turns backups off.
  Older ones are deleted only after the new backup was written completely.
- **Finalizing**: whole-file operations write `project.exactly.tmp` next to
  the project, check it (`PRAGMA integrity_check`), rotate the backups and
  only then `os.replace` it over the project (atomic on the same volume). A
  leftover `.tmp` after a crash is never used; it is reported and may be
  deleted.
- **GUI editing**: the definition is edited in memory and written in one
  transaction when the user presses Save, so "discard changes" needs no copy
  of the file. Copying a large database to a working file on every open is
  avoided on purpose.

### 15.5.2 Lock file

`project.exactly.lock` is an **advisory flag** that a work session is open.
It does not replace SQLite's own locking; it tells people and programs that
something longer than one transaction is going on.

- Content (JSON): process id, host name, user, start time, program version
  and what is running (`gui`, `update`, ...).
- Created atomically (`O_CREAT | O_EXCL`), removed on normal exit, on
  Ctrl+C and by an exit handler. A crash leaves it behind.
- **Taken by**: the GUI while a project is open, and writing batch runs
  (`update`) for their duration. Read-only commands (`log`, `diff`,
  `history`) do not need it and ignore it.
- **Found existing**: if the host is this machine and the process id is not
  running, the lock is **stale** and is replaced with a warning. Otherwise
  the command stops with a clear message naming user, host and start time;
  `--break-lock` overrides it explicitly. On a network share the process id
  cannot be checked, so the message is shown and the user decides.
- New exit code 5: "project is locked".

### 15.5.3 What M6 implements

- Schema version 3 as described above. A version 2 file is upgraded by
  writing commands (`snapshot`, `compact`) after a backup; read-only commands
  refuse it with a message instead of modifying it.
- Identical definitions are stored once (`definition.body` is unique);
  `diff 1 2` uses the newer snapshot's stored definition and warns if the two
  snapshots were taken with different ones.
- `exactly compact`: upgrade, then `VACUUM INTO` a `.tmp` file, integrity
  check, backup of the old file, `os.replace`. `--backups N` (or the
  environment variable `EXACTLY_BACKUPS`, default 3) sets the number of
  copies, 0 turns them off. Needs SQLite 3.27+ (Python 3.8 on Windows ships 3.31).
- `exactly export-definition OUTPUT [--snapshot N]` writes the stored
  definition as JSON. There is no separate import command: `--definition FILE`
  on `snapshot` already imports a definition, and it is stored with that
  snapshot.
- Lock file `<project>.lock` as in 15.5.2, taken by `snapshot` and `compact`,
  exit code 5, `--break-lock`. Stale detection uses the process id; the
  Windows branch (Win32 `OpenProcess`) is written but not yet run on Windows.
- Default project file name: `project.exactly`.
- Not done: bulk deletion (does not exist yet), lock for `update` (M7) and the
  GUI (M8).

### 15.6 GUI (M8)

- **Toolkit: tkinter / ttk.** It ships with Python 3.8, is supported by the
  Nuitka tk-inter plugin and runs on Windows 7. Not chosen: PySide6 (needs
  Python 3.9+, no Windows 7) and PyQt5 (heavy executable, GPL).
- **Layering:** a `gui` package next to `cli`, both calling `services`. No
  logic in widgets: type suggestion, definition validation and conversion
  live in `domain` and `services`, tested without a display.
- **Screens** (as built, see 15.6.1): a *Versions* tab (the versions of a
  project and what changed in each), a *Catalog* tab (index of projects and the
  workbooks tracked in them, section 16.8), a *Log* tab and two dialogs: the column
  editor (sheet, range, type and role per column on a preview) and the list
  for adding many versions at once. A *Settings* dialog holds general
  behaviour.
- The CLI stays complete; the GUI is a convenience, not the only way in.

### 15.6.1 What the GUI implements

`exactly gui [FILE] [--project PATH]` opens one window. The first design
(a "Definition" tab and a "Project" tab) was replaced after trying it: it
asked the user to open the editor by hand and handled one file at a time. The
current design is built around the project.

- **Versions tab.** *Add versions...* takes any number of workbooks, orders
  them by the date each file was saved and labels them with that date (the
  time is added for files of the same day, or always via Settings). The order,
  labels and dataset name can be changed in the list before storing. The
  columns dialog (sheet, header row, range, type and role per column with the
  reason and samples of each suggestion, values that do not fit, preview) opens
  for a new dataset and on request ("Check the columns first") for an existing
  one; the key column must be chosen (*Use as key*). *Definition...* changes the
  definition for the next versions of a dataset (kept while the program runs).
  The list shows every stored version; the right side shows what changed in the
  selected one compared with the previous, or between two selected versions,
  with the HTML report opened in the browser or saved. A stored definition can
  be exported. One bad file does not stop the others; the result is
  summarized.
  The list is the whole tab; the changes of a version open in a modal window
  (*Show changes*, or a double-click) so they take no room otherwise. *Rename*
  gives a stored version another name (only the label changes). The newest
  version of each dataset is marked as the current one.
- **Chart.** *Chart...* opens a time chart of one numeric column of the
  selected dataset: the value of every key (for example every person) in every
  version, one curve per key, or the average or sum of the chosen keys. The x
  axis is the date the workbooks were saved, or just the version number. Keys
  are chosen from a searchable list (*Biggest changes*, *Changed*, *All shown*,
  *None*; the ten that moved most are chosen at the start); at most 200 curves
  are drawn, legend up to 12, and the value under the mouse is shown. The chart
  can be saved as SVG (no extra library; the same scene as on screen) and its
  numbers as CSV. The data comes from `services/series.py` (only the one cell
  per row is read, so it is cheap on large snapshots), the geometry from
  `gui/chart.py`, both without widgets; only numbers count (text, empty cells and
  booleans leave a gap in the curve). No plotting library is used: matplotlib
  would add tens of megabytes to the Windows 7 build.
- **Current workbook.** Above the list: the workbook you keep working in for
  the selected dataset (the dataset's tracked catalog entry, section 16.8) with
  its state (up to date, changed, missing), checked every 5 seconds while the
  window is open with the cheap size-and-time test. *Update now* stores a new
  version if it changed; *Set current...* chooses another file (it is compared
  with the stored versions first). Adding versions makes the newest file of the
  batch the current one.

- **Changes view** (in the modal window). A summary line (added, removed, modified rows and cells,
  unchanged), notes on new, removed and not compared columns, and a table of
  the changed rows with colours; a row is opened to show its cells (column,
  before, after). Filters for the kind of change and a search over keys,
  columns and values. At most 1500 rows are shown (a note says so); the HTML
  report has everything. A switch shows the plain text report instead (made on
  demand). The rows are built in `gui/changes.py` without widgets.
- **Saved or not.** Storing versions writes to the project at once. What can be
  waiting is a definition changed with *Definition...*: the status line shows
  "Everything is saved" or "Not saved: definition of ...", the window title gets
  a `*`, *Save* (or Ctrl+S) writes it into the project without a new version,
  adding versions stores it with them, and closing the window asks first. In the
  project the saved definition is the row of `dataset_definition` (dataset ->
  definition); the next snapshot uses it, a newer snapshot replaces it, and
  earlier snapshots keep the definition they were taken with. The table is
  added to a version 3 project the first time a writing command opens it
  (older programs ignore it); read-only commands work without it.
- **Backups.** *Backups...* lists the copies next to the project
  (`<project>.bak1`, newest first) with date, size, number of versions in it and a
  check (`ok` / `damaged`, read-only quick check). *Back up now* makes one
  (at least one is kept even if the setting is 0), *Restore* replaces the project
  with the selected copy after a confirmation (the backup is checked first and
  stays; the project it replaces is kept as `<project>.before-restore`),
  *Delete* removes a copy, *Check project* tests the project file, *Open folder*
  shows it. Restore, backup and the write commands use the project lock. The
  setting *Make a backup copy before storing new versions* (off by default,
  because the copy of a large project takes time) makes one before each batch.
  Logic: `services/backups.py`.
- **Log tab.** The program's own log for this session (what was opened, stored,
  compared, warnings, and errors with their details), collected by a logging
  handler (`gui/logbuffer.py`) from every thread; level filter, follow, copy and
  save. It is the first place to look when something goes wrong, and what to
  attach to a bug report.
- **Catalog tab and Settings.** See 16.8.
- **Layering.** `gui/editor.py`, `gui/project.py`, `gui/workflow.py` (ordering,
  labels, storing a batch) and `gui/catalog.py` hold state and call the
  services; they need no display and are tested. `gui/app.py`,
  `gui/dialogs.py`, `gui/catalog_panel.py` and `gui/settings_dialog.py` are
  only widgets and event wiring. Errors become message boxes, never a crash.
- **Slow work.** Reading, storing, comparing and batch runs go through
  `run_blocking`, which keeps calling code linear (result or error is returned
  to the caller) while the event loop keeps running; see section 14.
- **Look.** Only built-in ttk themes (`vista` on Windows, `clam` elsewhere),
  larger fonts and row heights. A theme package was not used: it would add
  data files to the Nuitka build, which is a risk on Windows 7. Dialog
  buttons are laid out first so they stay visible on small screens.
- `tkinter` is imported lazily; without it (or without a display) the
  command stops with an error and the rest of the program is unaffected.
- **Not done:** a lock held for the whole GUI session (writes take the normal
  short lock), confirmation for `exclude`, editing several tables of one
  definition, drag and drop, showing the history of one row or the stored file
  properties, compacting from the window, a translated interface (English only). The window has been
  tried under Python 3.10 / Tk 8.6 on Linux and, by the user, on Windows 7 with
  Python 3.8 (works well; the one start-up crash found there was fixed and is
  now covered by an import test). The Python 3.8 test environment on Linux has
  no tkinter, so widgets are not covered by automated tests, only the logic.

### 15.6.4 Several sheets in one workbook

A version is a (workbook, sheet). `snapshot.sheet` stores the sheet (an additive
column: added on a writing open, read paths use `NULL` when it is missing, no schema
version change); `take_snapshot` records the sheet that was read, also when none was
named. The add dialog has three modes (`AddRequest.mode`):

- `file` (default, unchanged): one workbook = one version of one table; optionally a
  chosen sheet (else the definition's, else the first).
- `tables`: every ticked sheet is a dataset `<dataset> / <sheet>`; each file adds one
  version to each; one definition dialog per sheet.
- `sheets`: the ticked sheets of one workbook are the versions of one dataset
  (`plan_sheet_versions`: label = sheet name, ordered by the names when all are dates,
  else file order). The stored definition has no sheet; every version names its own.
  The catalog entry gets `mode = "sheets"`: a changed file is not read as one more
  version (that would only give its first sheet) but `services/sheets.new_sheets` lists
  the sheets whose name is not yet a stored `snapshot.sheet`, and each of them is stored
  as the next version (`batch._update_sheets`). Edited old tabs are not noticed, and a
  new tab whose data equals the latest version is skipped. `dataset_mode` tells the mode
  of an existing dataset (the same file content stored from several sheets), which
  "Set current..." uses.

The catalog allows one entry per (workbook, dataset) (unique index on `source_path` and
the dataset; schema version 3 with the entry `mode` column, upgraded from 2 by rebuilding
the table), so each table
of a workbook is checked and updated separately. "Track another sheet..." (Catalog tab)
adds the sheets that no entry of the project reads yet (`ProjectIndex.untracked_sheets`,
the sheet of an entry being its definition's, else the workbook's first) through the same
`tables` flow as the add dialog.

### 15.6.3 Window layout

`gui/shell.py` has the building blocks: `Sidebar` (section buttons, open project),
`Page` (title, hint, content, and `show_empty` for a message with buttons) and `Steps`
(the clickable four-step guide). `gui/app.py` keeps one `Page` per section in a stack
and builds the menu bar. Entering a page calls a hook (`_enter_changes`, `_enter_search`,
`_enter_chart`, catalog refresh) that fills it for the selected dataset; a context key
(project, dataset, version numbers) avoids recomputing when nothing changed. Changes,
search and chart are embedded panels (`changes_page.py`, `search_panel.py`,
`chart_panel.py`), not windows; only editors and short questions stay modal. The status bar
(`statusbar.py`, rules in `lamp.py`) gets its events from `tasks.run_blocking` (a listener for
start, step and end), from `common.guarded` (errors), from `App._say` and from a poll of the
log buffer for warnings logged by helper threads; widgets are only touched on the window's
thread. Deleting a dataset (`services.project.purge_dataset`, `SnapshotStore.delete_dataset`) removes its
snapshots, rows, saved definition and unused stored definitions in one transaction, after a
backup copy (`backup_now`) and under the project lock, then VACUUMs; the GUI asks for the name
to be typed, ends the following of the dataset's workbooks and never touches the workbooks.
Project sections are greyed out through `Sidebar.set_enabled`, but stay clickable so a
message can say why. Built-in
tkinter widgets only. Note: the option `*Font` set in `apply_style` overrides the
font of ttk styles, so headings that must be larger get an explicit `font=`.

### 15.6.2 Row filters

`domain/filters.py` (pure) holds a `Filter`: conditions (`column`, `op`, values,
`negate`) joined by `AND` / `OR` without brackets, plus a `negate` for the whole
filter. `AND` binds tighter than `OR`, so the filter is an OR of AND-groups; this
gives several levels without a query language, and the GUI builds it row by row.

- Operators: equals, `>`, `>=`, `<`, `<=`, in list, in range (inclusive, either limit
  may be open), contains, is empty. "Not equal" and "not in" are the NOT box.
- Text ignores case; a cell number is compared with the typed number (decimal comma
  accepted); a typed number never matches non-numeric text; an empty cell matches only
  "is empty" (or a negated condition).
- `Filter.compile(columns, lenient)` resolves column names once (exact, else
  case-insensitive) and returns a row test. `lenient` treats a missing column as
  empty, for two versions with different columns.
- Diff: a row is shown if the new row matches, or the old row matches (so a row that
  left the filter is still reported). Rows outside the filter are not counted as
  unchanged. Ignored columns can still be used by a filter (`diff_tables(ignore=...)`).
- Chart: a key is drawn if it matches in at least one version. Search: rows of one
  version (`services/search.py`), which also lists the values of a column for the
  pick list (`ColumnValues`, most frequent first, at most 2000).
- GUI: `filter_dialog.py` (rows, pick list), `filter_bar.py` (summary line with
  Filter... / Clear), used by the changes window, the chart and `search_dialog.py`.
  Not yet: saving filters, a command line option (`--where`), brackets.
- Text search: `search_snapshot(..., text=, column=)` keeps the rows (after the filter) that
  contain the text, ignoring case, in the chosen column or in the searched columns.

### 15.7 Decisions and open points

- JSON over XML for the definition: standard library, simpler, no schema
  language needed. The file carries `format` for later migration.
- Strict (`mixed`) stays the default, so behaviour does not change for users
  without a definition.
- Open: whether `exclude` needs a confirmation in the GUI; multiple tables per sheet (ranges allow it, the
  GUI flow for it is not designed yet); a per-column `decimal_separator`.

## 16. Catalog and batch mode (design for M7)

Status: **planned**.

### 16.1 Idea

The program keeps a **catalog** of the workbooks it tracks. An entry says
"this Excel file belongs to that project (database)". With the catalog, the
program can do the routine work for all registered files in one unattended
run (for example from the Windows Task Scheduler), instead of the user
calling `snapshot` by hand for each file.

The catalog is an **index, not the source of truth**. The history lives in
the projects. If the catalog is lost, only the registrations are lost; they
can be rebuilt (16.5).

### 16.2 What an entry holds

| Field | Meaning |
| --- | --- |
| `id`, `name` | Stable id and a display name |
| `source_path` | Workbook path (full path; kept as typed and as resolved) |
| `table` | Table id inside the project's definition |
| `project_path` | The project (database) file for this workbook |
| `enabled` | Skipped by batch runs when off |
| Fingerprint of the file as last seen | Name, size, modification time, SHA-256, document properties (creator, last modified by) and, best effort, the file system **owner** |
| `last_checked`, `last_snapshot` | When it was looked at, and which snapshot it produced |
| `note` | Free text |

Notes:

- The cheap check comes first: size and modification time. Only if either
  changed is the SHA-256 computed (which reads the whole file).
- **Owner** needs platform code: on Windows through `ctypes` and the security
  API (no extra dependency), on Linux through `os.stat`. It is best effort
  and informational; it is shown, never used to decide anything, and a
  failure to read it is not an error. Like the other properties it can be
  turned off (`--no-author` also covers the owner).
- A file that moved: the entry is shown as **missing**. Looking for a file
  with the same SHA-256 in a folder offers re-linking; nothing is changed
  silently.

### 16.3 Where the catalog is stored

A small SQLite file, using the same store layer and migration approach as
projects (section 8): `catalog.db` in the user data folder
(`%APPDATA%\EXACTLY` on Windows, `~/.local/share/exactly` elsewhere). The
location can be overridden with `--catalog PATH` or the `EXACTLY_CATALOG`
environment variable, so a catalog can also live next to the program or on a
share. Read commands never create it.

### 16.4 Commands

```text
exactly catalog add FILE --project P.exactly [--definition D.json] [--name N]
exactly catalog list [--status]            # status: changed / unchanged / missing
exactly catalog edit ID [--path ..] [--project ..] [--name ..] [--enable|--disable]
exactly catalog remove ID                  # removes the registration only
exactly catalog scan FOLDER                # rebuild entries from projects found there
exactly update  [ID ... | --all] [--dry-run]
exactly compare [ID ... | --all] [--output-dir DIR]
```

- `add` creates the project if it does not exist (needs a definition or
  `--key`) and registers the file. `remove` never deletes files or history.
- **`update`**: for each enabled entry, check the fingerprint; if the file
  changed, take a snapshot into its project. Unchanged files are skipped
  (the content hash of section 8.1 also refuses identical data).
- **`compare`**: diff the latest snapshot against the previous one and write
  one report per entry (HTML or text) into `--output-dir`. `update
  --compare` does both in one run.
- **One entry never stops the others.** A missing file, a locked project or
  a bad definition is reported for that entry and the run goes on. At the
  end a summary table lists updated, unchanged, skipped and failed entries.
- **Exit codes** (for schedulers): 0 all fine, 1 changes found (with
  `--exit-code`), 3 storage error, 5 locked, 6 one or more entries failed.
- `--dry-run` only reports what would be done.
- Scheduling itself is left to the operating system (Windows Task
  Scheduler, cron); the program is only a good citizen: no prompts in batch
  mode, a log file via `--log-file`, clear exit codes.

### 16.5 Relation to the rest

- The catalog uses the services that already exist (`take_snapshot`,
  `compare_snapshots`, report formatting); batch mode is a loop with error
  isolation in `services`, not new diff logic.
- Each project still records the source path, hashes and properties of every
  snapshot (section 8.1), so `catalog scan` can rebuild entries from those.
- Catalog and project locks are separate: a batch run locks one project at
  a time, only while it writes to it.

### 16.6 Open points

- A project collects the versions of a dataset, usually from several files
  (for example one per month). In the window these are added together, ordered
  by file date (15.6.1); the catalog tracks the newest workbook of a batch
  (16.8). Tracking several workbooks of one dataset, or several datasets
  per tracked workbook, is not designed yet.
- Whether the catalog should store per-entry options that override the
  definition (probably not: the definition is the single place for that).
- Network shares and files kept open by Excel (shared reads can fail on
  Windows): the reader copies into memory, a locked file is reported for the
  entry and retried on the next run.

### 16.7 What M7 implements

- `catalog add|list|edit|remove`, `update [ID ... | --all] [--dry-run]`,
  `compare [ID ... | --all] --output-dir DIR [--format html|text] [--exit-code]`.
  `--catalog PATH` / `EXACTLY_CATALOG`, default as in 16.3. Read commands
  never create the catalog. Paths are stored absolute.
- An entry stores the definition **file** path, table id, key columns and
  dataset, not a copy of the definition (the project keeps the copy per
  snapshot, 15.5).
- `add` only registers (the workbook must exist, a new project needs a key
  or a definition key); the project is created by the first `update`.
- `update` per entry: disabled -> skipped; missing file -> failed; same size
  and time as last seen -> unchanged without reading the file; otherwise
  SHA-256; same hash, or data equal to the latest snapshot
  (`DuplicateSnapshotError`) -> unchanged; else a snapshot, and the
  fingerprint, dataset and snapshot number are stored. Because times have
  one-second resolution, the cheap check is trusted only if the file was
  already two seconds older than the last look; younger files are hashed.
- Failures (missing file, locked project, bad definition, storage) are per
  entry; the run continues and ends with exit code 6. `--dry-run` writes
  nothing (it does not even update the last-checked time).
- `compare` writes `<name>_<old>-<new>.html|txt` for the newest two snapshots
  of each entry's dataset; fewer than two is reported as skipped.
- File owner is read on POSIX systems only (`os.stat`); on Windows it stays
  empty (the Win32 security API is not implemented).
- Not done: `catalog scan`, re-linking moved files by hash (a moved file is
  reported as missing; `catalog edit --path` re-links by hand), `update
  --compare`, `catalog list` status beyond the cheap size/time check.

### 16.8 The catalog in the GUI, and user settings

In the window the catalog is the **index of projects**: every project file the
user opens or adds versions to is listed automatically (table `project` in
`catalog.db`, catalog schema version 2; version 1 files are upgraded without
losing entries). Per project the tab shows datasets, number of versions, the
newest saved-date, last use, a note and a status (`ok`, `missing`,
`unreadable`); an unreadable project never breaks the list.

Below the list are the **tracked workbooks of the selected project** (the
existing entries, filtered by project). Adding versions in the window tracks the
newest workbook of the batch automatically, using the definition stored with the
project (exported next to it as `<project>.definition.json`). "Check and update"
runs the cheap check and the batch update of section 16.4; "Make reports" writes
the latest change per workbook. A tracked workbook starts in sync: if the project
already holds the same data the entry just records its fingerprint.

User settings (`infrastructure/settings.py`, `settings.json` in `%APPDATA%\EXACTLY`
or `$XDG_CONFIG_HOME/exactly`, `EXACTLY_SETTINGS` overrides): catalog location,
backup copies, storing author names, time in automatic labels. The file is read
tolerantly (a damaged file or value means the default). The catalog location is
resolved as `--catalog` > `EXACTLY_CATALOG` > settings > user data folder, so the
command line and the window use the same catalog.
