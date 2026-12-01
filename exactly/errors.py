"""Exception hierarchy for expected, user-reportable failures.

Any layer may raise these. Only the CLI turns them into messages and exit
codes. Anything that is *not* an ``ExactlyError`` is a bug and is reported
as an unexpected error.

When re-raising from a lower-level exception, always chain it
(``raise InputError("...") from exc``) so the cause stays in the log.
"""

from __future__ import annotations


class ExactlyError(Exception):
    """Base class for all expected errors.

    The string form of the exception is shown to the user as is, so it must
    be a complete, human-readable sentence without a traceback.
    """


class InputError(ExactlyError):
    """The user supplied something unusable.

    Examples: a missing or unreadable file, an unsupported file format, an
    unknown sheet or key column, an invalid option value.
    """


class DuplicateSnapshotError(InputError):
    """The data equals the latest snapshot of the dataset, so nothing was stored."""


class StorageError(ExactlyError):
    """The snapshot database could not be opened, read or written."""


class LockedError(ExactlyError):
    """The project is in use by another work session (see the lock file)."""
