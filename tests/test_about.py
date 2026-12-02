"""The details shown by the About window (the widgets are checked by hand)."""

from __future__ import annotations

from pathlib import Path

from exactly.gui.about_text import NAME, PARTS, SUMMARY, about_details


def test_the_acronym_parts_spell_the_name_and_the_bold_letters_spell_exactly() -> None:
    assert "".join(text for text, _bold in PARTS) == NAME
    assert "".join(text for text, bold in PARTS if bold) == "EXACTLY"


def test_details_name_the_version_and_the_files() -> None:
    text = about_details("v1.2.3.abc", Path("/c/catalog.db"), Path("/c/settings.json"), "8.6.13")
    lines = text.splitlines()
    assert lines[0] == "EXACTLY v1.2.3.abc"
    assert "Tk 8.6.13" in lines[1]
    assert lines[-2:] == ["Catalog: /c/catalog.db", "Settings: /c/settings.json"]


def test_the_about_text_is_the_readme_introduction() -> None:
    readme = (Path(__file__).resolve().parent.parent / "README.md").read_text(encoding="utf-8")
    paragraphs = [p for p in readme.split("\n\n") if p.startswith("Track changes")]
    assert paragraphs, "the README introduction moved"
    intro = " ".join(paragraphs[0].replace("*", "").split())
    assert intro == SUMMARY
