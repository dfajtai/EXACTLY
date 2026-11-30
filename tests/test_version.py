from __future__ import annotations

from pathlib import Path

import exactly


def test_version_matches_version_file() -> None:
    version_file = Path(__file__).resolve().parent.parent / "VERSION"
    assert version_file.read_text(encoding="utf-8").strip() == exactly.__version__


def test_display_version_starts_with_v_and_version() -> None:
    shown = exactly.display_version()
    assert shown.startswith(f"v{exactly.__version__}")
    suffix = shown[len(f"v{exactly.__version__}") :]
    assert suffix == "" or (suffix.startswith(".") and suffix[1:].isalnum())
