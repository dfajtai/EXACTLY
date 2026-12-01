"""Small file helpers."""

from __future__ import annotations

import hashlib
import os
from datetime import datetime, timezone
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


def file_facts(path: Path) -> tuple[int, str]:
    """Return the size and modification time of a file as the OS reports them.

    Args:
        path: The file to inspect.

    Returns:
        Size in bytes and the modification time as UTC
        ``YYYY-MM-DDTHH:MM:SSZ``.

    Raises:
        InputError: If the file cannot be inspected.
    """
    try:
        stat = path.stat()
    except OSError as exc:
        raise InputError(f"Cannot read '{path}': {exc.strerror or exc}.") from exc
    modified = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc)
    return stat.st_size, modified.strftime("%Y-%m-%dT%H:%M:%SZ")


def file_owner(path: Path) -> str | None:
    """Return the name of the file's owner, if the platform tells it.

    Best effort and informational only. Implemented for POSIX systems; on
    Windows it returns ``None``.
    """
    try:
        import pwd

        return pwd.getpwuid(os.stat(path).st_uid).pw_name
    except (ImportError, KeyError, OSError):
        return None
