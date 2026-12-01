"""The ``gui`` command: open the graphical interface."""

from __future__ import annotations

import argparse

from exactly.cli.exit_codes import EXIT_OK
from exactly.errors import InputError


def run(args: argparse.Namespace) -> int:
    """Open the window.

    Args:
        args: Parsed ``gui`` arguments.

    Returns:
        ``EXIT_OK`` when the window was closed normally.

    Raises:
        InputError: If tkinter is not installed or no display is available.
    """
    try:
        from exactly.gui.app import run_gui
    except ImportError as exc:  # tkinter is optional on some Linux installs
        raise InputError(f"The graphical interface needs tkinter ({exc}).") from exc
    run_gui(args.file, args.project)
    return EXIT_OK
