from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from exactly.domain.models import DocumentProperties, SourceInfo, Table
from exactly.errors import InputError, StorageError
from exactly.infrastructure.storage import SCHEMA_VERSION, SnapshotStore, decode, encode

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

    with pytest.raises(StorageError, match="older, unreleased version"):
        SnapshotStore(path)
