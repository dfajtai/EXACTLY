"""Catalog and batch commands through the command line."""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Callable

import pytest

from exactly.cli import main
from exactly.cli.exit_codes import EXIT_BATCH_FAILED, EXIT_CHANGES, EXIT_OK, EXIT_USAGE
from exactly.infrastructure.lock import ProjectLock

Make = Callable[..., Path]


@pytest.fixture
def catalog(tmp_path: Path) -> list[str]:
    return ["--catalog", str(tmp_path / "cat" / "catalog.db")]


def settle(path: Path) -> None:
    """Make a file look old, like one saved a while ago."""
    old = time.time() - 3600
    os.utime(path, (old, old))


def add(make_workbook: Make, tmp_path: Path, catalog: list[str], name: str = "a") -> Path:
    book = make_workbook(tmp_path / f"{name}.xlsx", [["id", "v"], [1, "x"], [2, "y"]])
    settle(book)
    code = main(
        [
            "catalog",
            "add",
            str(book),
            "--project",
            str(tmp_path / f"{name}.exactly"),
            "--key",
            "id",
            *catalog,
        ]
    )
    assert code == EXIT_OK
    return book


def test_add_list_edit_remove(
    make_workbook: Make, tmp_path: Path, catalog: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    book = add(make_workbook, tmp_path, catalog)
    capsys.readouterr()

    assert main(["catalog", "list", *catalog]) == EXIT_OK
    listing = capsys.readouterr().out
    assert "new" in listing and str(book) in listing

    assert main(["catalog", "edit", "1", "--disable", "--note", "paused", *catalog]) == EXIT_OK
    main(["catalog", "list", *catalog])
    listing = capsys.readouterr().out
    assert "disabled" in listing and "paused" in listing

    assert main(["catalog", "remove", "1", *catalog]) == EXIT_OK
    assert book.exists()
    main(["catalog", "list", *catalog])
    assert "empty" in capsys.readouterr().out


def test_add_needs_a_key_for_a_new_project_and_an_existing_file(
    make_workbook: Make, tmp_path: Path, catalog: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    book = make_workbook(tmp_path / "a.xlsx", [["id"], [1]])
    assert (
        main(["catalog", "add", str(book), "--project", str(tmp_path / "p"), *catalog])
        == EXIT_USAGE
    )
    assert "--key" in capsys.readouterr().err
    missing = ["catalog", "add", str(tmp_path / "no.xlsx"), "--project", "p", "--key", "id"]
    assert main([*missing, *catalog]) == EXIT_USAGE


def test_list_does_not_create_a_catalog(tmp_path: Path, catalog: list[str]) -> None:
    assert main(["catalog", "list", *catalog]) == EXIT_USAGE
    assert not (tmp_path / "cat").exists()


def test_update_snapshots_changes_and_skips_the_rest(
    make_workbook: Make, tmp_path: Path, catalog: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    book = add(make_workbook, tmp_path, catalog)
    capsys.readouterr()

    assert main(["update", "--all", *catalog]) == EXIT_OK
    assert "updated" in capsys.readouterr().out

    assert main(["update", "--all", *catalog]) == EXIT_OK
    assert "unchanged" in capsys.readouterr().out

    make_workbook(book, [["id", "v"], [1, "x"], [2, "CHANGED"]])
    assert main(["update", "1", *catalog]) == EXIT_OK
    assert "snapshot #2" in capsys.readouterr().out

    # Saved again with the same data: new file, but nothing new to store.
    make_workbook(book, [["id", "v"], [2, "CHANGED"], [1, "x"]])
    main(["update", "--all", *catalog])
    assert "unchanged" in capsys.readouterr().out

    main(["log", "--db", str(tmp_path / "a.exactly")])
    assert "#2" in capsys.readouterr().out


def test_update_labels_the_new_version_with_the_day_the_file_was_saved(
    make_workbook: Make, tmp_path: Path, catalog: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    book = add(make_workbook, tmp_path, catalog)
    main(["update", "--all", *catalog])
    make_workbook(book, [["id", "v"], [1, "x"], [2, "CHANGED"]])
    stamp = time.mktime((2024, 5, 29, 17, 0, 0, 0, 0, -1))
    os.utime(book, (stamp, stamp))
    main(["update", "1", *catalog])
    capsys.readouterr()

    main(["log", "--db", str(tmp_path / "a.exactly")])
    assert "2024-05-29" in capsys.readouterr().out


def test_quick_edit_with_the_same_size_is_still_noticed(
    make_workbook: Make, tmp_path: Path, catalog: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    book = make_workbook(tmp_path / "a.xlsx", [["id", "v"], [1, "x"]])
    main(["catalog", "add", str(book), "--project", str(tmp_path / "p"), "--key", "id", *catalog])
    main(["update", "--all", *catalog])
    capsys.readouterr()

    make_workbook(book, [["id", "v"], [1, "y"]])  # same size, same second
    main(["update", "--all", *catalog])

    assert "updated" in capsys.readouterr().out


def test_dry_run_writes_nothing(
    make_workbook: Make, tmp_path: Path, catalog: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    add(make_workbook, tmp_path, catalog)
    capsys.readouterr()

    assert main(["update", "--all", "--dry-run", *catalog]) == EXIT_OK
    assert "would-update" in capsys.readouterr().out
    assert not (tmp_path / "a.exactly").exists()


def test_one_failing_entry_does_not_stop_the_others(
    make_workbook: Make, tmp_path: Path, catalog: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    first = add(make_workbook, tmp_path, catalog, "a")
    add(make_workbook, tmp_path, catalog, "b")
    capsys.readouterr()
    first.unlink()

    code = main(["update", "--all", *catalog])

    out = capsys.readouterr().out
    assert code == EXIT_BATCH_FAILED
    assert "failed" in out and "updated" in out and "missing" in out
    assert (tmp_path / "b.exactly").exists()


def test_locked_project_fails_only_that_entry(
    make_workbook: Make, tmp_path: Path, catalog: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    add(make_workbook, tmp_path, catalog, "a")
    add(make_workbook, tmp_path, catalog, "b")
    capsys.readouterr()

    with ProjectLock(tmp_path / "a.exactly", "gui"):
        code = main(["update", "--all", *catalog])

    assert code == EXIT_BATCH_FAILED
    assert "locked" in capsys.readouterr().out
    assert (tmp_path / "b.exactly").exists()


def test_disabled_entries_are_skipped(
    make_workbook: Make, tmp_path: Path, catalog: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    add(make_workbook, tmp_path, catalog)
    main(["catalog", "edit", "1", "--disable", *catalog])
    capsys.readouterr()

    main(["update", "--all", *catalog])

    assert "skipped" in capsys.readouterr().out


def test_update_without_selection_is_a_usage_error(catalog: list[str]) -> None:
    assert main(["update", *catalog]) == EXIT_USAGE


def test_compare_writes_a_report_per_entry(
    make_workbook: Make, tmp_path: Path, catalog: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    book = add(make_workbook, tmp_path, catalog)
    main(["update", "--all", *catalog])
    reports = tmp_path / "reports"
    capsys.readouterr()

    main(["compare", "--all", "--output-dir", str(reports), *catalog])
    assert "needs at least two" in capsys.readouterr().out

    make_workbook(book, [["id", "v"], [1, "x"], [2, "CHANGED"]])
    main(["update", "--all", *catalog])
    capsys.readouterr()

    code = main(["compare", "--all", "--output-dir", str(reports), "--exit-code", *catalog])

    assert code == EXIT_CHANGES
    files = list(reports.glob("*.html"))
    assert [f.name for f in files] == ["a.xlsx_1-2.html"]
    assert "CHANGED" in files[0].read_text(encoding="utf-8")

    main(["compare", "--all", "--output-dir", str(reports), "--format", "text", *catalog])
    assert (reports / "a.xlsx_1-2.txt").is_file()
