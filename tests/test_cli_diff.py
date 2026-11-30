from __future__ import annotations

from pathlib import Path

import pytest
from openpyxl import Workbook

from exactly.cli import main
from exactly.cli.exit_codes import EXIT_CHANGES, EXIT_OK, EXIT_USAGE


def make_workbook(path: Path, rows: list[list[object]], sheet: str = "Data") -> Path:
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = sheet
    for row in rows:
        worksheet.append(row)
    workbook.save(path)
    return path


@pytest.fixture
def versions(tmp_path: Path) -> tuple[Path, Path]:
    old = make_workbook(tmp_path / "v1.xlsx", [["id", "name"], [1, "Anna"], [2, "Béla"]])
    new = make_workbook(tmp_path / "v2.xlsx", [["id", "name"], [1, "Anna K."], [3, "Cecil"]])
    return old, new


def test_diff_prints_report_to_stdout(
    versions: tuple[Path, Path], capsys: pytest.CaptureFixture
) -> None:
    old, new = versions

    code = main(["diff", str(old), str(new), "--key", "id"])

    out = capsys.readouterr().out
    assert code == EXIT_OK
    assert "Comparing v1.xlsx -> v2.xlsx" in out
    assert "Summary: 1 added, 1 removed, 1 modified rows (1 cells), 0 unchanged" in out
    assert 'name: "Anna" -> "Anna K."' in out


def test_exit_code_flag_signals_differences(versions: tuple[Path, Path]) -> None:
    old, new = versions

    assert main(["diff", str(old), str(new), "--key", "id", "--exit-code"]) == EXIT_CHANGES
    assert main(["diff", str(old), str(old), "--key", "id", "--exit-code"]) == EXIT_OK


def test_output_file_is_written_in_utf8(versions: tuple[Path, Path], tmp_path: Path) -> None:
    old, new = versions
    target = tmp_path / "report.txt"

    code = main(["diff", str(old), str(new), "--key", "id", "--output", str(target)])

    assert code == EXIT_OK
    assert "Béla" in target.read_text(encoding="utf-8")


def test_unwritable_output_is_a_clean_error(
    versions: tuple[Path, Path], tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    old, new = versions
    target = tmp_path / "missing_dir" / "report.txt"

    code = main(["diff", str(old), str(new), "--key", "id", "--output", str(target)])

    assert code == EXIT_USAGE
    assert "Cannot write" in capsys.readouterr().err


def test_unknown_key_column_is_a_clean_error(
    versions: tuple[Path, Path], capsys: pytest.CaptureFixture
) -> None:
    old, new = versions

    code = main(["diff", str(old), str(new), "--key", "nope"])

    err = capsys.readouterr().err
    assert code == EXIT_USAGE
    assert err.startswith("exactly: error: Key column 'nope' not found in the old file")
    assert "Traceback" not in err


def test_missing_file_is_a_clean_error(
    versions: tuple[Path, Path], tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    _, new = versions

    code = main(["diff", str(tmp_path / "gone.xlsx"), str(new), "--key", "id"])

    assert code == EXIT_USAGE
    assert "does not exist" in capsys.readouterr().err


def test_composite_key_and_sheet_options(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    old = make_workbook(tmp_path / "a.xlsx", [["x", "y", "v"], [1, "a", 1]], sheet="S")
    new = make_workbook(tmp_path / "b.xlsx", [["x", "y", "v"], [1, "a", 2]], sheet="S")

    code = main(
        ["diff", str(old), str(new), "--key", "x", "--key", "y", "--sheet", "S", "--exit-code"]
    )

    assert code == EXIT_CHANGES
    assert "v: 1 -> 2" in capsys.readouterr().out


def test_verbose_flag_works_after_the_command(
    versions: tuple[Path, Path], capsys: pytest.CaptureFixture
) -> None:
    old, new = versions

    main(["diff", str(old), str(new), "--key", "id", "-v"])

    assert "INFO: Compared" in capsys.readouterr().err


def test_comparing_files_without_key_is_a_clean_error(
    versions: tuple[Path, Path], capsys: pytest.CaptureFixture
) -> None:
    old, new = versions

    code = main(["diff", str(old), str(new)])

    assert code == EXIT_USAGE
    assert "needs at least one --key" in capsys.readouterr().err


def test_html_output_chosen_by_extension(versions: tuple[Path, Path], tmp_path: Path) -> None:
    old, new = versions
    target = tmp_path / "report.html"

    assert main(["diff", str(old), str(new), "--key", "id", "--output", str(target)]) == EXIT_OK

    assert target.read_text(encoding="utf-8").startswith("<!DOCTYPE html>")


def test_format_option_overrides_extension(versions: tuple[Path, Path], tmp_path: Path) -> None:
    old, new = versions
    as_text = tmp_path / "report.html"
    as_html = tmp_path / "report.txt"

    main(["diff", str(old), str(new), "--key", "id", "--format", "text", "--output", str(as_text)])
    main(["diff", str(old), str(new), "--key", "id", "--format", "html", "--output", str(as_html)])

    assert as_text.read_text(encoding="utf-8").startswith("Comparing")
    assert as_html.read_text(encoding="utf-8").startswith("<!DOCTYPE html>")
