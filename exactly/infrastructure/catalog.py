"""SQLite adapter for the catalog of tracked workbooks.

The catalog is an index, not the source of truth: the history lives in the
projects. See ARCHITECTURE.md section 16.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import sqlite3
import sys
from collections.abc import Sequence
from pathlib import Path
from types import TracebackType
from typing import Any

from exactly.domain.catalog import CatalogEntry, ProjectRecord
from exactly.errors import InputError, StorageError
from exactly.infrastructure.settings import load_settings, settings_path
from exactly.infrastructure.storage import translated

logger = logging.getLogger(__name__)

CATALOG_ENV = "EXACTLY_CATALOG"
CATALOG_VERSION = 3

_ENTRY_TABLE = """
CREATE TABLE entry (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT NOT NULL,
    source_path     TEXT NOT NULL,
    project_path    TEXT NOT NULL,
    definition_path TEXT,
    table_id        TEXT,
    key_columns     TEXT NOT NULL,
    dataset         TEXT,
    enabled         INTEGER NOT NULL,
    note            TEXT,
    size            INTEGER,
    modified_at     TEXT,
    sha256          TEXT,
    owner           TEXT,
    last_checked    TEXT,
    last_snapshot   INTEGER,
    mode            TEXT
);
"""

_ENTRY_INDEX = (
    "CREATE UNIQUE INDEX entry_source_dataset ON entry (source_path, COALESCE(dataset, ''))"
)

_SCHEMA = (
    _ENTRY_TABLE
    + _ENTRY_INDEX
    + """;
