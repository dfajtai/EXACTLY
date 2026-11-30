from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from openpyxl import Workbook

from exactly.logging_setup import reset_logging


@pytest.fixture(autouse=True)
def _clean_logging() -> Iterator[None]:
    """Make sure no test leaks logging handlers into the next one."""
    yield
    reset_logging()


@pytest.fixture
def make_workbook() -> Callable[..., Path]:
    """Return a function that writes a small synthetic workbook."""

    def make(
        path: Path,
        rows: list[list[object]],
        sheet: str = "Data",
        **properties: object,
    ) -> Path:
        """Write ``rows``; keyword arguments set document properties."""
        workbook = Workbook()
        worksheet = workbook.active
        worksheet.title = sheet
        for row in rows:
            worksheet.append(row)
        for name, value in properties.items():
            setattr(workbook.properties, name, value)
        workbook.save(path)
        return path

    return make
