from __future__ import annotations

from pathlib import Path
from typing import Callable

import pytest

from exactly.cli import main
from exactly.cli.exit_codes import EXIT_CHANGES, EXIT_OK, EXIT_STORAGE, EXIT_USAGE

Maker = Callable[..., Path]

V1 = [["OrderId", "Name", "Qty"], [1, "Anna", 5], [2, "Béla", 7]]
V2 = [["OrderId", "Name", "Qty"], [1, "Anna", 6], [2, "Béla", 7], [3, "Cecil", 1]]
V3 = [["OrderId", "Name", "Qty"], [1, "Anna", 6], [3, "Cecil", 2]]


@pytest.fixture
def db(tmp_path: Path) -> Path:
    return tmp_path / "test.db"


def snap(db: Path, path: Path, *extra: str) -> int:
    return main(["snapshot", str(path), "--db", str(db), *extra])


@pytest.fixture
def filled(db: Path, tmp_path: Path, make_workbook: Maker) -> Path:
    """A database with three snapshots of dataset 'orders'."""
    for number, rows in enumerate((V1, V2, V3), start=1):
        path = make_workbook(tmp_path / f"orders_v{number}.xlsx", rows)
        key = ["--key", "OrderId"] if number == 1 else []
        label = ["--label", f"version {number}"]
        assert snap(db, path, "--dataset", "orders", *key, *label) == EXIT_OK
    return db


# --- snapshot -----------------------------------------------------------


def test_snapshot_reports_what_was_stored(
    db: Path, tmp_path: Path, make_workbook: Maker, capsys: pytest.CaptureFixture
) -> None:
    path = make_workbook(tmp_path / "orders.xlsx", V1)

    code = snap(db, path, "--key", "OrderId")

    assert code == EXIT_OK
    out = capsys.readouterr().out
    assert "Stored snapshot #1 of dataset 'orders' (2 rows, 3 columns)" in out
    assert db.is_file()


def test_new_dataset_needs_a_key(
    db: Path, tmp_path: Path, make_workbook: Maker, capsys: pytest.CaptureFixture
) -> None:
    path = make_workbook(tmp_path / "orders.xlsx", V1)

    assert snap(db, path) == EXIT_USAGE

    assert "is required for a new dataset" in capsys.readouterr().err
    assert not db.exists()


def test_later_snapshots_reuse_the_stored_key(filled: Path, capsys: pytest.CaptureFixture) -> None:
    assert main(["log", "--db", str(filled)]) == EXIT_OK

    assert "key: OrderId" in capsys.readouterr().out


def test_identical_file_is_refused_then_forced(
    db: Path, tmp_path: Path, make_workbook: Maker, capsys: pytest.CaptureFixture
) -> None:
    path = make_workbook(tmp_path / "orders.xlsx", V1)
    assert snap(db, path, "--key", "OrderId") == EXIT_OK
    capsys.readouterr()

    assert snap(db, path) == EXIT_USAGE
    assert "identical to snapshot #1" in capsys.readouterr().err

    assert snap(db, path, "--force") == EXIT_OK
    assert "snapshot #2" in capsys.readouterr().out


def test_different_key_for_existing_dataset_is_refused(
    filled: Path, tmp_path: Path, make_workbook: Maker, capsys: pytest.CaptureFixture
) -> None:
    path = make_workbook(tmp_path / "new.xlsx", V1 + [[9, "Zed", 1]])

    code = snap(filled, path, "--dataset", "orders", "--key", "Name")

    assert code == EXIT_USAGE
    assert "uses key column(s) 'OrderId'" in capsys.readouterr().err


def test_unknown_key_column_does_not_create_a_database(
    db: Path, tmp_path: Path, make_workbook: Maker, capsys: pytest.CaptureFixture
) -> None:
    path = make_workbook(tmp_path / "orders.xlsx", V1)

    assert snap(db, path, "--key", "Nope") == EXIT_USAGE

    assert "Key column 'Nope' not found" in capsys.readouterr().err
    assert not db.exists()


def test_bad_keys_are_stored_with_a_warning(
    db: Path, tmp_path: Path, make_workbook: Maker, capsys: pytest.CaptureFixture
) -> None:
    path = make_workbook(tmp_path / "d.xlsx", [["id", "v"], [1, "a"], [1, "b"], [None, "c"]])

    assert snap(db, path, "--key", "id") == EXIT_OK

    captured = capsys.readouterr()
    assert "3 rows have an empty or duplicated key" in captured.err
    assert "(3 rows, 2 columns)" in captured.out


# --- log ----------------------------------------------------------------


