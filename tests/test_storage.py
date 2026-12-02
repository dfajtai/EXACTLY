from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from exactly.domain.models import DocumentProperties, SourceInfo, Table
from exactly.errors import InputError, StorageError
from exactly.infrastructure.storage import (
    SCHEMA_VERSION,
    SnapshotStore,
    backup_path,
    compact_file,
    decode,
    encode,
    make_backup,
    temp_path,
)

TABLE = Table(
    columns=("id", "name", "qty", "ok", "note"),
    rows=((1, "Béla", 2.5, True, None), (2, "Anna", 7, False, "x\ny")),
)


def source(sha: str = "aaa", content: str | None = None) -> SourceInfo:
    return SourceInfo(
        name="sales.xlsx",
        sha256=sha,
        content_sha256=content or sha,
        size=1234,
        modified_at="2024-05-01T09:00:00Z",
        properties=DocumentProperties(
            creator="Anna",
            last_modified_by="Béla",
            created="2024-01-01T08:00:00Z",
            modified="2024-05-01T08:59:00Z",
            title="Sales",
            keywords="q1;draft",
        ),
    )


def add(
    store: SnapshotStore,
    table: Table = TABLE,
    dataset: str = "sales",
    sha: str = "aaa",
    force: bool = False,
    keys: tuple[str, ...] = ("id",),
    content: str | None = None,
) -> int:
    indexes = [table.columns.index(k) for k in keys]
    info = store.add_snapshot(
        dataset=dataset,
        key_columns=keys,
        table=table,
        key_indexes=indexes,
        source=source(sha, content),
        label="Q1",
        taken_at="2024-05-01T10:00:00Z",
        force=force,
    )
    return info.seq


def test_encode_decode_roundtrip_keeps_types() -> None:
    row = (1, 2.5, "ő", True, None, "")

    decoded = decode(encode(row))

    assert decoded == row
    assert [type(v) for v in decoded] == [int, float, str, bool, type(None), str]


def test_table_roundtrip_preserves_values_and_order(tmp_path: Path) -> None:
    with SnapshotStore(tmp_path / "x.db", create=True) as store:
        add(store)
        loaded = store.load_table("sales", 1)

    assert loaded == TABLE


def test_snapshots_are_numbered_per_dataset(tmp_path: Path) -> None:
    with SnapshotStore(tmp_path / "x.db", create=True) as store:
        assert add(store, sha="a") == 1
        assert add(store, sha="b") == 2
        assert add(store, dataset="other", sha="a") == 1
        infos = store.list_snapshots("sales")

    assert [i.seq for i in infos] == [1, 2]
    assert infos[0].label == "Q1"
    assert infos[0].row_count == 2
    assert infos[0].columns == TABLE.columns
    assert infos[0].taken_at == "2024-05-01T10:00:00Z"


def test_data_survives_reopening(tmp_path: Path) -> None:
    path = tmp_path / "x.db"
    with SnapshotStore(path, create=True) as store:
        add(store)

    with SnapshotStore(path) as store:
        assert store.dataset_names() == ["sales"]
        assert store.key_columns("sales") == ("id",)
        assert store.load_table("sales", 1) == TABLE


def test_identical_file_is_refused_unless_forced(tmp_path: Path) -> None:
    with SnapshotStore(tmp_path / "x.db", create=True) as store:
        add(store, sha="same")

        with pytest.raises(InputError, match=r"identical to snapshot #1.*--force"):
            add(store, sha="same")
        assert len(store.list_snapshots("sales")) == 1

        assert add(store, sha="same", force=True) == 2


def test_different_key_for_existing_dataset_is_refused(tmp_path: Path) -> None:
    with SnapshotStore(tmp_path / "x.db", create=True) as store:
        add(store, sha="a")

        with pytest.raises(InputError, match="uses key column"):
            add(store, sha="b", keys=("name",))

        assert len(store.list_snapshots("sales")) == 1


def test_rows_with_duplicate_or_empty_keys_are_stored(tmp_path: Path) -> None:
    table = Table(("id", "v"), ((1, "a"), (1, "b"), (None, "c")))
    with SnapshotStore(tmp_path / "x.db", create=True) as store:
        add(store, table=table)

        assert store.load_table("sales", 1) == table


def test_find_rows_matches_typed_keys(tmp_path: Path) -> None:
    with SnapshotStore(tmp_path / "x.db", create=True) as store:
        add(store)

        assert store.find_rows("sales", 1, [(1,)]) == [TABLE.rows[0]]
        assert store.find_rows("sales", 1, [("1",)]) == []
        assert store.find_rows("sales", 1, [("1",), (2,)]) == [TABLE.rows[1]]
        assert store.find_rows("sales", 1, [(1,), (2,)]) == list(TABLE.rows)
        assert store.find_rows("sales", 1, []) == []


