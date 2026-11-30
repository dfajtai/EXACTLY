"""EXACTLY: Excel Archiving and Change Tracking Log for Years."""

from __future__ import annotations

import logging

from exactly._version import __version__, display_version

__all__ = ["__version__", "display_version"]

# Library convention: stay silent unless the application configures logging.
logging.getLogger(__name__).addHandler(logging.NullHandler())
