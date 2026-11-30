import subprocess
import sys

import pytest

from exactly import __version__
from exactly.cli import EXIT_USAGE, main


def test_version_flag_prints_version(capsys: pytest.CaptureFixture) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--version"])

    assert excinfo.value.code == 0
    assert capsys.readouterr().out.strip() == "exactly " + __version__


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
    assert __version__ in result.stdout
