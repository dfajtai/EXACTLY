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

One SQLite file (default `exactly.db` in the working directory, `--db` to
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
  another version is refused with a clear message; no migration exists yet.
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
exactly snapshot FILE --key COL [--key COL ...] [--sheet NAME] [--dataset NAME]
                      [--label TEXT] [--header-row N] [--db PATH] [--force]
                      [--no-author]
exactly log           [--dataset NAME] [--db PATH] [--details]
exactly diff A B      A, B = snapshot numbers  -> uses the database
exactly diff A.xlsx B.xlsx --key COL ...        -> no database  (implemented)
                      [--sheet NAME] [--header-row N] [--output PATH]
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
  `130` interrupted. Errors go to stderr as one clear line; see 5.1.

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
  itself. If target machines cannot be updated, M0/M5 must prove the exe
  runs on a Windows 7 SP1 without that update, or bundle the UCRT DLLs.
- If Windows Update is stuck on such a machine, the usual cause is an old
  servicing stack and missing SHA-2 support; the standalone packages
  KB4490628 and KB4474419 from the Microsoft Update Catalog normally fix it.
- The final smoke test must run on a real Windows 7 machine or VM.
- Reproducibility: pin the Nuitka version used for a release in the release
  notes. Antivirus false positives on `--onefile` are a known risk; fall
  back to `--standalone` (a folder) if that happens.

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
| M5 | Packaging | `exactly.exe` built by Nuitka, smoke-tested on a clean Windows machine. |

## 14. Risks and open questions

- **Key quality.** The whole approach depends on a stable unique key.
  Mitigation: strict key validation with a clear report. Question: do the
  real tables have such a column, or does a composite key have to be built?
- **Multiple tables per sheet or merged header cells.** Not handled; the
  MVP expects one rectangular table. Collect real examples first.
- **Formulas.** Only cached values are compared. A changed formula with the
  same result is invisible. Acceptable for the MVP.
- **Large files.** `read_only` mode keeps memory low; a 100k-row sheet is
  expected to be fine, not yet measured.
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
