"""Version of the program: ``vMAJOR.MINOR.PATCH.<commit id>``.

``__version__`` is raised by hand (together with the ``VERSION`` file and the
changelog). The commit id comes from ``exactly/_build.py``, which the
``post-commit`` hook and ``build.bat`` generate; without it the id is read
from git, and left out if git is not available.
"""

from __future__ import annotations

import importlib
import subprocess
from pathlib import Path

__version__ = "0.1.5"


def commit_id() -> str | None:
    """Return the short id of the commit this program was built from, if known."""
    try:
        return str(importlib.import_module("exactly._build").COMMIT) or None
    except (ImportError, AttributeError):
        pass
    try:
        result = subprocess.run(  # noqa: S603
            ["git", "rev-parse", "--short", "HEAD"],  # noqa: S607
            cwd=Path(__file__).resolve().parent,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip() or None if result.returncode == 0 else None


def display_version() -> str:
    """Return the version for display, for example ``v0.1.0.8b203bd``."""
    commit = commit_id()
    return f"v{__version__}.{commit}" if commit else f"v{__version__}"
