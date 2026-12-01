"""An in-memory log for the window: what the program did and what went wrong."""

from __future__ import annotations

import logging
from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class LogLine:
    """One log entry.

    Attributes:
        number: Running number; later entries have larger numbers.
        level: A ``logging`` level (``logging.INFO`` and so on).
        text: The formatted entry, possibly several lines (error details).
    """

    number: int
    level: int
    text: str


class LogBuffer(logging.Handler):
    """A logging handler that keeps the most recent entries.

    Safe to use from helper threads: ``emit`` is called under the handler's
    own lock, and readers get copies.
    """

    def __init__(self, capacity: int = 5000) -> None:
        """Keep at most ``capacity`` entries."""
        super().__init__(level=logging.DEBUG)
        self.setFormatter(logging.Formatter("%(asctime)s  %(levelname)-7s %(message)s", "%H:%M:%S"))
        self._lines: deque[LogLine] = deque(maxlen=capacity)
        self._count = 0

    def emit(self, record: logging.LogRecord) -> None:
        """Store one entry."""
        try:
            text = self.format(record)
        except Exception:  # a broken record must never break the program
            self.handleError(record)
            return
        self._count += 1
        self._lines.append(LogLine(self._count, record.levelno, text))

    def lines(self, after: int = 0, minimum: int = logging.DEBUG) -> list[LogLine]:
        """Entries newer than ``after`` with at least the given level."""
        self.acquire()
        try:
            return [line for line in self._lines if line.number > after and line.level >= minimum]
        finally:
            self.release()

    @property
    def last_number(self) -> int:
        """Number of the newest entry (``0`` if none yet)."""
        return self._count

    def clear(self) -> None:
        """Forget all entries (numbers keep counting)."""
        self.acquire()
        try:
            self._lines.clear()
        finally:
            self.release()
