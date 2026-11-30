"""SQLite adapter: stores datasets and their snapshots.

This is the only module that imports ``sqlite3``. All SQL uses bound
parameters. Every ``sqlite3.Error`` is translated into ``StorageError``.

Layout (see ARCHITECTURE.md): a *dataset* is a named series of *snapshots* of
the same table; a snapshot stores every row as JSON, in file order. Changes
are never stored, they are always derived by comparing snapshots.
"""

from __future__ import annotations

import functools
import json
import logging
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
from exactly.errors import InputError, StorageError

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 2

_SCHEMA = """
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
CREATE TABLE schema_version (version INTEGER NOT NULL);
"""

_SNAPSHOT_COLUMNS = """
    s.seq, s.taken_at, s.label, s.source_name, s.source_sha256, s.content_sha256,
    s.source_size, s.source_modified, s.doc_creator, s.doc_last_modified_by,
    s.doc_created, s.doc_modified, s.doc_title, s.doc_keywords, s.columns,
    (SELECT COUNT(*) FROM snapshot_row r WHERE r.snapshot_id = s.id)
"""

F = TypeVar("F", bound=Callable[..., Any])


def _translated(method: F) -> F:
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

    >>> with SnapshotStore(Path("exactly.db"), create=True) as store:  # doctest: +SKIP
    ...     store.dataset_names()
    """

    def __init__(self, path: Path, create: bool = False) -> None:
        """Open the database.

        Args:
            path: Database file.
            create: Create the file and its tables if they do not exist.
                Read-only commands pass ``False`` so a typo in ``--db`` does
                not silently create an empty database.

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

    @_translated
    def dataset_names(self) -> list[str]:
        """Return all dataset names, sorted."""
        rows = self._conn.execute("SELECT name FROM dataset ORDER BY name").fetchall()
        return [row[0] for row in rows]

    @_translated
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

    @_translated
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
                raise InputError(
                    f"'{source.name}' {same} snapshot #{latest[0]} of dataset "
                    f"'{dataset}'. Use --force to store it anyway."
                )
            seq = 1 if latest is None else latest[0] + 1

            cursor = self._conn.execute(
                "INSERT INTO snapshot (dataset_id, seq, taken_at, label, source_name, "
                "source_sha256, content_sha256, source_size, source_modified, doc_creator, "
                "doc_last_modified_by, doc_created, doc_modified, doc_title, doc_keywords, "
                "columns) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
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

    @_translated
    def list_snapshots(self, dataset: str) -> list[SnapshotInfo]:
        """Return the snapshots of a dataset, oldest first."""
        rows = self._conn.execute(
            f"SELECT {_SNAPSHOT_COLUMNS} FROM snapshot s JOIN dataset d ON d.id = s.dataset_id "
            "WHERE d.name = ? ORDER BY s.seq",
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

    @_translated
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

    @_translated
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

    def _ensure_schema(self, create: bool) -> None:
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
        if version is not None and version < SCHEMA_VERSION:
            raise StorageError(
                f"Database '{self.path}' has schema version {version}, but this program "
                f"needs version {SCHEMA_VERSION}. It was created by an older, unreleased "
                "version and cannot be upgraded; create a new database."
            )
        if version != SCHEMA_VERSION:
            raise StorageError(
                f"Database '{self.path}' has schema version {version}, but this program "
                f"supports version {SCHEMA_VERSION}. It was probably created by a newer version."
            )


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
        ),
        columns=tuple(json.loads(row[14])),
        row_count=row[15],
    )


def _quote(names: Sequence[str]) -> str:
    """Format column names for a message."""
    return ", ".join(f"'{name}'" for name in names)
