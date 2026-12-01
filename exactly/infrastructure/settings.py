"""User settings: a small JSON file in the user's configuration folder.

Only the choices that make sense for every project live here (where the
catalog is, how many backups to keep, whether author names are stored). It is
read tolerantly: a missing or damaged file means the defaults.
"""

from __future__ import annotations

import json
import logging
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

from exactly.errors import InputError

logger = logging.getLogger(__name__)

SETTINGS_ENV = "EXACTLY_SETTINGS"
MAX_BACKUPS = 99


@dataclass(frozen=True)
class Settings:
    """General behaviour of the program.

    Attributes:
        catalog_path: Where the catalog file is; ``None`` for the default place.
        backups_keep: Backup copies kept when a project file is rewritten.
        include_author: Store the author names found in workbooks.
        label_with_time: Put the time into the automatic version label
            (otherwise only the date).
        backup_before_store: Make a backup copy of the project before new
            versions are stored (safer, slower for large projects).
    """

    catalog_path: str | None = None
    backups_keep: int = 3
    include_author: bool = True
    label_with_time: bool = False
    backup_before_store: bool = False


def settings_path(environ: dict[str, str] | None = None) -> Path:
    r"""Return where the settings file lives.

    ``EXACTLY_SETTINGS`` wins; else ``%APPDATA%\EXACTLY\settings.json`` on
    Windows, ``$XDG_CONFIG_HOME/exactly/settings.json`` or
    ``~/.config/exactly/settings.json`` elsewhere.
    """
    env = dict(os.environ) if environ is None else environ
    if env.get(SETTINGS_ENV):
        return Path(env[SETTINGS_ENV])
    if sys.platform == "win32" and env.get("APPDATA"):
        return Path(env["APPDATA"]) / "EXACTLY" / "settings.json"
    base = env.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "exactly" / "settings.json"


def load_settings(path: Path | None = None) -> Settings:
    """Read the settings; defaults for a missing or unusable file or value."""
    target = path or settings_path()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Settings()
    except (OSError, ValueError) as exc:
        logger.warning("Ignoring unreadable settings file '%s': %s", target, exc)
        return Settings()
    if not isinstance(data, dict):
        logger.warning("Ignoring settings file '%s': not an object", target)
        return Settings()
    defaults = Settings()
    catalog = data.get("catalog_path")
    backups = data.get("backups_keep")
    return Settings(
        catalog_path=catalog if isinstance(catalog, str) and catalog.strip() else None,
        backups_keep=(
            backups
            if isinstance(backups, int)
            and not isinstance(backups, bool)
            and 0 <= backups <= MAX_BACKUPS
            else defaults.backups_keep
        ),
        include_author=_flag(data, "include_author", defaults.include_author),
        label_with_time=_flag(data, "label_with_time", defaults.label_with_time),
        backup_before_store=_flag(data, "backup_before_store", defaults.backup_before_store),
    )


def save_settings(settings: Settings, path: Path | None = None) -> Path:
    """Write the settings (through a temporary file, so a crash cannot damage them).

    Returns:
        The file that was written.

    Raises:
        InputError: If the file cannot be written.
    """
    target = path or settings_path()
    temporary = target.with_name(target.name + ".tmp")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary.write_text(
            json.dumps(asdict(settings), indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        os.replace(temporary, target)
    except OSError as exc:
        raise InputError(f"Cannot save settings to '{target}': {exc.strerror or exc}.") from exc
    return target


def settings_from_values(
    catalog_path: str,
    backups: str,
    include_author: bool,
    label_with_time: bool,
    backup_before_store: bool = False,
) -> Settings:
    """Build settings from what was typed in a form.

    Raises:
        InputError: If the number of backups is not a whole number from 0 to 99.
    """
    text = backups.strip()
    if not (text.isascii() and text.isdigit() and int(text) <= MAX_BACKUPS):
        raise InputError(f"Backups must be a whole number from 0 to {MAX_BACKUPS}.")
    return Settings(
        catalog_path=catalog_path.strip() or None,
        backups_keep=int(text),
        include_author=include_author,
        label_with_time=label_with_time,
        backup_before_store=backup_before_store,
    )


def _flag(data: dict[str, object], name: str, default: bool) -> bool:
    """A yes/no value from the file, or the default."""
    value = data.get(name)
    return value if isinstance(value, bool) else default
