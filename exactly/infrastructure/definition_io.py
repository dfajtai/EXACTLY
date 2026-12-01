"""Read and write definition files (JSON, UTF-8)."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from exactly.domain.definition import Definition, definition_from_dict, definition_to_dict
from exactly.errors import InputError

logger = logging.getLogger(__name__)


def definition_to_json(definition: Definition) -> str:
    """Return the definition as pretty-printed JSON, ending with a newline."""
    return json.dumps(definition_to_dict(definition), indent=2, ensure_ascii=False) + "\n"


def load_definition(path: Path) -> Definition:
    """Read and validate a definition file.

    Args:
        path: The JSON file.

    Returns:
        The definition.

    Raises:
        InputError: If the file is missing, unreadable, not valid JSON, or not
            a valid definition. The message names the file.
    """
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        raise InputError(f"Definition file '{path}' does not exist.") from None
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"Cannot read definition file '{path}': {exc}.") from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError(
            f"Definition file '{path}' is not valid JSON (line {exc.lineno}, "
            f"column {exc.colno}): {exc.msg}."
        ) from exc
    try:
        definition = definition_from_dict(data)
    except InputError as exc:
        raise InputError(f"Definition file '{path}': {exc}") from exc
    logger.info("Loaded definition '%s' from %s", definition.name, path)
    return definition


def definition_from_json(text: str) -> Definition:
    """Parse definition text that was stored in a project file.

    Raises:
        InputError: If the text is not a valid definition.
    """
    try:
        return definition_from_dict(json.loads(text))
    except ValueError as exc:
        raise InputError(f"The stored definition is not valid JSON: {exc}.") from exc


def save_definition(definition: Definition, path: Path) -> None:
    """Write a definition file.

    Raises:
        InputError: If the file cannot be written.
    """
    try:
        path.write_text(definition_to_json(definition), encoding="utf-8")
    except OSError as exc:
        raise InputError(f"Cannot write '{path}': {exc.strerror or exc}.") from exc
    logger.info("Saved definition '%s' to %s", definition.name, path)
