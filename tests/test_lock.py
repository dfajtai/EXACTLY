from __future__ import annotations

import json
import socket
from pathlib import Path

import pytest

from exactly.cli.exit_codes import EXIT_LOCKED, exit_code_for
from exactly.errors import LockedError
from exactly.infrastructure.lock import ProjectLock, lock_path_for, pid_running


def write_lock(project: Path, **fields: object) -> Path:
    info = {
        "pid": 1,
        "host": socket.gethostname(),
        "user": "anna",
        "started": "2024-05-01T08:00:00Z",
        "activity": "gui",
    }
    info.update(fields)
    path = lock_path_for(project)
    path.write_text(json.dumps(info), encoding="utf-8")
    return path


def test_lock_is_created_and_removed(tmp_path: Path) -> None:
    project = tmp_path / "p.exactly"
    with ProjectLock(project, "snapshot") as lock:
        data = json.loads(lock.path.read_text(encoding="utf-8"))
        assert data["activity"] == "snapshot"
        assert data["host"] == socket.gethostname()
    assert not lock_path_for(project).exists()


def test_lock_is_removed_after_an_exception(tmp_path: Path) -> None:
    project = tmp_path / "p.exactly"
    with pytest.raises(RuntimeError), ProjectLock(project, "x"):
        raise RuntimeError("boom")
    assert not lock_path_for(project).exists()


def test_second_lock_is_refused_with_a_clear_message(tmp_path: Path) -> None:
    project = tmp_path / "p.exactly"
    with ProjectLock(project, "update"), pytest.raises(LockedError, match="update by .* on ") as e:
        ProjectLock(project, "snapshot").acquire()
    assert "--break-lock" in str(e.value)
    assert exit_code_for(e.value) == EXIT_LOCKED


def test_lock_of_another_host_is_never_stale(tmp_path: Path) -> None:
    project = tmp_path / "p.exactly"
    write_lock(project, host="some-other-machine", pid=2**22)
    with pytest.raises(LockedError, match="some-other-machine"):
        ProjectLock(project, "x").acquire()


def test_stale_lock_of_a_dead_process_is_replaced(tmp_path: Path) -> None:
    project = tmp_path / "p.exactly"
    write_lock(project, pid=2**22 + 12345)  # no such process
    with ProjectLock(project, "x") as lock:
        assert json.loads(lock.path.read_text(encoding="utf-8"))["activity"] == "x"


def test_lock_of_a_running_process_is_respected(tmp_path: Path) -> None:
    import os

    project = tmp_path / "p.exactly"
    write_lock(project, pid=os.getpid())
    with pytest.raises(LockedError):
        ProjectLock(project, "x").acquire()


def test_break_lock_overrides_and_unreadable_lock_needs_it(tmp_path: Path) -> None:
    project = tmp_path / "p.exactly"
    lock_path_for(project).write_text("not json", encoding="utf-8")
    with pytest.raises(LockedError, match="unreadable"):
        ProjectLock(project, "x").acquire()
    with ProjectLock(project, "x", break_lock=True):
        pass


def test_release_without_acquire_does_not_touch_foreign_lock(tmp_path: Path) -> None:
    project = tmp_path / "p.exactly"
    path = write_lock(project, host="other")
    ProjectLock(project, "x").release()
    assert path.exists()


def test_pid_running() -> None:
    import os

    assert pid_running(os.getpid())
    assert not pid_running(0)
    assert not pid_running(2**22 + 12345)
