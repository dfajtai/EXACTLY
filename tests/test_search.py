"""Searching rows, listing column values, and filtered series."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

import pytest

from exactly.domain.filters import Condition, Filter, Join, Op
from exactly.errors import InputError
from exactly.services.compare import compare_snapshots
from exactly.services.search import column_values, search_snapshot
from exactly.services.series import collect_series
from exactly.services.snapshot import take_snapshot

Make = Callable[..., Path]
HEADER = ["Id", "Dept", "Pay"]


@pytest.fixture
def project(make_workbook: Make, tmp_path: Path) -> Path:
    versions = [
        [["1", "A", 10], ["2", "A", 20], ["3", "B", 30]],
        [["1", "A", 15], ["2", "B", 20], ["3", "B", 30], ["4", "A", 40]],
    ]
    path = tmp_path / "p.exactly"
    for number, rows in enumerate(versions, start=1):
        book = make_workbook(tmp_path / f"v{number}.xlsx", [HEADER, *rows])
        take_snapshot(path, book, ["Id"], dataset="d")
    return path


def test_column_values_count_and_combine_versions(project: Path) -> None:
    one = column_values(project, "d", [1], "Dept")
    assert one.values == ("A", "B") and one.counts == (2, 1)
    both = column_values(project, "d", [1, 2], "Dept")
    assert both.counts == (4, 3) and not both.truncated


def test_search_snapshot(project: Path) -> None:
    flt = Filter((Condition("Pay", Op.RANGE, ("15", "30")),))
    result = search_snapshot(project, "d", 2, flt)
    assert [r[0] for r in result.rows] == ["1", "2", "3"]
    assert (result.total, result.searched) == (3, 4)
    assert search_snapshot(project, "d", 2, flt, limit=1).total == 3
    assert len(search_snapshot(project, "d", 2, None).rows) == 4
    with pytest.raises(InputError):
        search_snapshot(project, "d", 2, Filter((Condition("Nope", Op.EMPTY),)))


def test_series_keeps_keys_matching_in_any_version(project: Path) -> None:
    flt = Filter((Condition("Dept", Op.EQUALS, ("A",)),))
    data = collect_series(project, "d", "Pay", flt)
    assert [s.key for s in data.series] == ["1", "2", "4"]  # 2 was in A in version 1
    assert [s.key for s in collect_series(project, "d", "Pay").series] == ["1", "2", "3", "4"]


def test_snapshot_diff_with_filter(project: Path) -> None:
    flt = Filter(
        (Condition("Dept", Op.EQUALS, ("A",)), Condition("Pay", Op.GREATER, ("30",))),
        (Join.OR,),
    )
    _, result = compare_snapshots(project, "d", 1, 2, where=flt)
    assert {c.key for c in result.changes} == {("1",), ("2",), ("4",)}
    assert result.where is not None
