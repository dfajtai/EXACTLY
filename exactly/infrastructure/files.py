"""Small file helpers."""

from __future__ import annotations

import hashlib
from pathlib import Path

from exactly.errors import InputError

_CHUNK_SIZE = 1024 * 1024


def sha256_of(path: Path) -> str:
    """Return the SHA-256 of a file as a lower-case hex string.

    Args:
        path: The file to hash.

    Returns:
        The 64-character hex digest.

    Raises:
        InputError: If the file cannot be read.
    """
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(_CHUNK_SIZE), b""):
                digest.update(chunk)
    except OSError as exc:
        raise InputError(f"Cannot read '{path}': {exc.strerror or exc}.") from exc
    return digest.hexdigest()
