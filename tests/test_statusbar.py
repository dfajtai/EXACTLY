"""The rules of the status lamp (the widgets are checked by hand)."""

from __future__ import annotations

import pytest

from exactly.gui.lamp import ERROR, OK, WARN, lamp_level


@pytest.mark.parametrize(
    ("busy", "last", "pending", "expected"),
    [
        (False, OK, False, OK),  # ready
        (True, OK, False, WARN),  # working: yellow
        (True, ERROR, False, WARN),  # a new task is running: not red any more
        (False, ERROR, False, ERROR),  # the last action failed
        (False, ERROR, True, ERROR),  # red wins over "not saved"
        (False, WARN, False, WARN),  # a warning was logged
        (False, OK, True, WARN),  # something is waiting to be saved
    ],
)
def test_lamp_level(busy: bool, last: str, pending: bool, expected: str) -> None:
    assert lamp_level(busy, last, pending) == expected
