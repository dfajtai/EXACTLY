"""Entry script of ``exactly-gui.exe``, built without a console window (see build.bat)."""

from __future__ import annotations

import sys

from exactly.gui_entry import main

if __name__ == "__main__":
    sys.exit(main())
