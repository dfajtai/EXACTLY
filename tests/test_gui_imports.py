"""Every GUI module must import on the oldest supported Python (3.8).

This catches runtime-evaluated type aliases that only newer Pythons accept.
Without tkinter (as in the 3.8 test environment) a stand-in module is used.
"""

from __future__ import annotations

import importlib
import sys
from unittest.mock import MagicMock

import pytest

MODULES = [
    "exactly.gui.about",
    "exactly.gui.app",
    "exactly.gui.backup_dialog",
    "exactly.gui.catalog_panel",
    "exactly.gui.changes_page",
    "exactly.gui.changes_panel",
    "exactly.gui.chart_panel",
    "exactly.gui.help",
    "exactly.gui.shell",
    "exactly.gui.statusbar",
    "exactly.gui.log_panel",
    "exactly.gui.dialogs",
    "exactly.gui.filter_bar",
    "exactly.gui.filter_dialog",
    "exactly.gui.search_panel",
    "exactly.gui.settings_dialog",
    "exactly.gui.tasks",
]
TK_NAMES = ["tkinter", "tkinter.ttk", "tkinter.filedialog", "tkinter.messagebox"] + [
    "tkinter.simpledialog",
    "tkinter.font",
]


@pytest.mark.parametrize("module", MODULES)
def test_gui_module_imports(module: str, monkeypatch: pytest.MonkeyPatch) -> None:
    try:
        import tkinter  # noqa: F401
    except ImportError:
        for name in TK_NAMES:
            monkeypatch.setitem(sys.modules, name, MagicMock())
    for loaded in [m for m in sys.modules if m.startswith("exactly.gui.")]:
        monkeypatch.delitem(sys.modules, loaded)

    importlib.import_module(module)
