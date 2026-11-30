from __future__ import annotations

from pathlib import Path

import exactly


def test_version_file_matches_package_version() -> None:
    version_file = Path(__file__).resolve().parent.parent / "VERSION"
    assert version_file.read_text(encoding="utf-8").strip() == exactly.__version__
