from __future__ import annotations

from exactly.domain.fingerprint import content_hash
from exactly.domain.models import Table

BASE = Table(("id", "name"), ((1, "Anna"), (2, "Béla")))


def test_hash_is_a_sha256_hex_digest() -> None:
    digest = content_hash(BASE)

    assert len(digest) == 64
    assert int(digest, 16) >= 0


def test_same_data_same_hash() -> None:
    assert content_hash(BASE) == content_hash(Table(("id", "name"), ((1, "Anna"), (2, "Béla"))))


def test_row_order_is_ignored() -> None:
    assert content_hash(BASE) == content_hash(Table(("id", "name"), ((2, "Béla"), (1, "Anna"))))


def test_column_order_is_ignored() -> None:
    swapped = Table(("name", "id"), (("Anna", 1), ("Béla", 2)))

    assert content_hash(BASE) == content_hash(swapped)


def test_a_changed_value_changes_the_hash() -> None:
    changed = Table(("id", "name"), ((1, "Anna"), (2, "Bela")))

    assert content_hash(BASE) != content_hash(changed)


def test_added_and_removed_rows_change_the_hash() -> None:
    more = Table(("id", "name"), (*BASE.rows, (3, "Cecil")))
    fewer = Table(("id", "name"), BASE.rows[:1])

    assert len({content_hash(BASE), content_hash(more), content_hash(fewer)}) == 3


def test_duplicate_rows_are_counted() -> None:
    once = Table(("id",), ((1,),))
    twice = Table(("id",), ((1,), (1,)))

    assert content_hash(once) != content_hash(twice)


def test_column_names_matter() -> None:
    renamed = Table(("id", "title"), BASE.rows)

    assert content_hash(BASE) != content_hash(renamed)


def test_value_types_matter() -> None:
    as_int = Table(("v",), ((1,),))
    as_text = Table(("v",), (("1",),))
    as_bool = Table(("v",), ((True,),))
    blank = Table(("v",), ((None,),))

    assert len({content_hash(t) for t in (as_int, as_text, as_bool, blank)}) == 4


def test_cells_cannot_be_shifted_between_rows_unnoticed() -> None:
    first = Table(("a", "b"), ((1, 2), (3, 4)))
    second = Table(("a", "b"), ((1, 4), (3, 2)))

    assert content_hash(first) != content_hash(second)
