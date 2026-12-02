"""The words of the About window and the details for a bug report (no widgets)."""

from __future__ import annotations

import platform
from pathlib import Path

# The same words as the introduction of README.md (a test keeps them equal).
NAME = "EXcel Archiving and Change Tracking Log for Years"
SUMMARY = (
    "Track changes for Excel tables, like Word's Track Changes but computed after the fact: "
    "feed EXACTLY successive versions of a workbook and it tells you which rows were added, "
    "removed or modified, cell by cell, and keeps a history you can query years later."
)

# The letters of the name that spell EXACTLY (bold in the window).
PARTS = (
    ("EX", True),
    ("cel ", False),
    ("A", True),
    ("rchiving and ", False),
    ("C", True),
    ("hange ", False),
    ("T", True),
    ("racking ", False),
    ("L", True),
    ("og for ", False),
    ("Y", True),
    ("ears", False),
)


def about_details(version: str, catalog: Path, settings: Path, tk_version: str = "") -> str:
    """The facts worth pasting into a bug report, as plain text."""
    lines = [
        f"EXACTLY {version}",
        f"Python {platform.python_version()}" + (f", Tk {tk_version}" if tk_version else ""),
        platform.platform(),
        f"Catalog: {catalog}",
        f"Settings: {settings}",
    ]
    return "\n".join(lines)
