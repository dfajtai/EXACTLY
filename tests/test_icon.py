"""The embedded window icon is real PNG data."""

from __future__ import annotations

import base64

from exactly.gui.icon_data import ICONS


def test_embedded_icons_are_png_of_the_stated_size() -> None:
    assert sorted(ICONS) == [16, 32, 64, 128]
    for size, data in ICONS.items():
        raw = base64.b64decode(data)
        assert raw[:8] == b"\x89PNG\r\n\x1a\n"
        width, height = int.from_bytes(raw[16:20], "big"), int.from_bytes(raw[20:24], "big")
        assert (width, height) == (size, size)
