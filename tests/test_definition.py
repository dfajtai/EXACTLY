from __future__ import annotations

import pytest

from exactly.domain.definition import (
    CellRange,
    ColumnRole,
    ColumnType,
    Definition,
    definition_from_dict,
    definition_to_dict,
    format_range,
    parse_range,
)
from exactly.errors import InputError


def _valid() -> dict:
    return {
        "format": 1,
        "name": "HR",
        "tables": [
            {
                "id": "hr",
                "source": {"sheet": "Munka1", "range": "A1:AB"},
                "columns": [
                    {"name": "Adóazonosító \njel", "type": "text", "role": "key"},
                    {"name": "Alapbér", "type": "integer"},
                    {"name": "Aktuális dátum", "type": "date", "role": "ignore"},
                    {"name": "TAJ", "role": "exclude"},
                ],
            }
        ],
    }


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("A1:AB500", CellRange(1, 28, 1, 500)),
        ("a1:ab", CellRange(1, 28, 1, None)),
        ("B:F", CellRange(2, 6, None, None)),
    ],
)
def test_parse_range(text: str, expected: CellRange) -> None:
    assert parse_range(text) == expected


@pytest.mark.parametrize("text", ["A1", "1:5", "C1:A5", "A5:B2", "A0:B2", "A1:ZZZZ9", ""])
def test_parse_range_rejects_bad_ranges(text: str) -> None:
    with pytest.raises(InputError):
        parse_range(text)


def test_format_range_round_trips() -> None:
    for text in ("A1:AB500", "A1:AB", "B:F", "AA3:AZ9"):
        assert format_range(parse_range(text)) == text


def test_definition_from_dict_reads_everything_and_normalizes_names() -> None:
    definition = definition_from_dict(_valid())

    table = definition.table()
    assert table.id == "hr" and table.sheet == "Munka1"
    assert table.cell_range == CellRange(1, 28, 1, None)
    assert table.key_columns == ("Adóazonosító jel",)
    assert table.ignored_columns == ("Aktuális dátum",)
    assert table.names_with_role(ColumnRole.EXCLUDE) == ("TAJ",)
    default = table.column("TAJ")
    assert default is not None and default.type is ColumnType.MIXED


def test_definition_round_trips_through_dict() -> None:
    definition = definition_from_dict(_valid())

    assert definition_from_dict(definition_to_dict(definition)) == definition


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda d: d.update(format=2), "Unsupported definition format"),
        (lambda d: d.update(extra=1), "unknown key"),
        (lambda d: d["tables"][0]["columns"][0].update(tpye="x"), "unknown key"),
        (lambda d: d["tables"][0]["columns"][0].update(type="number"), "unknown type"),
        (lambda d: d["tables"][0]["columns"][0].update(role="boss"), "unknown role"),
        (lambda d: d["tables"][0]["columns"].append({"name": "Alapbér"}), "unique"),
        (lambda d: d["tables"][0]["source"].update(header_row=0), "header_row"),
        (lambda d: d["tables"][0]["source"].update(header_row=3), "differs"),
        (lambda d: d["tables"][0].update(columns=[]), "non-empty"),
        (lambda d: d.update(tables=[]), "non-empty"),
    ],
)
def test_definition_from_dict_rejects_mistakes(change, message: str) -> None:  # type: ignore[no-untyped-def]
    data = _valid()
    change(data)

    with pytest.raises(InputError, match=message):
        definition_from_dict(data)


def test_table_selection() -> None:
    data = _valid()
    second = {"id": "other", "columns": [{"name": "x"}]}
    data["tables"].append(second)
    definition: Definition = definition_from_dict(data)

    assert definition.table("other").id == "other"
    with pytest.raises(InputError, match="several tables"):
        definition.table()
    with pytest.raises(InputError, match="no table 'nope'"):
        definition.table("nope")
