from __future__ import annotations

from pathlib import Path

import pytest

from exactly.domain.models import ChangeKind
from exactly.errors import InputError
from exactly.services.history import key_candidates, row_history
from exactly.services.snapshot import take_snapshot


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        (["10042"], [("10042",), (10042,)]),
        (["abc"], [("abc",)]),
        (["2.5"], [("2.5",), (2.5,)]),
        (["1.0"], [("1.0",), (1,)]),
        (["  x  "], [("x",)]),
        (["1", "a"], [("1", "a"), (1, "a")]),
    ],
)
def test_key_candidates(values: list[str], expected: list[tuple[object, ...]]) -> None:
    assert key_candidates(values) == expected


def test_history_follows_a_row_through_all_snapshots(tmp_path: Path, make_workbook) -> None:
    db = tmp_path / "x.db"
    versions = [
        [["id", "qty"], [1, 5], [2, 1]],  # 1: row 1 appears
        [["id", "qty"], [1, 5], [2, 1]],  # 2: unchanged
        [["id", "qty"], [1, 6], [2, 1]],  # 3: modified
        [["id", "qty"], [2, 1]],  # 4: removed
        [["id", "qty"], [2, 1]],  # 5: still gone (no entry)
        [["id", "qty"], [1, 9], [2, 1]],  # 6: reappears
    ]
    for number, rows in enumerate(versions, start=1):
        path = make_workbook(tmp_path / f"v{number}.xlsx", rows)
        take_snapshot(db, path, ["id"], dataset="d", force=True)

    history = row_history(db, "d", ["1"])

    assert [e.snapshot.seq for e in history.entries] == [1, 2, 3, 4, 6]
    kinds = [[c.kind for c in e.changes] for e in history.entries]
    assert kinds == [
        [ChangeKind.ADDED],
        [],
        [ChangeKind.MODIFIED],
        [ChangeKind.REMOVED],
        [ChangeKind.ADDED],
    ]
    modified = history.entries[2].changes[0]
    assert (modified.column, modified.old, modified.new) == ("qty", 5, 6)
    assert [e.present for e in history.entries] == [True, True, True, False, True]


def test_history_finds_text_keys_and_composite_keys(tmp_path: Path, make_workbook) -> None:
    db = tmp_path / "x.db"
    path = make_workbook(tmp_path / "a.xlsx", [["a", "b", "v"], ["X", 1, "p"], ["Y", 2, "q"]])
    take_snapshot(db, path, ["a", "b"], dataset="d")

    history = row_history(db, "d", ["Y", "2"])

    assert history.key_text == ("Y", "2")
    assert len(history.entries) == 1


def test_history_of_unknown_row_is_an_error(tmp_path: Path, make_workbook) -> None:
    db = tmp_path / "x.db"
    path = make_workbook(tmp_path / "a.xlsx", [["id"], [1]])
    take_snapshot(db, path, ["id"], dataset="d")

    with pytest.raises(InputError, match="No row with key id=99"):
        row_history(db, "d", ["99"])


def test_history_needs_one_value_per_key_column(tmp_path: Path, make_workbook) -> None:
    db = tmp_path / "x.db"
    path = make_workbook(tmp_path / "a.xlsx", [["a", "b"], [1, 2]])
    take_snapshot(db, path, ["a", "b"], dataset="d")

    with pytest.raises(InputError, match="2 key column"):
        row_history(db, "d", ["1"])
