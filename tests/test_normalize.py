import datetime

import pytest

from exactly.domain.normalize import normalize_cell, normalize_name


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, None),
        ("", None),
        ("   ", None),
        (" ", None),
        ("  abc  ", "abc"),
        ("line1\nline2", "line1\nline2"),
        (1, 1),
        (0, 0),
        (True, True),
        (False, False),
        (1.0, 1),
        (-0.0, 0),
        (2.5, 2.5),
        (float("nan"), "nan"),
        (float("inf"), "inf"),
        (float("-inf"), "-inf"),
        (1e300, 1e300),
    ],
)
def test_scalars(raw: object, expected: object) -> None:
    result = normalize_cell(raw)

    assert result == expected
    assert type(result) is type(expected)


def test_bool_is_not_turned_into_int() -> None:
    assert normalize_cell(True) is True


def test_unicode_is_composed_to_nfc() -> None:
    decomposed = "é"  # e + combining acute accent

    assert normalize_cell(decomposed) == "é"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (datetime.datetime(2024, 5, 1), "2024-05-01"),
        (datetime.datetime(2024, 5, 1, 13, 30), "2024-05-01T13:30:00"),
        (datetime.datetime(2024, 5, 1, 13, 30, 15, 500000), "2024-05-01T13:30:15.500000"),
        (datetime.date(2024, 5, 1), "2024-05-01"),
        (datetime.time(13, 30), "13:30:00"),
        (datetime.timedelta(days=1, hours=2), "1 day, 2:00:00"),
    ],
)
def test_dates_and_times_become_iso_text(raw: object, expected: str) -> None:
    assert normalize_cell(raw) == expected


def test_aware_midnight_keeps_its_offset() -> None:
    moment = datetime.datetime(2024, 5, 1, tzinfo=datetime.timezone.utc)

    assert normalize_cell(moment) == "2024-05-01T00:00:00+00:00"


def test_normalize_name_collapses_line_breaks_and_spaces() -> None:
    assert normalize_name("Béren kívüli \njuttatás  típusa") == "Béren kívüli juttatás típusa"
    assert normalize_name(2024) == "2024"
