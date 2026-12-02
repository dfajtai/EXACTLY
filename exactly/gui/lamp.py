"""The rules of the status lamp: green, yellow or red (no widgets)."""

from __future__ import annotations

OK = "ok"
WARN = "warn"
ERROR = "error"

LAMP_COLOURS = {OK: "#22c55e", WARN: "#f59e0b", ERROR: "#ef4444"}
LAMP_NAMES = {OK: "green", WARN: "yellow", ERROR: "red"}


def lamp_level(busy: bool, last: str, pending: bool) -> str:
    """The level the lamp shows.

    Working or an unsaved change is yellow; a failed last action is red (until the
    next action replaces it); otherwise the last message's level (green or yellow).

    Args:
        busy: Whether a task is running.
        last: Level of the last message: ``ok``, ``warn`` or ``error``.
        pending: Whether something is waiting to be saved.
    """
    if busy:
        return WARN
    if last == ERROR:
        return ERROR
    if last == WARN or pending:
        return WARN
    return OK
