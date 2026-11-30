import argparse
import subprocess
import sys
from pathlib import Path

import pytest

from exactly import display_version
from exactly.cli import main
from exactly.cli.exit_codes import (
    EXIT_INTERNAL,
    EXIT_INTERRUPTED,
    EXIT_STORAGE,
    EXIT_USAGE,
)
from exactly.errors import InputError, StorageError


def _raising(exc: BaseException):
    def dispatch(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
        raise exc

    return dispatch


def test_version_flag_prints_version(capsys: pytest.CaptureFixture) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--version"])

    assert excinfo.value.code == 0
    assert capsys.readouterr().out.strip() == "exactly " + display_version()


def test_no_arguments_prints_help_and_returns_usage_code(
    capsys: pytest.CaptureFixture,
) -> None:
    assert main([]) == EXIT_USAGE
    assert "usage: exactly" in capsys.readouterr().out


def test_module_entry_point_runs() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "exactly", "--version"],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert display_version() in result.stdout


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (InputError("File 'a.xlsx' does not exist."), EXIT_USAGE),
        (StorageError("Database is locked."), EXIT_STORAGE),
    ],
)
def test_expected_errors_give_one_line_and_specific_exit_code(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
    error: Exception,
    code: int,
) -> None:
    monkeypatch.setattr("exactly.cli.app.dispatch", _raising(error))

    assert main([]) == code

    captured = capsys.readouterr()
    assert captured.err.strip() == "exactly: error: " + str(error)
    assert "Traceback" not in captured.err


def test_unexpected_error_is_contained_and_hides_traceback(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    monkeypatch.setattr("exactly.cli.app.dispatch", _raising(ZeroDivisionError("boom")))

    assert main([]) == EXIT_INTERNAL

    err = capsys.readouterr().err
    assert "Unexpected error" in err
    assert "Traceback" not in err
    assert "boom" not in err


def test_double_verbose_shows_traceback_on_stderr(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    monkeypatch.setattr("exactly.cli.app.dispatch", _raising(ZeroDivisionError("boom")))

    assert main(["-vv"]) == EXIT_INTERNAL

    err = capsys.readouterr().err
    assert "Traceback" in err
    assert "boom" in err


def test_keyboard_interrupt_returns_130(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    monkeypatch.setattr("exactly.cli.app.dispatch", _raising(KeyboardInterrupt()))

    assert main([]) == EXIT_INTERRUPTED
    assert "Interrupted" in capsys.readouterr().err


def test_log_file_receives_debug_log_with_traceback(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    log_file = tmp_path / "exactly.log"
    monkeypatch.setattr("exactly.cli.app.dispatch", _raising(ZeroDivisionError("boom")))

    assert main(["--log-file", str(log_file)]) == EXIT_INTERNAL

    text = log_file.read_text(encoding="utf-8")
    assert "Unexpected error" in text
    assert "ZeroDivisionError: boom" in text


def test_unwritable_log_file_is_reported_not_raised(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    missing_dir = tmp_path / "nope" / "exactly.log"

    assert main(["--log-file", str(missing_dir)]) == EXIT_USAGE

    assert "Cannot open log file" in capsys.readouterr().err
