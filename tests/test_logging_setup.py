import logging
from pathlib import Path

import pytest

from exactly.errors import InputError
from exactly.logging_setup import LOGGER_NAME, configure_logging, console_level, reset_logging


@pytest.mark.parametrize(
    ("verbosity", "level"),
    [(0, logging.WARNING), (1, logging.INFO), (2, logging.DEBUG), (5, logging.DEBUG)],
)
def test_console_level_mapping(verbosity: int, level: int) -> None:
    assert console_level(verbosity) == level


def test_configure_twice_does_not_duplicate_handlers() -> None:
    configure_logging(0)
    configure_logging(1)

    managed = [
        h for h in logging.getLogger(LOGGER_NAME).handlers if getattr(h, "_exactly_managed", False)
    ]
    assert len(managed) == 1


def test_reset_removes_managed_handlers_only() -> None:
    logger = logging.getLogger(LOGGER_NAME)
    foreign = logging.NullHandler()
    logger.addHandler(foreign)
    configure_logging(0)

    reset_logging()

    assert foreign in logger.handlers
    assert not [h for h in logger.handlers if getattr(h, "_exactly_managed", False)]
    logger.removeHandler(foreign)


def test_console_respects_verbosity(capsys: pytest.CaptureFixture) -> None:
    configure_logging(0)
    log = logging.getLogger(LOGGER_NAME + ".test")

    log.info("hidden")
    log.warning("shown")

    err = capsys.readouterr().err
    assert "shown" in err
    assert "hidden" not in err


def test_file_gets_debug_even_when_console_is_quiet(tmp_path: Path) -> None:
    log_file = tmp_path / "x.log"
    configure_logging(0, log_file)

    logging.getLogger(LOGGER_NAME + ".test").debug("detail ő")
    reset_logging()

    assert "detail ő" in log_file.read_text(encoding="utf-8")


def test_unopenable_log_file_raises_input_error(tmp_path: Path) -> None:
    with pytest.raises(InputError, match="Cannot open log file"):
        configure_logging(0, tmp_path / "missing" / "x.log")
