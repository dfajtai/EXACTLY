from __future__ import annotations

from collections.abc import Iterator

import pytest

from exactly.logging_setup import reset_logging


@pytest.fixture(autouse=True)
def _clean_logging() -> Iterator[None]:
    """Make sure no test leaks logging handlers into the next one."""
    yield
    reset_logging()
