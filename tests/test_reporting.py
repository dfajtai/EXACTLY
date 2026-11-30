from __future__ import annotations

from exactly.domain.differ import diff_tables
from exactly.domain.models import Table
from exactly.infrastructure.reporting import format_key, format_text, format_value


def test_format_value() -> None:
    assert format_value(None) == "<empty>"
    assert format_value("Béla") == '"Béla"'
    assert format_value("a\nb") == '"a\\nb"'
    assert format_value(3) == "3"
    assert format_value(True) == "True"


def test_format_key() -> None:
    assert format_key(("a", "b"), (1, "x")) == 'a=1, b="x"'


def test_full_report() -> None:
    old = Table(("id", "name", "qty", "gone"), ((1, "Anna", 5, "-"), (2, "Béla", 7, "-")))
    new = Table(("id", "name", "qty", "note"), ((1, "Anna", 6, "n"), (3, "Cecil", 1, "n")))

    text = format_text(diff_tables(old, new, ["id"]), "old.xlsx", "new.xlsx")

    assert text == (
        "Comparing old.xlsx -> new.xlsx\n"
        "Key: id\n"
        "\n"
        "Summary: 1 added, 1 removed, 1 modified rows (1 cells), 0 unchanged\n"
        "\n"
        "Columns:\n"
        "  + note\n"
        "  - gone\n"
        "\n"
        "Added rows:\n"
        '  + [id=3] name="Cecil", qty=1, note="n"\n'
        "\n"
        "Removed rows:\n"
        '  - [id=2] name="Béla", qty=7, gone="-"\n'
        "\n"
        "Modified rows:\n"
        "  ~ id=1\n"
        "      qty: 5 -> 6\n"
    )


def test_no_differences_message() -> None:
    table = Table(("id",), ((1,),))

    text = format_text(diff_tables(table, table, ["id"]), "a", "b")

    assert text.endswith("No differences.\n")


def test_excluded_rows_are_listed() -> None:
    table = Table(("id", "v"), ((None, "x"),))

    text = format_text(diff_tables(table, table, ["id"]), "a", "b")

    assert "Rows excluded from the comparison:" in text
    assert "! old file, data row 1: empty key (id=<empty>)" in text
    assert "No differences." not in text
