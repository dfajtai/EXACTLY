"""Project file behavior through the command line: lock, backups, definitions."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

import pytest

from exactly.cli import main
from exactly.cli.exit_codes import EXIT_LOCKED, EXIT_OK, EXIT_USAGE
from exactly.infrastructure.lock import ProjectLock, lock_path_for
from exactly.infrastructure.storage import backup_path

Make = Callable[..., Path]


@pytest.fixture
def workbook(make_workbook: Make, tmp_path: Path) -> Path:
    return make_workbook(tmp_path / "a.xlsx", [["id", "v"], [1, "x"], [2, "y"]])


def test_snapshot_refuses_a_locked_project_and_break_lock_overrides(
    workbook: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "p.exactly"
    args = ["snapshot", str(workbook), "--key", "id", "--db", str(db)]
    with ProjectLock(db, "gui"):
        assert main(args) == EXIT_LOCKED
        assert "locked" in capsys.readouterr().err
        assert not db.exists()
        assert main([*args, "--break-lock"]) == EXIT_OK
    assert db.exists()


def test_lock_is_released_after_a_failing_snapshot(tmp_path: Path) -> None:
    db = tmp_path / "p.exactly"
    code = main(["snapshot", str(tmp_path / "missing.xlsx"), "--key", "id", "--db", str(db)])
    assert code == EXIT_USAGE
    assert not lock_path_for(db).exists()


def test_compact_and_backup_count(workbook: Path, tmp_path: Path) -> None:
    db = tmp_path / "p.exactly"
    main(["snapshot", str(workbook), "--key", "id", "--db", str(db)])

    assert main(["compact", "--db", str(db), "--backups", "2"]) == EXIT_OK
    assert backup_path(db, 1).is_file()
    assert main(["compact", "--db", str(db), "--backups", "0"]) == EXIT_OK
    assert main(["log", "--db", str(db)]) == EXIT_OK


def test_negative_backup_count_is_a_usage_error(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["compact", "--db", str(tmp_path / "p.exactly"), "--backups", "-1"])
    assert exc.value.code == 2


def test_compact_of_a_missing_project(tmp_path: Path) -> None:
    assert main(["compact", "--db", str(tmp_path / "none.exactly")]) == EXIT_USAGE


def test_export_definition_round_trip(
    workbook: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "p.exactly"
    definition = tmp_path / "d.json"
    exported = tmp_path / "out.json"
    main(["define", str(workbook), "--output", str(definition), "--name", "t"])
    data = json.loads(definition.read_text(encoding="utf-8"))
    data["tables"][0]["columns"][0]["role"] = "key"
    definition.write_text(json.dumps(data), encoding="utf-8")
    main(["snapshot", str(workbook), "--definition", str(definition), "--db", str(db)])
    capsys.readouterr()

    assert main(["export-definition", str(exported), "--db", str(db)]) == EXIT_OK

    stored = json.loads(exported.read_text(encoding="utf-8"))
    assert stored["tables"][0]["columns"][0]["role"] == "key"
    assert (
        main(["snapshot", str(workbook), "--definition", str(exported), "--db", str(db), "--force"])
        == EXIT_OK
    )


def test_export_definition_without_a_stored_definition(
    workbook: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "p.exactly"
    main(["snapshot", str(workbook), "--key", "id", "--db", str(db)])
    capsys.readouterr()

    assert main(["export-definition", str(tmp_path / "o.json"), "--db", str(db)]) == EXIT_USAGE
    assert "without a definition" in capsys.readouterr().err
