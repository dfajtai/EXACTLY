"""Cell value normalization.

Excel files written by different Excel versions, or edited by hand, differ in
cosmetic ways that must not count as changes: ``1`` versus ``1.0``, trailing
spaces, a date stored with or without a time of midnight. Normalizing every
cell right after reading removes those differences before anything is
stored or compared.
"""

from __future__ import annotations

import datetime
import math
import unicodedata

from exactly.domain.models import CellValue

# Floats up to this magnitude are exactly representable, so an integral value
# can safely become an int.
_MAX_EXACT_INT = 2**53


def normalize_cell(value: object) -> CellValue:
    """Convert a raw cell value into a canonical, comparable form.

    Rules:

    * ``None`` and blank text become ``None``.
    * Text is stripped and Unicode-normalized to NFC.
    * Integral floats become ``int`` (``1.0`` is ``1``); ``-0.0`` is ``0``.
    * ``nan`` and infinities become the strings ``"nan"``, ``"inf"`` and
      ``"-inf"`` so that they compare equal to themselves.
    * Dates and times become ISO 8601 text. A date-time at exactly midnight
      is written as a plain date.
    * Durations and any other type become their ``str`` form.

    Args:
        value: Raw value as delivered by the Excel reader.

    Returns:
        A string, int, float, bool or ``None``.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return _normalize_float(value)
    if isinstance(value, str):
        return _normalize_text(value)
    if isinstance(value, datetime.datetime):
        return _normalize_datetime(value)
    if isinstance(value, (datetime.date, datetime.time)):
        return value.isoformat()
    return _normalize_text(str(value))


def normalize_name(name: object) -> str:
    """Canonical form of a column name: NFC, whitespace runs become one space.

    Excel headers often contain line breaks inside a name. Header names and
    ``--key`` names both go through this function, so a key can be typed on one
    line.

    Args:
        name: Raw header cell or user-supplied name.

    Returns:
        The cleaned name (possibly empty).
    """
    return " ".join(unicodedata.normalize("NFC", str(name)).split())


def _normalize_text(text: str) -> str | None:
    """Strip, NFC-normalize and turn blank text into ``None``."""
    cleaned = unicodedata.normalize("NFC", text).strip()
    return cleaned or None


def _normalize_float(number: float) -> int | float | str:
    """Return an int for integral floats and a string for non-finite ones."""
    if math.isnan(number):
        return "nan"
    if math.isinf(number):
        return "inf" if number > 0 else "-inf"
    if number.is_integer() and abs(number) < _MAX_EXACT_INT:
        return int(number)
    return number


def _normalize_datetime(moment: datetime.datetime) -> str:
    """Write midnight date-times as dates, all others as ISO 8601."""
    if moment.time() == datetime.time(0, 0) and moment.tzinfo is None:
        return moment.date().isoformat()
    return moment.isoformat()
