"""Advisory lock file that marks an open work session on a project.

The lock does not replace SQLite's own locking. It tells people and programs
that something longer than one transaction (a batch run, a GUI session) is
going on. See ARCHITECTURE.md section 15.5.2.
"""

from __future__ import annotations

import getpass
import json
import logging
import os
import socket
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import TracebackType

from exactly import __version__
from exactly.errors import LockedError

logger = logging.getLogger(__name__)

LOCK_SUFFIX = ".lock"

_STILL_ACTIVE = 259  # Windows exit code of a running process


def lock_path_for(project: Path) -> Path:
    """Return the lock file belonging to a project file."""
    return project.with_name(project.name + LOCK_SUFFIX)


def pid_running(pid: int) -> bool:
    """Whether a process with this id exists on this machine (best effort)."""
    if pid <= 0:
        return False
    if sys.platform == "win32":
        return _pid_running_windows(pid)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # exists, but belongs to someone else
    except OSError:
        return False
    return True


def _pid_running_windows(pid: int) -> bool:  # pragma: no cover - Windows only
    """Windows variant of :func:`pid_running`, using the Win32 API."""
    import ctypes

    kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    try:
        code = ctypes.c_ulong()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return True
        return bool(code.value == _STILL_ACTIVE)
    finally:
        kernel32.CloseHandle(handle)


class ProjectLock:
    """Context manager that holds the lock file of a project.

    >>> with ProjectLock(Path("project.exactly"), "snapshot"):  # doctest: +SKIP
    ...     pass

    Args:
        project: The project (database) file the lock belongs to.
        activity: Short description stored in the lock, such as ``snapshot``.
        break_lock: Replace an existing lock even if its owner may be alive.
    """

    def __init__(self, project: Path, activity: str, break_lock: bool = False) -> None:
        """Prepare the lock; nothing is created until it is acquired."""
        self.path = lock_path_for(project)
        self._activity = activity
        self._break = break_lock
        self._held = False

    def __enter__(self) -> ProjectLock:
        """Take the lock, or raise ``LockedError``."""
        self.acquire()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Release the lock, whatever happened inside the block."""
        self.release()

    def acquire(self) -> None:
        """Create the lock file atomically.

        Raises:
            LockedError: If another session holds the lock, or the lock file
                cannot be created.
        """
        for _ in range(2):
            try:
                self._create()
            except FileExistsError:
                self._deal_with_existing()
                continue
            except OSError as exc:
                raise LockedError(f"Cannot create lock file '{self.path}': {exc}.") from exc
            self._held = True
            logger.debug("Lock taken: %s", self.path)
            return
        raise LockedError(f"Cannot take the lock '{self.path}': it keeps reappearing.")

    def release(self) -> None:
        """Remove the lock file if this object created it."""
        if not self._held:
            return
        self._held = False
        try:
            self.path.unlink()
        except OSError:
            logger.warning("Could not remove lock file %s", self.path)
        else:
            logger.debug("Lock released: %s", self.path)

    def _create(self) -> None:
        """Write the lock file; fails with ``FileExistsError`` if it exists."""
        info = {
            "pid": os.getpid(),
            "host": socket.gethostname(),
            "user": _user(),
            "started": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "version": __version__,
            "activity": self._activity,
        }
        descriptor = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(info, handle)

    def _deal_with_existing(self) -> None:
        """Remove a stale or broken lock, or raise ``LockedError``."""
        info = _read(self.path)
        if self._break:
            logger.warning("Breaking existing lock %s (%s)", self.path, _describe(info))
        elif info is not None and _is_stale(info):
            logger.warning("Replacing stale lock %s (%s)", self.path, _describe(info))
        else:
            raise LockedError(
                f"The project is locked ({_describe(info)}). "
                f"If that session is gone, delete '{self.path}' or use --break-lock."
            )
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass
        except OSError as exc:
            raise LockedError(f"Cannot remove lock file '{self.path}': {exc}.") from exc


def _user() -> str:
    """Name of the current user, or ``unknown``."""
    try:
        return getpass.getuser()
    except Exception:  # noqa: BLE001 - getuser can fail in many environment-specific ways
        return "unknown"


def _read(path: Path) -> dict[str, object] | None:
    """Read a lock file; ``None`` if it is unreadable or not a lock."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _is_stale(info: dict[str, object]) -> bool:
    """A lock is stale if it comes from this host and its process is gone."""
    pid = info.get("pid")
    if info.get("host") != socket.gethostname() or not isinstance(pid, int):
        return False
    return not pid_running(pid)


def _describe(info: dict[str, object] | None) -> str:
    """Describe a lock for messages."""
    if info is None:
        return "unreadable lock file"
    return (
        f"{info.get('activity', '?')} by {info.get('user', '?')} on {info.get('host', '?')}, "
        f"since {info.get('started', '?')}, process {info.get('pid', '?')}"
    )
