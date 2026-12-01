"""Process exit codes and the mapping from exceptions to them."""

from __future__ import annotations

from exactly.errors import InputError, LockedError, StorageError

EXIT_OK = 0
EXIT_CHANGES = 1  # reserved: ``diff --exit-code`` when differences exist
EXIT_USAGE = 2  # bad command line or bad input file
EXIT_STORAGE = 3  # database problem
EXIT_INTERNAL = 4  # unexpected error, i.e. a bug
EXIT_LOCKED = 5  # project is locked by another work session
EXIT_BATCH_FAILED = 6  # a batch run finished, but some entries failed
EXIT_INTERRUPTED = 130  # Ctrl+C, the shell convention


def exit_code_for(exc: BaseException) -> int:
    """Return the exit code that reports ``exc`` to the calling process.

    Args:
        exc: The exception that ended the command.

    Returns:
        A specific code for known errors, ``EXIT_INTERNAL`` for anything else.
    """
    if isinstance(exc, InputError):
        return EXIT_USAGE
    if isinstance(exc, LockedError):
        return EXIT_LOCKED
    if isinstance(exc, StorageError):
        return EXIT_STORAGE
    return EXIT_INTERNAL