def test_log_lists_snapshots_with_labels(filled: Path, capsys: pytest.CaptureFixture) -> None:
    assert main(["log", "--db", str(filled)]) == EXIT_OK

    out = capsys.readouterr().out
    assert "Dataset 'orders' (key: OrderId)" in out
    assert "#1" in out and "#3" in out
    assert "version 2" in out
    assert "orders_v3.xlsx" in out


def test_log_of_missing_database_does_not_create_it(
    db: Path, capsys: pytest.CaptureFixture
) -> None:
    assert main(["log", "--db", str(db)]) == EXIT_USAGE

    assert "does not exist" in capsys.readouterr().err
    assert not db.exists()


def test_log_with_several_datasets_lists_all(
    filled: Path, tmp_path: Path, make_workbook: Maker, capsys: pytest.CaptureFixture
) -> None:
    other = make_workbook(tmp_path / "stock.xlsx", [["sku", "n"], ["a", 1]])
    assert snap(filled, other, "--key", "sku") == EXIT_OK
    capsys.readouterr()

    assert main(["log", "--db", str(filled)]) == EXIT_OK

    out = capsys.readouterr().out
    assert "Dataset 'orders'" in out and "Dataset 'stock'" in out


def test_corrupt_database_is_a_storage_error(db: Path, capsys: pytest.CaptureFixture) -> None:
    db.write_bytes(b"not a database at all" * 50)

    assert main(["log", "--db", str(db)]) == EXIT_STORAGE

    err = capsys.readouterr().err
    assert err.startswith("exactly: error: ")
    assert "Traceback" not in err


# --- diff between snapshots ---------------------------------------------


def test_diff_between_snapshot_numbers(filled: Path, capsys: pytest.CaptureFixture) -> None:
    code = main(["diff", "1", "2", "--db", str(filled), "--exit-code"])

    out = capsys.readouterr().out
    assert code == EXIT_CHANGES
    assert "Comparing orders #1 -> orders #2" in out
    assert "Summary: 1 added, 0 removed, 1 modified rows (1 cells), 1 unchanged" in out
    assert "Qty: 5 -> 6" in out


def test_diff_of_a_snapshot_with_itself_has_no_differences(
    filled: Path, capsys: pytest.CaptureFixture
) -> None:
    code = main(["diff", "2", "2", "--db", str(filled), "--exit-code"])

    assert code == EXIT_OK
    assert "No differences." in capsys.readouterr().out


def test_diff_unknown_snapshot_number(filled: Path, capsys: pytest.CaptureFixture) -> None:
    assert main(["diff", "1", "9", "--db", str(filled)]) == EXIT_USAGE

    assert "no snapshot #9" in capsys.readouterr().err


def test_diff_mixing_numbers_and_files_is_refused(
    filled: Path, tmp_path: Path, make_workbook: Maker, capsys: pytest.CaptureFixture
) -> None:
    path = make_workbook(tmp_path / "x.xlsx", V1)

    code = main(["diff", "1", str(path), "--db", str(filled)])

    assert code == EXIT_USAGE
    assert "not a mix" in capsys.readouterr().err


def test_diff_snapshots_rejects_file_options(filled: Path, capsys: pytest.CaptureFixture) -> None:
    code = main(["diff", "1", "2", "--db", str(filled), "--key", "OrderId"])

    assert code == EXIT_USAGE
    assert "--key cannot be used with snapshot numbers" in capsys.readouterr().err


def test_diff_needs_dataset_when_there_are_several(
    filled: Path, tmp_path: Path, make_workbook: Maker, capsys: pytest.CaptureFixture
) -> None:
    other = make_workbook(tmp_path / "stock.xlsx", [["sku"], ["a"]])
    assert snap(filled, other, "--key", "sku") == EXIT_OK
    capsys.readouterr()

    assert main(["diff", "1", "2", "--db", str(filled)]) == EXIT_USAGE
    assert "several datasets" in capsys.readouterr().err

    assert main(["diff", "1", "2", "--db", str(filled), "--dataset", "orders"]) == EXIT_OK


# --- history ------------------------------------------------------------


def test_history_shows_each_stage_of_a_row(filled: Path, capsys: pytest.CaptureFixture) -> None:
    code = main(["history", "2", "--db", str(filled)])

    out = capsys.readouterr().out
    assert code == EXIT_OK
    assert "History of OrderId=2 in dataset 'orders'" in out
    assert '+ appeared: Name="Béla", Qty=7' in out  # snapshot 1
    assert "(unchanged)" in out  # snapshot 2
    assert "- removed" in out  # snapshot 3


