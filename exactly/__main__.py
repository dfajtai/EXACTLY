"""Entry point for ``python -m exactly`` and the Nuitka-built executable."""

from __future__ import annotations

import sys

from exactly.cli import main

if __name__ == "__main__":
    sys.exit(main())
