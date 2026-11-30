"""EXACTLY: Excel Archiving and Change Tracking Log for Years."""

from __future__ import annotations

import logging

__version__ = "0.1.0"

# Library convention: stay silent unless the application configures logging.
logging.getLogger(__name__).addHandler(logging.NullHandler())
