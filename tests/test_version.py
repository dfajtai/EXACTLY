from __future__ import annotations

from pathlib import Path

import exactly


def test_package_version_extends_version_file() -> None:
    """VERSION holds MAJOR.MINOR.0; the hook may only raise the patch number."""
    version_file = Path(__file__).resolve().parent.parent / "VERSION"
    base = version_file.read_text(encoding="utf-8").strip()
    assert exactly.__version__.startswith(base.rsplit(".", 1)[0] + ".")
    assert all(part.isdigit() for part in exactly.__version__.split("."))