def test_get_snapshot_unknown_number(tmp_path: Path) -> None:
    with SnapshotStore(tmp_path / "x.db", create=True) as store:
        add(store)

        with pytest.raises(InputError, match=r"no snapshot #5\. Available: 1 to 1"):
            store.get_snapshot("sales", 5)


def test_resolve_dataset(tmp_path: Path) -> None:
    with SnapshotStore(tmp_path / "x.db", create=True) as store:
        with pytest.raises(InputError, match="no snapshots yet"):
            store.resolve_dataset(None)

        add(store)
        assert store.resolve_dataset(None) == "sales"
        assert store.resolve_dataset("sales") == "sales"
        with pytest.raises(InputError, match=r"'nope' not found.*'sales'"):
            store.resolve_dataset("nope")

        add(store, dataset="other")
        with pytest.raises(InputError, match="several datasets"):
            store.resolve_dataset(None)


# --- opening problems ---------------------------------------------------


def test_missing_database_is_not_created_for_reading(tmp_path: Path) -> None:
    path = tmp_path / "typo.db"

    with pytest.raises(InputError, match="does not exist"):
        SnapshotStore(path)

    assert not path.exists()


def test_file_that_is_not_a_database(tmp_path: Path) -> None:
    path = tmp_path / "junk.db"
    path.write_bytes(b"this is definitely not sqlite" * 20)

    with pytest.raises(StorageError):
        SnapshotStore(path, create=True)


def test_empty_file_is_rejected_for_reading_but_initialized_for_writing(tmp_path: Path) -> None:
    path = tmp_path / "empty.db"
    path.write_bytes(b"")

    with pytest.raises(StorageError, match="not an EXACTLY database"):
        SnapshotStore(path)

    with SnapshotStore(path, create=True) as store:
        assert store.dataset_names() == []


def test_foreign_sqlite_database_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "foreign.db"
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE something (x)")
    connection.commit()
    connection.close()

    with pytest.raises(StorageError, match="not an EXACTLY database"):
        SnapshotStore(path, create=True)


def test_newer_schema_version_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "x.db"
    with SnapshotStore(path, create=True):
        pass
    connection = sqlite3.connect(path)
    connection.execute("UPDATE schema_version SET version = ?", (SCHEMA_VERSION + 1,))
    connection.commit()
    connection.close()

    with pytest.raises(StorageError, match="newer version"):
        SnapshotStore(path)


def test_sqlite_errors_become_storage_errors(tmp_path: Path) -> None:
    store = SnapshotStore(tmp_path / "x.db", create=True)
    store.close()

    with pytest.raises(StorageError, match="Database error"):
        store.dataset_names()


def test_source_details_are_stored_and_returned(tmp_path: Path) -> None:
    with SnapshotStore(tmp_path / "x.db", create=True) as store:
        add(store)
        info = store.list_snapshots("sales")[0]

    assert info.source == source()
    assert info.source.properties.keywords == "q1;draft"


def test_missing_properties_are_stored_as_blank(tmp_path: Path) -> None:
    bare = SourceInfo("a.xlsx", "h", "c", 1, "2024-01-01T00:00:00Z")
    with SnapshotStore(tmp_path / "x.db", create=True) as store:
        store.add_snapshot("d", ("id",), TABLE, [0], bare, None, "2024-05-01T10:00:00Z")
        info = store.list_snapshots("d")[0]

    assert info.source.properties == DocumentProperties()
    assert info.label is None


def test_same_data_in_a_differently_saved_file_is_refused(tmp_path: Path) -> None:
    with SnapshotStore(tmp_path / "x.db", create=True) as store:
        add(store, sha="file-1", content="data")

        with pytest.raises(InputError, match=r"has the same data as snapshot #1"):
            add(store, sha="file-2", content="data")

        assert add(store, sha="file-3", content="other") == 2


def test_older_schema_version_gets_a_clear_message(tmp_path: Path) -> None:
    path = tmp_path / "x.db"
    with SnapshotStore(path, create=True):
        pass
    connection = sqlite3.connect(path)
    connection.execute("UPDATE schema_version SET version = 1")
    connection.commit()
    connection.close()

    with pytest.raises(StorageError, match="too old to upgrade"):
        SnapshotStore(path)


# --- definitions, backups, upgrade, compacting ---------------------------------


