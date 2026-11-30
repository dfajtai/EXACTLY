"""Content fingerprint of a table.

Two tables with the same data get the same fingerprint, however the file was
produced: re-saving a workbook changes its bytes but not its content hash. The
comparison in ``differ`` ignores row and column order, so the fingerprint does
too. Pure logic, no I/O.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence

from exactly.domain.models import CellValue, Table


def content_hash(table: Table) -> str:
    """Return a SHA-256 over the data of a table.

    Equal hashes mean the tables hold the same columns and the same multiset
    of rows, ignoring row order and column order. Values are compared
    exactly, including their type (``1`` differs from ``True`` and from
    ``"1"``); the tolerance used by the differ for floats does not apply.

    Args:
        table: The table to fingerprint, with normalized values.

    Returns:
        A 64-character lower-case hex digest.
    """
    order = sorted(range(len(table.columns)), key=lambda i: table.columns[i])
    columns = [table.columns[i] for i in order]
    row_digests = sorted(_digest([row[i] for i in order]) for row in table.rows)

    outer = hashlib.sha256()
    outer.update(_encode(columns).encode("utf-8"))
    for digest in row_digests:
        outer.update(digest.encode("ascii"))
    return outer.hexdigest()


def _digest(values: Sequence[CellValue]) -> str:
    """Hash one row."""
    return hashlib.sha256(_encode(values).encode("utf-8")).hexdigest()


def _encode(values: Sequence[object]) -> str:
    """Canonical JSON for a list of values."""
    return json.dumps(list(values), ensure_ascii=False, separators=(",", ":"))
