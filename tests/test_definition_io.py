from __future__ import annotations

from pathlib import Path

import pytest

from exactly.domain.definition import ColumnDef, ColumnRole, ColumnType, Definition, TableDef
from exactly.errors import InputError
from exactly.infrastructure.definition_io import load_definition, save_definition


def _definition() -> Definition:
    table = TableDef(
        "hr",
        (ColumnDef("Név", ColumnType.TEXT, ColumnRole.KEY), ColumnDef("Bér", ColumnType.INTEGER)),
        sheet="Munka1",
    )
    return Definition("HR", (table,))


def test_save_and_load_round_trip_with_accents(tmp_path: Path) -> None:
    path = tmp_path / "d.json"

    save_definition(_definition(), path)

    assert "Név" in path.read_text(encoding="utf-8")
    assert load_definition(path) == _definition()


def test_load_reports_missing_file(tmp_path: Path) -> None:
    with pytest.raises(InputError, match="does not exist"):
        load_definition(tmp_path / "none.json")


def test_load_reports_bad_json_with_position(tmp_path: Path) -> None:
    path = tmp_path / "d.json"
    path.write_text('{"format": 1,\n "name": }', encoding="utf-8")

    with pytest.raises(InputError, match=r"not valid JSON \(line 2"):
        load_definition(path)


def test_load_names_the_file_in_validation_errors(tmp_path: Path) -> None:
    path = tmp_path / "d.json"
    path.write_text('{"format": 9}', encoding="utf-8")

    with pytest.raises(InputError, match="d.json.*Unsupported definition format"):
        load_definition(path)


def test_save_reports_unwritable_path(tmp_path: Path) -> None:
    with pytest.raises(InputError, match="Cannot write"):
        save_definition(_definition(), tmp_path / "no_such_dir" / "d.json")
