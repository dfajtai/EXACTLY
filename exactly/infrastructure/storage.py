"""SQLite adapter: stores datasets and their snapshots.

Together with ``infrastructure/catalog.py`` this is the only module that imports
``sqlite3``. All SQL uses bound parameters. Every ``sqlite3.Error`` is translated into
``StorageError``.

Layout (see ARCHITECTURE.md): a *dataset* is a named series of *snapshots* of
the same table; a snapshot stores every row as JSON, in file order. Changes
are never stored, they are always derived by comparing snapshots.
"""

from __future__ import annotations

import contextlib
import functools
import json
import logging
import os
import sqlite3
from collections.abc import Sequence
from pathlib import Path
from types import TracebackType
from typing import Any, Callable, TypeVar, cast

from exactly.domain.models import (
    CellValue,
    DocumentProperties,
    Key,
    SnapshotInfo,
    SourceInfo,
    Table,
)
from exactly.errors import DuplicateSnapshotError, InputError, StorageError

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 3
DEFAULT_BACKUPS = 3

_SCHEMA = """
CREATE TABLE definition (
    id         INTEGER PRIMARY KEY,
    body       TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);
CREATE TABLE dataset (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    key_columns TEXT NOT NULL
);
CREATE TABLE snapshot (
    id            INTEGER PRIMARY KEY,
    dataset_id    INTEGER NOT NULL REFERENCES dataset(id),
    seq           INTEGER NOT NULL,
    taken_at      TEXT NOT NULL,
    label         TEXT,
    source_name   TEXT NOT NULL,
    source_sha256 TEXT NOT NULL,
    content_sha256 TEXT NOT NULL,
    source_size   INTEGER NOT NULL,
    source_modified TEXT NOT NULL,
    doc_creator   TEXT,
    doc_last_modified_by TEXT,
    doc_created   TEXT,
    doc_modified  TEXT,
    doc_title     TEXT,
    doc_keywords  TEXT,
    columns       TEXT NOT NULL,
    definition_id INTEGER REFERENCES definition(id),
    sheet         TEXT,
    formula_columns TEXT,
    UNIQUE (dataset_id, seq)
);
CREATE TABLE snapshot_row (
    snapshot_id INTEGER NOT NULL REFERENCES snapshot(id),
    row_no      INTEGER NOT NULL,
    row_key     TEXT NOT NULL,
    cells       TEXT NOT NULL,
    PRIMARY KEY (snapshot_id, row_no)
);
CREATE INDEX idx_snapshot_row_key ON snapshot_row (snapshot_id, row_key);
CREATE TABLE dataset_definition (
    dataset_id    INTEGER PRIMARY KEY REFERENCES dataset(id),
    definition_id INTEGER NOT NULL REFERENCES definition(id),
    saved_at      TEXT NOT NULL
);
CREATE TABLE schema_version (version INTEGER NOT NULL);
"""

# Columns added later without a schema version change (see ``_ensure_schema``).
_ADDED_COLUMNS = ("sheet", "formula_columns")

_SNAPSHOT_COLUMNS = """
    s.seq, s.taken_at, s.label, s.source_name, s.source_sha256, s.content_sha256,
    s.source_size, s.source_modified, s.doc_creator, s.doc_last_modified_by,
    s.doc_created, s.doc_modified, s.doc_title, s.doc_keywords, s.columns,
    (SELECT COUNT(*) FROM snapshot_row r WHERE r.snapshot_id = s.id),
    {sheet},
    {formulas}
"""

F = TypeVar("F", bound=Callable[..., Any])


