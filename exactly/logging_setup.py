"""Logging configuration for the application.

Modules obtain their logger with ``logging.getLogger(__name__)`` and never
configure handlers themselves. The CLI calls :func:`configure_logging` once
at startup.

Output rules:

* Console (stderr): ``WARNING`` by default, ``INFO`` with ``-v``, ``DEBUG``
  with ``-vv``. Results of commands go to stdout and are not logging.
* Optional log file: always ``DEBUG`` with timestamps, UTF-8.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from exactly.errors import InputError

LOGGER_NAME = "exactly"

_MANAGED_ATTR = "_exactly_managed"
_CONSOLE_FORMAT = "%(levelname)s: %(message)s"
_CONSOLE_DEBUG_FORMAT = "%(levelname)s [%(name)s] %(message)s"
_FILE_FORMAT = "%(asctime)s %(levelname)-8s %(name)s: %(message)s"


def console_level(verbosity: int) -> int:
    """Map the number of ``-v`` flags to a logging level.

    Args:
        verbosity: Count of ``-v`` flags, ``0`` or more.

    Returns:
        ``WARNING`` for 0, ``INFO`` for 1, ``DEBUG`` for 2 or more.
    """
    if verbosity <= 0:
        return logging.WARNING
    if verbosity == 1:
        return logging.INFO
    return logging.DEBUG


def configure_logging(verbosity: int = 0, log_file: Path | None = None) -> None:
    """Install console and optional file handlers on the ``exactly`` logger.

    Safe to call more than once: handlers installed by a previous call are
    replaced, never duplicated.

    Args:
        verbosity: Count of ``-v`` flags for the console level.
        log_file: If given, also write a full ``DEBUG`` log to this file.

    Raises:
        InputError: If the log file cannot be opened.
    """
    reset_logging()
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(logging.DEBUG)

    level = console_level(verbosity)
    console = logging.StreamHandler(sys.stderr)
    console.setLevel(level)
    console.setFormatter(
        logging.Formatter(_CONSOLE_DEBUG_FORMAT if level == logging.DEBUG else _CONSOLE_FORMAT)
    )
    _install(logger, console)

    if log_file is not None:
        try:
            file_handler = logging.FileHandler(log_file, encoding="utf-8")
        except OSError as exc:
            raise InputError(f"Cannot open log file '{log_file}': {exc.strerror or exc}.") from exc
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(logging.Formatter(_FILE_FORMAT))
        _install(logger, file_handler)


def reset_logging() -> None:
    """Remove and close every handler installed by :func:`configure_logging`."""
    logger = logging.getLogger(LOGGER_NAME)
    for handler in list(logger.handlers):
        if getattr(handler, _MANAGED_ATTR, False):
            logger.removeHandler(handler)
            handler.close()


def _install(logger: logging.Logger, handler: logging.Handler) -> None:
    """Attach ``handler`` to ``logger`` and mark it as managed by this module."""
    setattr(handler, _MANAGED_ATTR, True)
    logger.addHandler(handler)