def test_history_shows_modified_cells(filled: Path, capsys: pytest.CaptureFixture) -> None:
    main(["history", "3", "--db", str(filled)])

    out = capsys.readouterr().out
    assert "Qty: 1 -> 2" in out
    assert "version 3" in out


def test_history_of_unknown_row(filled: Path, capsys: pytest.CaptureFixture) -> None:
    assert main(["history", "999", "--db", str(filled)]) == EXIT_USAGE

    assert "No row with key OrderId=999" in capsys.readouterr().err


def test_verbose_flag_prints_progress_for_snapshot(
    db: Path, tmp_path: Path, make_workbook: Maker, capsys: pytest.CaptureFixture
) -> None:
    path = make_workbook(tmp_path / "orders.xlsx", V1)

    snap(db, path, "--key", "OrderId", "-v")

    assert "INFO: Stored snapshot #1" in capsys.readouterr().err


# --- content hash and document properties -------------------------------


def test_resaved_file_with_the_same_data_is_refused(
    db: Path, tmp_path: Path, make_workbook: Maker, capsys: pytest.CaptureFixture
) -> None:
    first = make_workbook(tmp_path / "a.xlsx", V1)
    resaved = make_workbook(tmp_path / "b.xlsx", V1, keywords="touched")  # other bytes
    assert snap(db, first, "--key", "OrderId", "--dataset", "d") == EXIT_OK
    capsys.readouterr()

    assert snap(db, resaved, "--dataset", "d") == EXIT_USAGE

    assert "has the same data as snapshot #1" in capsys.readouterr().err


def test_reordered_rows_count_as_the_same_data(
    db: Path, tmp_path: Path, make_workbook: Maker, capsys: pytest.CaptureFixture
) -> None:
    first = make_workbook(tmp_path / "a.xlsx", V1)
    reordered = make_workbook(tmp_path / "b.xlsx", [V1[0], V1[2], V1[1]])
    assert snap(db, first, "--key", "OrderId", "--dataset", "d") == EXIT_OK
    capsys.readouterr()

    assert snap(db, reordered, "--dataset", "d") == EXIT_USAGE
    assert snap(db, reordered, "--dataset", "d", "--force") == EXIT_OK


def test_log_shows_who_saved_each_version(
    db: Path, tmp_path: Path, make_workbook: Maker, capsys: pytest.CaptureFixture
) -> None:
    path = make_workbook(tmp_path / "a.xlsx", V1, lastModifiedBy="Béla")
    assert snap(db, path, "--key", "OrderId") == EXIT_OK
    capsys.readouterr()

    assert main(["log", "--db", str(db)]) == EXIT_OK

    out = capsys.readouterr().out
    assert "Saved by" in out
    assert "Béla" in out


def test_log_details_lists_hashes_size_and_properties(
    db: Path, tmp_path: Path, make_workbook: Maker, capsys: pytest.CaptureFixture
) -> None:
    path = make_workbook(
        tmp_path / "a.xlsx",
        V1,
        creator="Anna",
        lastModifiedBy="Béla",
        title="Orders",
        keywords="q1",
    )
    assert snap(db, path, "--key", "OrderId") == EXIT_OK
    capsys.readouterr()

    assert main(["log", "--db", str(db), "--details"]) == EXIT_OK

    out = capsys.readouterr().out
    assert "#1 details" in out
    assert f"{path.stat().st_size} bytes" in out
    assert "File SHA-256:" in out and "Content SHA-256:" in out
    assert "Created by:  Anna" in out
    assert "Saved by:    Béla" in out
    assert "Title:       Orders" in out
    assert "Keywords:    q1" in out


def test_no_author_leaves_names_out_but_keeps_the_rest(
    db: Path, tmp_path: Path, make_workbook: Maker, capsys: pytest.CaptureFixture
) -> None:
    path = make_workbook(tmp_path / "a.xlsx", V1, creator="Anna", lastModifiedBy="Béla", title="T")
    assert snap(db, path, "--key", "OrderId", "--no-author") == EXIT_OK
    capsys.readouterr()

    assert main(["log", "--db", str(db), "--details"]) == EXIT_OK

    out = capsys.readouterr().out
    assert "Anna" not in out and "Béla" not in out
    assert "Title:       T" in out


def test_history_shows_who_saved_the_version(
    db: Path, tmp_path: Path, make_workbook: Maker, capsys: pytest.CaptureFixture
) -> None:
    path = make_workbook(tmp_path / "a.xlsx", V1, lastModifiedBy="Béla")
    assert snap(db, path, "--key", "OrderId") == EXIT_OK
    capsys.readouterr()

    assert main(["history", "1", "--db", str(db)]) == EXIT_OK

    assert "(saved by Béla," in capsys.readouterr().out