def test_definition_is_stored_once_and_read_back(tmp_path: Path) -> None:
    path = tmp_path / "x.db"
    with SnapshotStore(path, create=True) as store:
        for number in range(2):
            store.add_snapshot(
                "sales",
                ("id",),
                TABLE,
                [0],
                source(f"sha{number}"),
                None,
                "2024-05-01T10:00:00Z",
                definition_json='{"d": 1}',
            )
        add(store, dataset="other", sha="z")
        assert store.definition_json("sales", 2) == '{"d": 1}'
        assert store.definition_json("other", 1) is None
        count = store._conn.execute("SELECT COUNT(*) FROM definition").fetchone()[0]
        assert count == 1


needs_drop_column = pytest.mark.skipif(
    sqlite3.sqlite_version_info < (3, 35), reason="test helper needs DROP COLUMN (SQLite 3.35)"
)


def make_old_database(path: Path) -> None:
    """Build a version 2 database by removing what version 3 added."""
    with SnapshotStore(path, create=True) as store:
        add(store)
    conn = sqlite3.connect(path)
    conn.execute("ALTER TABLE snapshot DROP COLUMN definition_id")
    conn.execute("DROP TABLE definition")
    conn.execute("UPDATE schema_version SET version = 2")
    conn.commit()
    conn.close()


@needs_drop_column
def test_version_2_is_upgraded_by_writers_with_a_backup(tmp_path: Path) -> None:
    path = tmp_path / "x.db"
    make_old_database(path)

    with pytest.raises(StorageError, match="schema version 2"):
        SnapshotStore(path)  # readers never modify the file

    with SnapshotStore(path, create=True) as store:
        assert store.list_snapshots("sales")[0].seq == 1
        assert store.definition_json("sales", 1) is None
    assert backup_path(path, 1).is_file()
    with SnapshotStore(path):  # now a normal version 3 file
        pass


@needs_drop_column
def test_backups_can_be_turned_off(tmp_path: Path) -> None:
    path = tmp_path / "x.db"
    make_old_database(path)
    with SnapshotStore(path, create=True, backups_keep=0):
        pass
    assert not backup_path(path, 1).exists()


def test_backup_rotation_keeps_only_the_requested_number(tmp_path: Path) -> None:
    path = tmp_path / "x.db"
    with SnapshotStore(path, create=True) as store:
        for number in range(1, 5):
            add(store, sha=f"s{number}", content=f"c{number}")
            make_backup(store._conn, path, 2)
    assert backup_path(path, 1).is_file()
    assert backup_path(path, 2).is_file()
    assert not backup_path(path, 3).exists()
    with SnapshotStore(backup_path(path, 1)) as newest, SnapshotStore(backup_path(path, 2)) as old:
        assert len(newest.list_snapshots("sales")) == 4
        assert len(old.list_snapshots("sales")) == 3


def test_compact_replaces_the_file_and_keeps_data_and_backup(tmp_path: Path) -> None:
    path = tmp_path / "x.db"
    with SnapshotStore(path, create=True) as store:
        add(store)
    leftover = temp_path(path)
    leftover.write_bytes(b"junk from a crash")

    before, after = compact_file(path, keep=1)

    assert before > 0 and after > 0
    assert not leftover.exists()
    assert backup_path(path, 1).is_file()
    with SnapshotStore(path) as store:
        assert store.load_table("sales", 1) == TABLE


def test_compact_of_a_missing_file_is_an_input_error(tmp_path: Path) -> None:
    with pytest.raises(InputError, match="does not exist"):
        compact_file(tmp_path / "none.db")


def test_old_project_without_sheet_column_still_reads_and_gets_it_on_write(tmp_path: Path) -> None:
    import sqlite3

    from exactly.infrastructure.storage import _SCHEMA

    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.executescript(_SCHEMA.replace("    sheet         TEXT,\n", ""))
    conn.execute("INSERT INTO schema_version VALUES (3)")
    conn.execute("INSERT INTO dataset (id, name, key_columns) VALUES (1, 'd', '[\"k\"]')")
    conn.execute(
        "INSERT INTO snapshot (dataset_id, seq, taken_at, label, source_name, source_sha256, "
        "content_sha256, source_size, source_modified, columns) "
        "VALUES (1, 1, '2024-01-01T00:00:00Z', NULL, 'a.xlsx', 'x', 'y', 1, "
        "'2024-01-01T00:00:00Z', '[\"k\"]')"
    )
    conn.commit()
    conn.close()
    with SnapshotStore(path) as store:  # read only: no sheet column, no error
        assert store.list_snapshots("d")[0].source.sheet is None
    with SnapshotStore(path, create=True) as store:  # a writing open adds the column
        assert store.list_snapshots("d")[0].source.sheet is None
    conn = sqlite3.connect(path)
    assert "sheet" in {row[1] for row in conn.execute("PRAGMA table_info(snapshot)")}
    conn.close()
