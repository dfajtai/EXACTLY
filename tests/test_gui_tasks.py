"""Slow work on a helper thread (needs a display; skipped without one)."""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator

import pytest

tk = pytest.importorskip("tkinter")

from exactly.errors import InputError  # noqa: E402
from exactly.gui.tasks import Progress, run_blocking  # noqa: E402


@pytest.fixture
def root() -> Iterator[tk.Tk]:
    try:
        window = tk.Tk()
    except tk.TclError:
        pytest.skip("no display")
    window.withdraw()
    yield window
    window.destroy()


def test_returns_the_result(root: tk.Tk) -> None:
    assert run_blocking(root, "t", lambda _p: 42) == 42


def test_raises_the_original_error(root: tk.Tk) -> None:
    def fail(_p: Progress) -> None:
        raise InputError("bad file")

    with pytest.raises(InputError, match="bad file"):
        run_blocking(root, "t", fail)


def test_keeps_the_window_alive_and_shows_progress(root: tk.Tk) -> None:
    ticks: list[int] = []

    def tick() -> None:
        ticks.append(1)
        root.after(20, tick)

    def slow(progress: Progress) -> str:
        progress("half way", 0.5)
        time.sleep(0.6)
        return threading.current_thread().name

    root.after(20, tick)
    name = run_blocking(root, "slow", slow, delay=0.1)

    assert name != threading.main_thread().name  # ran on a helper thread
    assert len(ticks) > 5  # the event loop kept running meanwhile
    assert not [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]  # busy window gone


def test_the_listener_hears_start_steps_and_end() -> None:
    from exactly.gui import tasks

    events: list[tuple[str, str, object]] = []
    tasks.set_activity_listener(lambda event, text, value: events.append((event, text, value)))
    try:

        def work(progress: tasks.Progress) -> int:
            progress("half way", 0.5)
            time.sleep(0.1)
            return 7

        assert tasks.run_blocking(None, "Counting", work, delay=60) == 7  # type: ignore[arg-type]
        assert events[0] == ("start", "Counting", None)
        assert ("step", "half way", 0.5) in events
        assert events[-1] == ("end", "Counting", True)

        events.clear()

        def failing(progress: tasks.Progress) -> None:
            raise ValueError("boom")

        with pytest.raises(ValueError):
            tasks.run_blocking(None, "Failing", failing, delay=60)  # type: ignore[arg-type]
        assert events[-1] == ("end", "Failing", False)
    finally:
        tasks.set_activity_listener(None)
