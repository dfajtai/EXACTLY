"""Entry of the windowless program: ``exactly-gui.exe`` and ``pythonw -m exactly.gui_entry``.

Without a console the standard streams do not exist, so nothing printed would
ever be seen. This entry keeps what the program writes and shows it in a
message box when it matters: an error that stops the window from opening, or the
text of ``--help`` and ``--version``. Warnings written while the window is open
stay out of the way (the Log page has them).
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Sequence

TITLE = "EXACTLY"
_KEEP = 20_000  # characters of output to remember


class _Capture:
    """A write-only text stream that remembers the last few thousand characters."""

    def __init__(self) -> None:
        self._text = ""

    def write(self, text: str) -> int:
        """Remember text (only the end of a long output)."""
        self._text = (self._text + text)[-_KEEP:]
        return len(text)

    def flush(self) -> None:
        """Nothing to do."""

    def isatty(self) -> bool:
        """Never a terminal."""
        return False

    def text(self) -> str:
        """What was written."""
        return self._text


def _load_cli() -> Callable[[Sequence[str]], int]:
    """Import the command line entry (late, so an import problem can be shown)."""
    from exactly.cli import main

    return main


def show_message(text: str, error: bool) -> None:
    """Show a message in a box; never fails (without a display there is nobody to tell)."""
    try:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        show = messagebox.showerror if error else messagebox.showinfo
        show(TITLE, text, parent=root)
        root.destroy()
        return
    except Exception:  # no tkinter or no display: try the system box
        pass
    if sys.platform == "win32":
        try:
            import ctypes

            icon = 0x10 if error else 0x40
            ctypes.windll.user32.MessageBoxW(None, text, TITLE, icon)  # type: ignore[attr-defined]
        except Exception:  # nothing more to try
            pass


def main(argv: Sequence[str] | None = None) -> int:
    """Open the window; report problems in a box when there is no console.

    Args:
        argv: Arguments after the program name (a workbook, ``--project FILE``).
            Defaults to ``sys.argv[1:]``.

    Returns:
        Process exit code (0 when the window was closed normally).
    """
    windowless = sys.stdout is None or sys.stderr is None
    capture = _Capture()
    if sys.stdout is None:
        sys.stdout = capture
    if sys.stderr is None:
        sys.stderr = capture
    args = list(sys.argv[1:] if argv is None else argv)
    asked_for_text = False  # --help or --version end with SystemExit
    try:
        top_level = args[:1] in (["--version"], ["-h"], ["--help"])
        code = _load_cli()(args if top_level else ["gui", *args])
    except SystemExit as exc:
        asked_for_text = True
        code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
    except Exception as exc:  # e.g. an import problem before the program can report anything
        capture.write(f"{TITLE} could not start: {exc}")
        code = 1
    if windowless:
        text = capture.text().strip()
        if code != 0:
            show_message(text or f"{TITLE} could not start (exit code {code}).", error=True)
        elif asked_for_text and text:
            show_message(text, error=False)
    return code


if __name__ == "__main__":
    sys.exit(main())
