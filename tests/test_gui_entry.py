"""The windowless entry shows problems in a box, since there is no console to read."""

from __future__ import annotations

import sys
from collections.abc import Sequence

import pytest

from exactly import gui_entry


def run_without_console(
    monkeypatch: pytest.MonkeyPatch, cli: object
) -> tuple[int, list[tuple[str, bool]]]:
    shown: list[tuple[str, bool]] = []
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    monkeypatch.setattr(gui_entry, "_load_cli", lambda: cli)
    monkeypatch.setattr(gui_entry, "show_message", lambda text, error: shown.append((text, error)))
    return gui_entry.main(["--project", "p.exactly"]), shown


def test_an_error_is_shown_in_a_box(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[Sequence[str]] = []

    def cli(argv: Sequence[str]) -> int:
        seen.append(argv)
        print("exactly: error: Cannot open a window", file=sys.stderr)
        return 2

    code, shown = run_without_console(monkeypatch, cli)
    assert code == 2
    assert seen == [["gui", "--project", "p.exactly"]]
    assert shown == [("exactly: error: Cannot open a window", True)]


def test_a_quiet_session_shows_nothing_even_if_warnings_were_logged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def cli(argv: Sequence[str]) -> int:
        print("a warning for the log", file=sys.stderr)
        return 0

    code, shown = run_without_console(monkeypatch, cli)
    assert (code, shown) == (0, [])


def test_help_or_version_text_is_shown_as_information(monkeypatch: pytest.MonkeyPatch) -> None:
    def cli(argv: Sequence[str]) -> int:
        print("exactly 0.1.5")
        raise SystemExit(0)

    code, shown = run_without_console(monkeypatch, cli)
    assert (code, shown) == (0, [("exactly 0.1.5", False)])


def test_a_failure_before_the_program_can_report_is_shown(monkeypatch: pytest.MonkeyPatch) -> None:
    def cli(argv: Sequence[str]) -> int:
        raise ImportError("No module named 'tkinter'")

    code, shown = run_without_console(monkeypatch, cli)
    assert code == 1
    assert shown and "tkinter" in shown[0][0] and shown[0][1] is True


def test_with_a_console_nothing_is_replaced_or_shown(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    shown: list[str] = []
    monkeypatch.setattr(gui_entry, "show_message", lambda text, error: shown.append(text))

    def cli(argv: Sequence[str]) -> int:
        print("exactly: error: boom", file=sys.stderr)
        return 3

    monkeypatch.setattr(gui_entry, "_load_cli", lambda: cli)
    assert gui_entry.main([]) == 3
    assert shown == []
    assert "boom" in capsys.readouterr().err


def test_version_and_help_go_to_the_program_itself(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[Sequence[str]] = []
    monkeypatch.setattr(gui_entry, "_load_cli", lambda: lambda argv: seen.append(argv) or 0)
    monkeypatch.setattr(gui_entry, "show_message", lambda text, error: None)
    gui_entry.main(["--version"])
    gui_entry.main(["workbook.xlsx"])
    assert seen == [["--version"], ["gui", "workbook.xlsx"]]
