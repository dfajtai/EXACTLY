from __future__ import annotations

from pathlib import Path

import pytest

from exactly.domain.catalog import CatalogEntry
from exactly.errors import InputError, StorageError
from exactly.infrastructure.catalog import CatalogStore, default_catalog_path


def entry(path: str = "/data/a.xlsx") -> CatalogEntry:
    return CatalogEntry(
        id=0,
        name="A",
        source_path=path,
        project_path="/data/p.exactly",
        key_columns=("id", "Név"),
    )


def test_default_path_follows_environment() -> None:
    assert default_catalog_path({"EXACTLY_CATALOG": "/x/c.db"}) == Path("/x/c.db")
    assert default_catalog_path({"XDG_DATA_HOME": "/xdg"}) == Path("/xdg/exactly/catalog.db")


def test_read_never_creates_the_catalog(tmp_path: Path) -> None:
    with pytest.raises(InputError, match="does not exist"):
        CatalogStore(tmp_path / "c.db")
    assert not (tmp_path / "c.db").exists()


def test_add_list_update_remove(tmp_path: Path) -> None:
    path = tmp_path / "sub" / "c.db"
    with CatalogStore(path, create=True) as catalog:
        added = catalog.add(entry())
        assert added.id == 1 and added.enabled and added.key_columns == ("id", "Név")
        second = catalog.add(entry("/data/b.xlsx"))
        assert second.id == 2

        changed = catalog.update(1, enabled=False, last_snapshot=3, size=10, owner="anna")
        assert (changed.enabled, changed.last_snapshot, changed.size) == (False, 3, 10)

        catalog.remove(1)
        assert [e.id for e in catalog.list()] == [2]
        assert catalog.add(entry()).id == 3  # ids are never reused


def test_duplicate_path_and_unknown_entry(tmp_path: Path) -> None:
    with CatalogStore(tmp_path / "c.db", create=True) as catalog:
        catalog.add(entry())
        with pytest.raises(InputError, match="already registered"):
            catalog.add(entry())
        with pytest.raises(InputError, match="no catalog entry 9"):
            catalog.get(9)
        with pytest.raises(InputError, match="no catalog entry 9"):
            catalog.remove(9)
        other = catalog.add(entry("/data/b.xlsx"))
        with pytest.raises(InputError, match="already uses"):
            catalog.update(other.id, source_path="/data/a.xlsx")


def test_foreign_sqlite_file_is_refused(tmp_path: Path) -> None:
    import sqlite3

    path = tmp_path / "c.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE x (a)")
    conn.commit()
    conn.close()
    with pytest.raises(StorageError, match="not an EXACTLY catalog"):
        CatalogStore(path)


def test_one_workbook_can_be_tracked_for_several_datasets(tmp_path: Path) -> None:
    from dataclasses import replace

    with CatalogStore(tmp_path / "c.db", create=True) as catalog:
        first = catalog.add(replace(entry(), dataset="Staff"))
        second = catalog.add(replace(entry(), dataset="Orders"))
        assert first.id != second.id
        with pytest.raises(InputError, match="already registered"):
            catalog.add(replace(entry(), dataset="Staff"))


def test_version_2_catalog_is_upgraded_keeping_its_entries(tmp_path: Path) -> None:
    import sqlite3

    path = tmp_path / "c.db"
    conn = sqlite3.connect(path)
    conn.executescript(
        "CREATE TABLE entry (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, "
        "source_path TEXT NOT NULL UNIQUE, project_path TEXT NOT NULL, definition_path TEXT, "
        "table_id TEXT, key_columns TEXT NOT NULL, dataset TEXT, enabled INTEGER NOT NULL, "
        "note TEXT, size INTEGER, modified_at TEXT, sha256 TEXT, owner TEXT, "
        "last_checked TEXT, last_snapshot INTEGER);"
        "CREATE TABLE project (path TEXT PRIMARY KEY, note TEXT, added_at TEXT, last_opened TEXT);"
        "CREATE TABLE schema_version (version INTEGER NOT NULL);"
        "INSERT INTO schema_version VALUES (2);"
        "INSERT INTO entry (name, source_path, project_path, key_columns, dataset, enabled) "
        "VALUES ('A', '/data/a.xlsx', '/data/p.exactly', '[\"id\"]', 'a', 1);"
    )
    conn.commit()
    conn.close()
    with CatalogStore(path) as catalog:
        assert [e.dataset for e in catalog.list()] == ["a"]
        from dataclasses import replace

        catalog.add(replace(entry(), dataset="b"))  # same file, another dataset
    assert (tmp_path / "c.db.v2.bak").is_file()