CREATE TABLE project (
    path        TEXT PRIMARY KEY,
    note        TEXT,
    added_at    TEXT,
    last_opened TEXT
);
CREATE TABLE schema_version (version INTEGER NOT NULL);
"""
)

_COLUMNS_V2 = (
    "id, name, source_path, project_path, definition_path, table_id, key_columns, dataset, "
    "enabled, note, size, modified_at, sha256, owner, last_checked, last_snapshot"
)
_COLUMNS = _COLUMNS_V2 + ", mode"

# Fields that ``CatalogStore.update`` may change.
_EDITABLE = frozenset(
    {
        "name",
        "source_path",
        "project_path",
        "definition_path",
        "table_id",
        "key_columns",
        "dataset",
        "enabled",
        "note",
        "size",
        "modified_at",
        "sha256",
        "owner",
        "last_checked",
        "last_snapshot",
    }
)


def default_catalog_path(environ: dict[str, str] | None = None) -> Path:
    r"""Return where the catalog lives unless told otherwise.

    ``EXACTLY_CATALOG`` wins, then the catalog path in the settings file; else
    the user data folder (``%APPDATA%\\EXACTLY``
    on Windows, ``$XDG_DATA_HOME/exactly`` or ``~/.local/share/exactly``).
    """
    env = dict(os.environ) if environ is None else environ
    if env.get(CATALOG_ENV):
        return Path(env[CATALOG_ENV])
    chosen = load_settings(settings_path(env)).catalog_path
    if chosen:
        return Path(chosen)
    if sys.platform == "win32" and env.get("APPDATA"):
        return Path(env["APPDATA"]) / "EXACTLY" / "catalog.db"
    base = env.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "exactly" / "catalog.db"


class CatalogStore:
    """A SQLite file listing the tracked workbooks. Use as a context manager."""

    def __init__(self, path: Path, create: bool = False) -> None:
        """Open the catalog.

        Args:
            path: The catalog file.
            create: Create the file (and its folder) if missing. Read commands
                pass ``False`` so they never create it.

        Raises:
            InputError: If ``create`` is false and the file does not exist.
            StorageError: If the file is not a catalog or cannot be opened.
        """
        if not create and not path.is_file():
            raise InputError(
                f"Catalog '{path}' does not exist. Register a workbook with 'exactly catalog add'."
            )
        self.path = path
        try:
            if create:
                path.parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(str(path))
        except (sqlite3.Error, OSError) as exc:
            raise StorageError(f"Cannot open catalog '{path}': {exc}.") from exc
        try:
            self._ensure_schema()
        except sqlite3.Error as exc:
            self.close()
            raise StorageError(f"Cannot use catalog '{path}': {exc}.") from exc
        except Exception:
            self.close()
            raise

    def __enter__(self) -> CatalogStore:
        """Return the open catalog."""
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Close the file."""
        self.close()

    def close(self) -> None:
        """Close the file."""
        self._conn.close()

    @translated
    def add(self, entry: CatalogEntry) -> CatalogEntry:
        """Register a workbook; ``entry.id`` is ignored and assigned here.

        Raises:
            InputError: If the workbook is already registered.
        """
        existing = self._conn.execute(
            "SELECT id FROM entry WHERE source_path = ? AND COALESCE(dataset, '') = ?",
            (entry.source_path, entry.dataset or ""),
        ).fetchone()
        if existing is not None:
            raise InputError(f"'{entry.source_path}' is already registered as entry {existing[0]}.")
        with self._conn:
            cursor = self._conn.execute(
                "INSERT INTO entry (name, source_path, project_path, definition_path, table_id, "
                "key_columns, dataset, enabled, note, mode) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    entry.name,
                    entry.source_path,
                    entry.project_path,
                    entry.definition_path,
                    entry.table_id,
                    json.dumps(list(entry.key_columns), ensure_ascii=False),
                    entry.dataset,
                    int(entry.enabled),
                    entry.note,
                    entry.mode,
                ),
            )
        return self.get(int(cursor.lastrowid or 0))

    @translated
    def list(self) -> list[CatalogEntry]:
        """Return all entries ordered by id."""
        rows = self._conn.execute(f"SELECT {_COLUMNS} FROM entry ORDER BY id").fetchall()
        return [_to_entry(row) for row in rows]

    def get(self, entry_id: int) -> CatalogEntry:
        """Return one entry.

        Raises:
            InputError: If there is no entry with that id.
        """
        for entry in self.list():
            if entry.id == entry_id:
                return entry
        raise InputError(f"There is no catalog entry {entry_id}. See 'exactly catalog list'.")

    @translated
    def update(self, entry_id: int, **fields: Any) -> CatalogEntry:  # noqa: ANN401
        """Change fields of an entry.

        Args:
            entry_id: The entry to change.
            **fields: New values, by field name (see ``CatalogEntry``).

        Raises:
            InputError: If the entry does not exist or another workbook already
                uses the new ``source_path``.
        """
        unknown = set(fields) - _EDITABLE
        if unknown:
            raise ValueError(f"Cannot change {sorted(unknown)}")
        self.get(entry_id)
        if "key_columns" in fields:
            fields["key_columns"] = json.dumps(list(fields["key_columns"]), ensure_ascii=False)
        if "enabled" in fields:
            fields["enabled"] = int(fields["enabled"])
        if fields:
            assignments = ", ".join(f"{name} = ?" for name in fields)  # names are whitelisted
            try:
                with self._conn:
                    self._conn.execute(
                        f"UPDATE entry SET {assignments} WHERE id = ?", (*fields.values(), entry_id)
                    )
            except sqlite3.IntegrityError as exc:
                raise InputError("Another entry already uses that workbook and dataset.") from exc
        return self.get(entry_id)

    @translated
    def register_project(self, path: str, now: str) -> None:
        """List a project file, or mark it as just used if it is listed already."""
        with self._conn:
            self._conn.execute(
                "INSERT INTO project (path, added_at, last_opened) VALUES (?, ?, ?) "
                "ON CONFLICT(path) DO UPDATE SET last_opened = excluded.last_opened",
                (path, now, now),
            )

    @translated
    def projects(self) -> Sequence[ProjectRecord]:
        """Return the listed projects, most recently used first."""
        rows = self._conn.execute(
            "SELECT path, note, added_at, last_opened FROM project ORDER BY last_opened DESC, path"
        ).fetchall()
        return [ProjectRecord(*row) for row in rows]

    @translated
    def set_project_note(self, path: str, note: str | None) -> None:
        """Change the note of a listed project."""
        with self._conn:
            self._conn.execute("UPDATE project SET note = ? WHERE path = ?", (note, path))

    @translated
    def forget_project(self, path: str) -> None:
        """Take a project off the list (the file and its history stay)."""
        with self._conn:
            self._conn.execute("DELETE FROM project WHERE path = ?", (path,))

    @translated
    def remove(self, entry_id: int) -> None:
        """Delete the registration (never files or history)."""
        self.get(entry_id)
        with self._conn:
            self._conn.execute("DELETE FROM entry WHERE id = ?", (entry_id,))

    def _ensure_schema(self) -> None:
        """Create the tables in a new file, or verify an existing one."""
        tables = {
            row[0]
            for row in self._conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        if not tables:
            with self._conn:
                for statement in _SCHEMA.split(";"):
                    if statement.strip():
                        self._conn.execute(statement)
                self._conn.execute(
                    "INSERT INTO schema_version (version) VALUES (?)", (CATALOG_VERSION,)
                )
            return
        if "schema_version" not in tables or "entry" not in tables:
            raise StorageError(f"'{self.path}' is not an EXACTLY catalog.")
        row = self._conn.execute("SELECT version FROM schema_version").fetchone()
        if row is not None and row[0] == 1:
            _upgrade_from_1(self)
            row = (2,)
        if row is not None and row[0] == 2:
            _upgrade_from_2(self)
            return
        if row is None or row[0] != CATALOG_VERSION:
            raise StorageError(
                f"Catalog '{self.path}' has schema version "
                f"{None if row is None else row[0]}, but this program supports {CATALOG_VERSION}."
            )


def _upgrade_from_1(self: CatalogStore) -> None:
    """Add the project list to a version 1 catalog (nothing is lost)."""
    with self._conn:
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS project (path TEXT PRIMARY KEY, note TEXT, "
            "added_at TEXT, last_opened TEXT)"
        )
        self._conn.execute("UPDATE schema_version SET version = 2")


def _upgrade_from_2(self: CatalogStore) -> None:
    """Let one workbook be tracked for several datasets (a copy of the file is kept first)."""
    backup = self.path.with_name(self.path.name + ".v2.bak")
    try:
        shutil.copy2(self.path, backup)
    except OSError as exc:
        logger.warning("Could not copy the catalog before upgrading it: %s", exc)
    columns = ", ".join(c.strip() for c in _COLUMNS_V2.split(","))
    with self._conn:
        self._conn.execute("ALTER TABLE entry RENAME TO entry_old")
        self._conn.execute("DROP INDEX IF EXISTS entry_source_dataset")
        self._conn.execute(_ENTRY_TABLE)
        self._conn.execute(_ENTRY_INDEX)
        self._conn.execute(f"INSERT INTO entry ({columns}) SELECT {columns} FROM entry_old")
        self._conn.execute("DROP TABLE entry_old")
        self._conn.execute("UPDATE schema_version SET version = ?", (CATALOG_VERSION,))


def _to_entry(row: tuple[Any, ...]) -> CatalogEntry:
    """Build an entry from a row of ``_COLUMNS``."""
    return CatalogEntry(
        id=row[0],
        name=row[1],
        source_path=row[2],
        project_path=row[3],
        definition_path=row[4],
        table_id=row[5],
        key_columns=tuple(json.loads(row[6])),
        dataset=row[7],
        enabled=bool(row[8]),
        note=row[9],
        size=row[10],
        modified_at=row[11],
        sha256=row[12],
        owner=row[13],
        last_checked=row[14],
        last_snapshot=row[15],
        mode=row[16] or "file",
    )
