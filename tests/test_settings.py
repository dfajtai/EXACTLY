"""User settings and the catalog location that follows from them."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from exactly.errors import InputError
from exactly.infrastructure.catalog import default_catalog_path
from exactly.infrastructure.settings import (
    Settings,
    load_settings,
    save_settings,
    settings_from_values,
    settings_path,
)


def test_missing_file_means_defaults(tmp_path: Path) -> None:
    assert load_settings(tmp_path / "none.json") == Settings()


def test_save_and_load_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "sub" / "settings.json"
    wanted = Settings(
        catalog_path="/x/c.db", backups_keep=7, include_author=False, label_with_time=True
    )

    save_settings(wanted, path)

    assert load_settings(path) == wanted
    assert not path.with_name("settings.json.tmp").exists()


@pytest.mark.parametrize("text", ["not json", "[1, 2]", ""])
def test_damaged_file_means_defaults(tmp_path: Path, text: str) -> None:
    path = tmp_path / "s.json"
    path.write_text(text)

    assert load_settings(path) == Settings()


def test_bad_values_fall_back_one_by_one(tmp_path: Path) -> None:
    path = tmp_path / "s.json"
    path.write_text(
        json.dumps({"backups_keep": 500, "include_author": "yes", "catalog_path": "  "})
    )

    assert load_settings(path) == Settings()


@pytest.mark.parametrize("backups", ["", "-1", "abc", "100", "2.5"])
def test_form_values_are_checked(backups: str) -> None:
    with pytest.raises(InputError, match="Backups"):
        settings_from_values("", backups, True, False)


def test_form_values_become_settings() -> None:
    result = settings_from_values("  /c.db ", "4", False, True)

    assert result == Settings("/c.db", 4, False, True)
    assert settings_from_values("", "0", True, False).catalog_path is None


def test_settings_path_honours_the_environment(tmp_path: Path) -> None:
    assert settings_path({"EXACTLY_SETTINGS": str(tmp_path / "a.json")}) == tmp_path / "a.json"


def test_catalog_location_order(tmp_path: Path) -> None:
    config = tmp_path / "s.json"
    save_settings(Settings(catalog_path=str(tmp_path / "mine.db")), config)
    env = {"EXACTLY_SETTINGS": str(config)}

    assert default_catalog_path(env) == tmp_path / "mine.db"
    assert default_catalog_path({**env, "EXACTLY_CATALOG": str(tmp_path / "env.db")}) == (
        tmp_path / "env.db"
    )
