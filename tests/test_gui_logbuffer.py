"""The in-memory log of the window."""

from __future__ import annotations

import logging

from exactly.gui.logbuffer import LogBuffer


def _logger(buffer: LogBuffer) -> logging.Logger:
    logger = logging.getLogger("exactly.test_logbuffer")
    logger.setLevel(logging.DEBUG)
    logger.handlers = [buffer]
    logger.propagate = False
    return logger


def test_entries_are_numbered_and_filtered_by_level() -> None:
    buffer = LogBuffer()
    logger = _logger(buffer)

    logger.debug("detail")
    logger.info("started")
    logger.warning("careful")

    assert [line.number for line in buffer.lines()] == [1, 2, 3]
    assert [line.level for line in buffer.lines(minimum=logging.WARNING)] == [logging.WARNING]
    assert [line.number for line in buffer.lines(after=2)] == [3]
    assert buffer.last_number == 3


def test_errors_keep_their_details() -> None:
    buffer = LogBuffer()
    logger = _logger(buffer)

    try:
        raise ValueError("boom")
    except ValueError:
        logger.exception("failed")

    (line,) = buffer.lines()
    assert "failed" in line.text and "ValueError: boom" in line.text


def test_only_the_newest_entries_are_kept_and_clear_forgets() -> None:
    buffer = LogBuffer(capacity=3)
    logger = _logger(buffer)
    for number in range(5):
        logger.info("entry %d", number)

    assert [line.text.split()[-1] for line in buffer.lines()] == ["2", "3", "4"]
    buffer.clear()
    assert buffer.lines() == []
    logger.info("again")
    assert buffer.lines()[0].number == 6