def translated(method: F) -> F:
    """Turn ``sqlite3.Error`` raised by a store method into ``StorageError``."""

    @functools.wraps(method)
    def wrapper(self: SnapshotStore, *args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        try:
            return method(self, *args, **kwargs)
        except sqlite3.Error as exc:
            logger.debug("SQLite error in %s", method.__name__, exc_info=True)
            raise StorageError(f"Database error in '{self.path}': {exc}.") from exc

    return cast(F, wrapper)


def encode(values: Sequence[CellValue]) -> str:
    """Serialize a row or key to compact JSON text."""
    return json.dumps(list(values), ensure_ascii=False, separators=(",", ":"))


def decode(text: str) -> tuple[CellValue, ...]:
    """Inverse of :func:`encode`."""
    return tuple(json.loads(text))


class SnapshotStore:
    """A SQLite file holding datasets and snapshots.

    Use as a context manager so the file is always closed:

    >>> with SnapshotStore(Path("project.exactly"), create=True) as store:  # doctest: +SKIP
    ...     store.dataset_names()
    """

    def __init__(
        self, path: Path, create: bool = False, backups_keep: int = DEFAULT_BACKUPS
    ) -> None:
        """Open the database.

        Args:
            path: Database file.
            create: Create the file and its tables if they do not exist.
                Read-only commands pass ``False`` so a typo in ``--db`` does
                not silently create an empty database. Writing commands pass
                ``True``; only they upgrade an older database (after a backup).
            backups_keep: How many backup copies to keep when an upgrade needs
                one. ``0`` turns backups off.

        Raises:
            InputError: If ``create`` is false and the file does not exist.
            StorageError: If the file is not an EXACTLY database or cannot be
                opened.
        """
        if not create and not path.is_file():
            raise InputError(
                f"Database '{path}' does not exist. Create it with 'exactly snapshot'."
            )
        self.path = path
        self._backups_keep = backups_keep
        self._extra: set[str] = set()
        try:
            self._conn = sqlite3.connect(str(path))
        except sqlite3.Error as exc:
            raise StorageError(f"Cannot open database '{path}': {exc}.") from exc
        try:
            self._conn.execute("PRAGMA foreign_keys = ON")
            self._ensure_schema(create)
        except sqlite3.Error as exc:
            self.close()
            raise StorageError(f"Cannot use database '{path}': {exc}.") from exc
        except Exception:
            self.close()
            raise

    def __enter__(self) -> SnapshotStore:
        """Return the open store."""
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Close the database, whatever happened inside the block."""
        self.close()

    def close(self) -> None:
        """Close the database file."""
        self._conn.close()

    # --- datasets ---------------------------------------------------------

    @translated
    def dataset_names(self) -> list[str]:
        """Return all dataset names, sorted."""
        rows = self._conn.execute("SELECT name FROM dataset ORDER BY name").fetchall()
        return [row[0] for row in rows]

    @translated
    def delete_dataset(self, dataset: str) -> tuple[int, int]:
        """Delete a dataset with all its versions, atomically.

        Removes the dataset, its snapshots and their rows, its saved definition and the
        stored definitions nothing uses any more. Other datasets are not touched.

        Returns:
            How many snapshots and how many stored rows were deleted.

        Raises:
            InputError: If the dataset does not exist.
        """
        row = self._conn.execute("SELECT id FROM dataset WHERE name = ?", (dataset,)).fetchone()
        if row is None:
            raise InputError(f"There is no dataset '{dataset}' in this project.")
        dataset_id = row[0]
        has_saved = bool(
            self._conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'dataset_definition'"
            ).fetchone()
        )
        with self._conn:  # one transaction: all of it, or nothing
            versions = self._conn.execute(
                "SELECT COUNT(*) FROM snapshot WHERE dataset_id = ?", (dataset_id,)
            ).fetchone()[0]
            rows = self._conn.execute(
                "DELETE FROM snapshot_row WHERE snapshot_id IN "
                "(SELECT id FROM snapshot WHERE dataset_id = ?)",
                (dataset_id,),
            ).rowcount
            self._conn.execute("DELETE FROM snapshot WHERE dataset_id = ?", (dataset_id,))
            if has_saved:
                self._conn.execute(
                    "DELETE FROM dataset_definition WHERE dataset_id = ?", (dataset_id,)
                )
            self._conn.execute("DELETE FROM dataset WHERE id = ?", (dataset_id,))
            used = "SELECT definition_id FROM snapshot WHERE definition_id IS NOT NULL"
            if has_saved:
                used += " UNION SELECT definition_id FROM dataset_definition"
            self._conn.execute(f"DELETE FROM definition WHERE id NOT IN ({used})")
        return int(versions), int(rows)

    @translated
    def vacuum(self) -> None:
        """Give the space of deleted data back (rewrites the file; needs free disk space)."""
        self._conn.commit()
        self._conn.execute("VACUUM")

    @translated
    def key_columns(self, dataset: str) -> tuple[str, ...] | None:
        """Return the key columns of a dataset, or ``None`` if it does not exist."""
        row = self._conn.execute(
            "SELECT key_columns FROM dataset WHERE name = ?", (dataset,)
        ).fetchone()
        return None if row is None else tuple(json.loads(row[0]))

    def resolve_dataset(self, name: str | None) -> str:
        """Pick the dataset to work on.

        Args:
            name: The name given by the user, or ``None`` to use the only one.

        Returns:
            An existing dataset name.

        Raises:
            InputError: If the name is unknown, or none was given and the
                database holds zero or several datasets.
        """
        names = self.dataset_names()
        if name is not None:
            if name not in names:
                available = ", ".join(f"'{n}'" for n in names) or "none"
                raise InputError(f"Dataset '{name}' not found. Available datasets: {available}.")
            return name
        if not names:
            raise InputError("The database has no snapshots yet.")
        if len(names) > 1:
            listed = ", ".join(f"'{n}'" for n in names)
            raise InputError(
                f"The database has several datasets ({listed}). Choose with --dataset."
            )
        return names[0]

    # --- snapshots --------------------------------------------------------

    @translated
    def add_snapshot(
        self,
        dataset: str,
        key_columns: tuple[str, ...],
        table: Table,
        key_indexes: Sequence[int],
        source: SourceInfo,
        label: str | None,
        taken_at: str,
        force: bool = False,
        definition_json: str | None = None,
    ) -> SnapshotInfo:
        """Store a table as the next snapshot of a dataset, atomically.

        The dataset is created on first use. Nothing is written if any check
        fails.

        Args:
            dataset: Dataset name.
            key_columns: Key column names; must match an existing dataset.
            table: The data to store, all rows.
            key_indexes: Column index of each key column in ``table``.
            source: The file the data came from, with its hashes and properties.
            label: Optional free text.
            taken_at: UTC timestamp in ISO 8601.
            force: Store even if the content equals the latest snapshot.
            definition_json: The table definition the snapshot was taken with,
                as JSON text. Identical definitions are stored once.

        Returns:
            The metadata of the new snapshot.

        Raises:
            InputError: If the key columns differ from the dataset's, or the
                content equals the latest snapshot and ``force`` is off.
        """
        with self._conn:  # one transaction; rolls back on any exception
            row = self._conn.execute(
                "SELECT id, key_columns FROM dataset WHERE name = ?", (dataset,)
            ).fetchone()
            if row is None:
                cursor = self._conn.execute(
                    "INSERT INTO dataset (name, key_columns) VALUES (?, ?)",
                    (dataset, json.dumps(list(key_columns), ensure_ascii=False)),
                )
                dataset_id = cursor.lastrowid
            else:
                dataset_id = row[0]
                stored = tuple(json.loads(row[1]))
                if stored != key_columns:
                    raise InputError(
                        f"Dataset '{dataset}' uses key column(s) {_quote(stored)}, "
                        f"not {_quote(key_columns)}. Use another --dataset name for another key."
                    )

            latest = self._conn.execute(
                "SELECT seq, source_sha256, content_sha256 FROM snapshot "
                "WHERE dataset_id = ? ORDER BY seq DESC LIMIT 1",
                (dataset_id,),
            ).fetchone()
            if latest is not None and latest[2] == source.content_sha256 and not force:
                same = "is identical to" if latest[1] == source.sha256 else "has the same data as"
                raise DuplicateSnapshotError(
                    f"'{source.name}' {same} snapshot #{latest[0]} of dataset "
                    f"'{dataset}'. Use --force to store it anyway."
                )
            seq = 1 if latest is None else latest[0] + 1

            definition_id = (
                None if definition_json is None else self._definition_id(definition_json, taken_at)
            )
            if definition_id is not None:
                self._set_current(int(dataset_id or 0), definition_id, taken_at)
            cursor = self._conn.execute(
                "INSERT INTO snapshot (dataset_id, seq, taken_at, label, source_name, "
                "source_sha256, content_sha256, source_size, source_modified, doc_creator, "
                "doc_last_modified_by, doc_created, doc_modified, doc_title, doc_keywords, "
                "columns, definition_id, sheet, formula_columns) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    dataset_id,
                    seq,
                    taken_at,
                    label,
                    source.name,
                    source.sha256,
                    source.content_sha256,
                    source.size,
                    source.modified_at,
                    source.properties.creator,
                    source.properties.last_modified_by,
                    source.properties.created,
                    source.properties.modified,
                    source.properties.title,
                    source.properties.keywords,
                    json.dumps(list(table.columns), ensure_ascii=False),
                    definition_id,
                    source.sheet,
                    json.dumps(list(source.formula_columns), ensure_ascii=False)
                    if source.formula_columns
                    else None,
                ),
            )
            snapshot_id = cursor.lastrowid
            self._conn.executemany(
                "INSERT INTO snapshot_row (snapshot_id, row_no, row_key, cells) "
                "VALUES (?, ?, ?, ?)",
                (
                    (snapshot_id, number, encode([row[i] for i in key_indexes]), encode(row))
                    for number, row in enumerate(table.rows, start=1)
                ),
            )

        logger.debug("Stored snapshot #%d of '%s' with %d rows", seq, dataset, len(table.rows))
        return SnapshotInfo(
            dataset=dataset,
            seq=seq,
            taken_at=taken_at,
            label=label,
            source=source,
            columns=table.columns,
            row_count=len(table.rows),
        )

    @translated
    def list_snapshots(self, dataset: str) -> list[SnapshotInfo]:
        """Return the snapshots of a dataset, oldest first."""
        rows = self._conn.execute(
            f"SELECT {self._snapshot_columns()} FROM snapshot s "
            "JOIN dataset d ON d.id = s.dataset_id WHERE d.name = ? ORDER BY s.seq",
            (dataset,),
        ).fetchall()
        return [_to_info(dataset, row) for row in rows]

    def get_snapshot(self, dataset: str, seq: int) -> SnapshotInfo:
        """Return one snapshot's metadata.

        Raises:
            InputError: If the dataset has no snapshot with that number.
        """
        snapshots = self.list_snapshots(dataset)
        for info in snapshots:
            if info.seq == seq:
                return info
        last = snapshots[-1].seq if snapshots else 0
        raise InputError(
            f"Dataset '{dataset}' has no snapshot #{seq}. Available: 1 to {last}."
            if last
            else f"Dataset '{dataset}' has no snapshots."
        )

    @translated
    def load_table(self, dataset: str, seq: int) -> Table:
        """Load all rows of a snapshot as a table, in original file order."""
        info = self.get_snapshot(dataset, seq)
        rows = self._conn.execute(
            "SELECT r.cells FROM snapshot_row r "
            "JOIN snapshot s ON s.id = r.snapshot_id "
            "JOIN dataset d ON d.id = s.dataset_id "
            "WHERE d.name = ? AND s.seq = ? ORDER BY r.row_no",
            (dataset, seq),
        ).fetchall()
        return Table(columns=info.columns, rows=tuple(decode(row[0]) for row in rows))

    @translated
    def column_by_key(self, dataset: str, seq: int, column: str) -> dict[Key, CellValue]:
        """Return one column of a snapshot as ``{key: value}``.

        Rows whose key is empty are left out; of rows with the same key the
        last one counts. Only the wanted cell is kept, so this is cheap in
        memory even for large snapshots.

        Raises:
            InputError: If the snapshot or column does not exist.
        """
        info = self.get_snapshot(dataset, seq)
        if column not in info.columns:
            raise InputError(f"Snapshot #{seq} of '{dataset}' has no column '{column}'.")
        position = info.columns.index(column)
        cursor = self._conn.execute(
            "SELECT r.row_key, r.cells FROM snapshot_row r "
            "JOIN snapshot s ON s.id = r.snapshot_id "
            "JOIN dataset d ON d.id = s.dataset_id "
            "WHERE d.name = ? AND s.seq = ? ORDER BY r.row_no",
            (dataset, seq),
        )
        values: dict[Key, CellValue] = {}
        for row_key, cells in cursor:
            key = decode(row_key)
            if any(part is None or part == "" for part in key):
                continue
            values[key] = decode(cells)[position]
        return values

    @translated
    def sample_rows(self, dataset: str, seq: int, count: int) -> list[tuple[CellValue, ...]]:
        """Return the first ``count`` rows of a snapshot, in file order."""
        rows = self._conn.execute(
            "SELECT r.cells FROM snapshot_row r "
            "JOIN snapshot s ON s.id = r.snapshot_id "
            "JOIN dataset d ON d.id = s.dataset_id "
            "WHERE d.name = ? AND s.seq = ? ORDER BY r.row_no LIMIT ?",
            (dataset, seq, count),
        ).fetchall()
        return [decode(row[0]) for row in rows]

    @translated
    def column_counts(self, dataset: str, seq: int, column: str) -> dict[CellValue, int]:
        """Return how often each value occurs in one column of a snapshot.

        Raises:
            InputError: If the snapshot or column does not exist.
        """
        info = self.get_snapshot(dataset, seq)
        if column not in info.columns:
            raise InputError(f"Snapshot #{seq} of '{dataset}' has no column '{column}'.")
        position = info.columns.index(column)
        cursor = self._conn.execute(
            "SELECT r.cells FROM snapshot_row r "
            "JOIN snapshot s ON s.id = r.snapshot_id "
            "JOIN dataset d ON d.id = s.dataset_id "
            "WHERE d.name = ? AND s.seq = ?",
            (dataset, seq),
        )
        counts: dict[CellValue, int] = {}
        for (cells,) in cursor:
            value = decode(cells)[position]
            counts[value] = counts.get(value, 0) + 1
        return counts

    @translated
    def definition_json(self, dataset: str, seq: int) -> str | None:
        """Return the definition a snapshot was taken with, as JSON text.

        Returns:
            The stored text, or ``None`` if the snapshot was taken without a
            definition.

        Raises:
            InputError: If the snapshot does not exist.
        """
        self.get_snapshot(dataset, seq)
        row = self._conn.execute(
            "SELECT f.body FROM snapshot s JOIN dataset d ON d.id = s.dataset_id "
            "LEFT JOIN definition f ON f.id = s.definition_id WHERE d.name = ? AND s.seq = ?",
            (dataset, seq),
        ).fetchone()
        return None if row is None else row[0]

    @translated
    def set_label(self, dataset: str, seq: int, label: str | None) -> None:
        """Change the label of a stored snapshot; its data stays untouched.

        Raises:
            InputError: If the snapshot does not exist.
        """
        self.get_snapshot(dataset, seq)
        with self._conn:
            self._conn.execute(
                "UPDATE snapshot SET label = ? WHERE seq = ? AND dataset_id = "
                "(SELECT id FROM dataset WHERE name = ?)",
                (label, seq, dataset),
            )

    @translated
    def current_definition(self, dataset: str) -> str | None:
        """Return the definition to use for the next snapshot of a dataset.

        That is the definition saved last with ``set_current_definition`` or
        stored with the newest snapshot, whichever came later.

        Returns:
            The stored text, or ``None`` if the dataset never had a definition.

        Raises:
            InputError: If the dataset does not exist.
        """
        name = self.resolve_dataset(dataset)
        has_table = self._conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'dataset_definition'"
        ).fetchone()
        row = (
            None
            if has_table is None
            else self._conn.execute(
                "SELECT f.body FROM dataset_definition c JOIN dataset d ON d.id = c.dataset_id "
                "JOIN definition f ON f.id = c.definition_id WHERE d.name = ?",
                (name,),
            ).fetchone()
        )
        if row is not None:
            return str(row[0])
        snapshots = self.list_snapshots(name)
        return self.definition_json(name, snapshots[-1].seq) if snapshots else None

    @translated
    def set_current_definition(self, dataset: str, body: str, saved_at: str) -> None:
        """Save the definition for the next snapshots of a dataset, without a snapshot.

        Earlier snapshots keep the definition they were taken with.

        Raises:
            InputError: If the dataset does not exist.
        """
        name = self.resolve_dataset(dataset)
        row = self._conn.execute("SELECT id FROM dataset WHERE name = ?", (name,)).fetchone()
        with self._conn:
            self._set_current(int(row[0]), self._definition_id(body, saved_at), saved_at)

    @translated
    def find_rows(self, dataset: str, seq: int, keys: Sequence[Key]) -> list[tuple[CellValue, ...]]:
        """Return the rows of one snapshot whose key equals one of ``keys``.

        Args:
            dataset: Dataset name.
            seq: Snapshot number.
            keys: Candidate keys, typed as stored (``1`` and ``"1"`` differ).

        Returns:
            Matching rows in file order. Empty if there are none.
        """
        if not keys:
            return []
        placeholders = ", ".join("?" for _ in keys)
        rows = self._conn.execute(
            "SELECT r.cells FROM snapshot_row r "
            "JOIN snapshot s ON s.id = r.snapshot_id "
            "JOIN dataset d ON d.id = s.dataset_id "
            f"WHERE d.name = ? AND s.seq = ? AND r.row_key IN ({placeholders}) "
            "ORDER BY r.row_no",
            (dataset, seq, *[encode(key) for key in keys]),
        ).fetchall()
        return [decode(row[0]) for row in rows]

    # --- internals --------------------------------------------------------

    def _snapshot_columns(self) -> str:
        """The column list of snapshot queries (older projects have no sheet column)."""
        return _SNAPSHOT_COLUMNS.format(
            sheet="s.sheet" if "sheet" in self._extra else "NULL",
            formulas="s.formula_columns" if "formula_columns" in self._extra else "NULL",
        )

    def _ensure_schema(self, create: bool) -> None:
        """Prepare the file, then make sure the sheet column exists where we may write."""
        self._prepare_schema(create)
        columns = {row[1] for row in self._conn.execute("PRAGMA table_info(snapshot)")}
        for name in _ADDED_COLUMNS:
            if create and name not in columns:
                with self._conn:  # additive: nothing is lost, older programs ignore it
                    self._conn.execute(f"ALTER TABLE snapshot ADD COLUMN {name} TEXT")
                columns.add(name)
        self._extra = columns & set(_ADDED_COLUMNS)

    def _prepare_schema(self, create: bool) -> None:
        """Create the tables in a new file, or verify an existing one."""
        tables = {
            row[0]
            for row in self._conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        if not tables:
            if not create:
                raise StorageError(f"'{self.path}' is empty and not an EXACTLY database.")
            with self._conn:
                for statement in _SCHEMA.split(";"):
                    if statement.strip():
                        self._conn.execute(statement)
                self._conn.execute(
                    "INSERT INTO schema_version (version) VALUES (?)", (SCHEMA_VERSION,)
                )
            logger.debug("Created new database %s", self.path)
            return
        if "schema_version" not in tables:
            raise StorageError(f"'{self.path}' is not an EXACTLY database.")
        row = self._conn.execute("SELECT version FROM schema_version").fetchone()
        version = None if row is None else row[0]
        if version == SCHEMA_VERSION:
            if create and "dataset_definition" not in tables:
                self._add_current_table()
            return
        if version == 2:
            self._upgrade_from_2(create)
            return
        if version is not None and version < SCHEMA_VERSION:
            raise StorageError(
                f"Database '{self.path}' has schema version {version}, which is too old to "
                "upgrade; it was created by an unreleased version. Create a new database."
            )
        raise StorageError(
            f"Database '{self.path}' has schema version {version}, but this program "
            f"supports version {SCHEMA_VERSION}. It was probably created by a newer version."
        )

    def _upgrade_from_2(self, allowed: bool) -> None:
        """Upgrade a version 2 database to version 3, after a backup."""
        if not allowed:
            raise StorageError(
                f"Database '{self.path}' uses the older schema version 2. "
                "Run 'exactly compact' (or any command that stores data) to upgrade it; "
                "a backup is made first."
            )
        logger.warning("Upgrading database '%s' from schema version 2 to 3", self.path)
        make_backup(self._conn, self.path, self._backups_keep)
        with self._conn:
            self._conn.execute(
                "CREATE TABLE definition (id INTEGER PRIMARY KEY, "
                "body TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL)"
            )
            self._conn.execute(
                "ALTER TABLE snapshot ADD COLUMN definition_id INTEGER REFERENCES definition(id)"
            )
            self._conn.execute("UPDATE schema_version SET version = ?", (SCHEMA_VERSION,))
        self._add_current_table()

    def _add_current_table(self) -> None:
        """Add the table of saved definitions to a project that lacks it (nothing is lost)."""
        with self._conn:
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS dataset_definition ("
                "dataset_id INTEGER PRIMARY KEY REFERENCES dataset(id), "
                "definition_id INTEGER NOT NULL REFERENCES definition(id), "
                "saved_at TEXT NOT NULL)"
            )

    def _set_current(self, dataset_id: int, definition_id: int, saved_at: str) -> None:
        """Remember the definition to use next for a dataset."""
        self._conn.execute(
            "INSERT OR REPLACE INTO dataset_definition (dataset_id, definition_id, saved_at) "
            "VALUES (?, ?, ?)",
            (dataset_id, definition_id, saved_at),
        )

    def _definition_id(self, body: str, created_at: str) -> int:
        """Return the id of a stored definition text, adding it if it is new."""
        self._conn.execute(
            "INSERT OR IGNORE INTO definition (body, created_at) VALUES (?, ?)", (body, created_at)
        )
        row = self._conn.execute("SELECT id FROM definition WHERE body = ?", (body,)).fetchone()
        return int(row[0])


def _to_info(dataset: str, row: Sequence[Any]) -> SnapshotInfo:
    """Build a ``SnapshotInfo`` from a row of ``_SNAPSHOT_COLUMNS``."""
    return SnapshotInfo(
        dataset=dataset,
        seq=row[0],
        taken_at=row[1],
        label=row[2],
        source=SourceInfo(
            name=row[3],
            sha256=row[4],
            content_sha256=row[5],
            size=row[6],
            modified_at=row[7],
            properties=DocumentProperties(
                creator=row[8],
                last_modified_by=row[9],
                created=row[10],
                modified=row[11],
                title=row[12],
                keywords=row[13],
            ),
            sheet=row[16],
            formula_columns=tuple(json.loads(row[17])) if row[17] else (),
        ),
        columns=tuple(json.loads(row[14])),
        row_count=row[15],
    )


def _quote(names: Sequence[str]) -> str:
    """Format column names for a message."""
    return ", ".join(f"'{name}'" for name in names)


# --- backups and whole-file operations ---------------------------------------


def backup_path(path: Path, number: int) -> Path:
    """Return the file name of backup ``number`` (1 is the newest)."""
    return path.with_name(f"{path.name}.bak{number}")


def temp_path(path: Path) -> Path:
    """Return the temporary file used while a project file is rewritten."""
    return path.with_name(path.name + ".tmp")


def make_backup(conn: sqlite3.Connection, path: Path, keep: int) -> Path | None:
    """Copy an open database to ``<path>.bak1`` and rotate older copies.

    The copy is made with SQLite's online backup API, so it is consistent.
    It is checked before it replaces anything; the oldest copy beyond ``keep``
    is deleted only after the new one is complete.

    Args:
        conn: Connection to the database being backed up.
        path: The database file, which names the backups.
        keep: Number of copies to keep. ``0`` does nothing.

    Returns:
        The path of the new backup, or ``None`` if backups are off.

    Raises:
        StorageError: If the backup cannot be written or fails its check.
    """
    if keep <= 0:
        logger.debug("Backups are off; no copy of %s made", path)
        return None
    target = path.with_name(path.name + ".bak.tmp")
    _remove(target)
    try:
        destination = sqlite3.connect(str(target))
        try:
            conn.backup(destination)
        finally:
            destination.close()
        _check_integrity(target)
        _rotate(path, keep)
        os.replace(target, backup_path(path, 1))
    except (sqlite3.Error, OSError) as exc:
        _remove(target)
        raise StorageError(f"Cannot back up '{path}': {exc}.") from exc
    logger.info("Backup written: %s", backup_path(path, 1))
    return backup_path(path, 1)


def compact_file(path: Path, keep: int = DEFAULT_BACKUPS) -> tuple[int, int]:
    """Rewrite a project file without free space, safely.

    A compacted copy is written next to the project, checked, the old file is
    backed up, and only then the copy replaces it (atomic on one volume). If
    anything fails the original is untouched. A leftover temporary file from
    an earlier crash is deleted first; it is never used.

    Args:
        path: The database file. No other connection may be open on it.
        keep: Number of backups to keep, ``0`` for none.

    Returns:
        Size of the file before and after, in bytes.

    Raises:
        InputError: If the file does not exist.
        StorageError: If compacting, checking or replacing fails.
    """
    if not path.is_file():
        raise InputError(f"Database '{path}' does not exist.")
    tmp = temp_path(path)
    if tmp.exists():
        logger.warning("Removing leftover temporary file %s from an earlier crash", tmp)
        _remove(tmp)
    before = path.stat().st_size
    try:
        conn = sqlite3.connect(str(path))
        try:
            conn.execute("VACUUM INTO ?", (str(tmp),))
            _check_integrity(tmp)
            make_backup(conn, path, keep)
        finally:
            conn.close()
        os.replace(tmp, path)
    except (sqlite3.Error, OSError) as exc:
        _remove(tmp)
        raise StorageError(f"Cannot compact '{path}': {exc}.") from exc
    after = path.stat().st_size
    logger.info("Compacted %s: %d -> %d bytes", path, before, after)
    return before, after


def _check_integrity(path: Path) -> None:
    """Raise ``sqlite3.DatabaseError`` unless SQLite finds the file intact."""
    conn = sqlite3.connect(str(path))
    try:
        result = conn.execute("PRAGMA integrity_check").fetchone()
    finally:
        conn.close()
    if result is None or result[0] != "ok":
        raise sqlite3.DatabaseError(f"integrity check of '{path}' failed")


def _rotate(path: Path, keep: int) -> None:
    """Shift ``.bak1..`` up by one, dropping what exceeds ``keep``, freeing ``.bak1``."""
    _remove(backup_path(path, keep))
    for number in range(keep - 1, 0, -1):
        source = backup_path(path, number)
        if source.exists():
            os.replace(source, backup_path(path, number + 1))


def _remove(path: Path) -> None:
    """Delete a file if it exists."""
    with contextlib.suppress(FileNotFoundError):
        path.unlink()
