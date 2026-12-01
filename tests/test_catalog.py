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
