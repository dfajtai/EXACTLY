"""Run slow work on a helper thread without freezing the window.

``run_blocking`` keeps the calling code linear (it returns the result, or
raises the error) while the window stays alive: the event loop is pumped, and
after a short delay a small modal "busy" window with a progress bar blocks
other input.
"""

from __future__ import annotations

import contextlib
import threading
import time
import tkinter as tk
from collections.abc import Callable
from tkinter import ttk
from typing import Callable as TypingCallable  # runtime alias: abc.Callable[...] fails on 3.8
from typing import Generic, TypeVar

T = TypeVar("T")

#: Report what is being done: a text and, if known, how far (0 to 1).
Progress = TypingCallable[[str, "float | None"], None]

_POLL_SECONDS = 0.03

#: ``listener(event, text, value)`` for the status bar: ``start`` (title), ``step``
#: (text and fraction) and ``end`` (title and whether it worked), always on the window's thread.
ActivityListener = TypingCallable[[str, str, "float | bool | None"], None]
_listener: ActivityListener | None = None


def set_activity_listener(listener: ActivityListener | None) -> None:
    """Tell the status bar (or nobody) about every task that ``run_blocking`` runs."""
    global _listener
    _listener = listener


def _notify(event: str, text: str, value: float | bool | None = None) -> None:
    """Pass an event to the listener; it must never break the task."""
    if _listener is not None:
        with contextlib.suppress(Exception):  # a status bar problem must not stop the work
            _listener(event, text, value)


class _State:
    """What the worker last reported."""

    def __init__(self, title: str) -> None:
        """Start with the task title and unknown progress."""
        self.text = title
        self.fraction: float | None = None

    def report(self, text: str, fraction: float | None = None) -> None:
        """Called from the worker thread."""
        self.text = text
        self.fraction = fraction


class _BusyWindow(Generic[T]):
    """A small modal window with a message and a progress bar."""

    def __init__(self, parent: tk.Misc, title: str) -> None:
        """Show the window over ``parent``."""
        top = parent.winfo_toplevel()
        self.window = tk.Toplevel(top)
        self.window.title(title)
        self.window.transient(top)
        self.window.resizable(False, False)
        self.window.protocol("WM_DELETE_WINDOW", lambda: None)
        frame = ttk.Frame(self.window, padding=20)
        frame.pack()
        self.label = ttk.Label(frame, text=title, width=60)
        self.label.pack(anchor="w")
        self.bar = ttk.Progressbar(frame, length=420, maximum=1.0)
        self.bar.pack(pady=(10, 0))
        self.indeterminate = False
        self.window.update_idletasks()
        x = top.winfo_rootx() + max(0, (top.winfo_width() - self.window.winfo_width()) // 2)
        y = top.winfo_rooty() + max(0, (top.winfo_height() - self.window.winfo_height()) // 3)
        self.window.geometry(f"+{x}+{y}")
        self.window.grab_set()

    def show(self, text: str, fraction: float | None) -> None:
        """Update the message and the bar."""
        self.label.configure(text=text)
        if fraction is None:
            if not self.indeterminate:
                self.bar.configure(mode="indeterminate")
                self.bar.start(15)
                self.indeterminate = True
        else:
            if self.indeterminate:
                self.bar.stop()
                self.bar.configure(mode="determinate")
                self.indeterminate = False
            self.bar.configure(value=fraction)

    def close(self) -> None:
        """Remove the window."""
        self.window.grab_release()
        self.window.destroy()


def run_blocking(
    parent: tk.Misc,
    title: str,
    work: Callable[[Progress], T],
    delay: float = 0.3,
) -> T:
    """Run ``work`` on a helper thread and wait for it, keeping the window alive.

    Args:
        parent: A widget of the window the work belongs to.
        title: Shown in the busy window and as its first message.
        work: The slow function. It gets a ``progress(text, fraction)`` function
            to report what it does; it must not touch widgets.
        delay: Seconds before the busy window appears (quick work shows none).

    Returns:
        What ``work`` returned.

    Raises:
        Exception: Whatever ``work`` raised, unchanged.
    """
    state = _State(title)
    results: list[T] = []
    errors: list[BaseException] = []

    def target() -> None:
        try:
            results.append(work(state.report))
        except BaseException as exc:  # handed back to the caller below
            errors.append(exc)

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    started = time.monotonic()
    window: _BusyWindow[T] | None = None
    _notify("start", title)
    shown: tuple[str, float | None] | None = None
    try:
        while thread.is_alive():
            if window is None and time.monotonic() - started > delay:
                window = _BusyWindow(parent, title)
            thread.join(_POLL_SECONDS)
            if (state.text, state.fraction) != shown:
                shown = (state.text, state.fraction)
                _notify("step", state.text, state.fraction)
            if window is not None:
                window.show(state.text, state.fraction)
                parent.update()
    finally:
        if window is not None:
            window.close()
        _notify("end", title, not errors)
    if errors:
        raise errors[0]
    return results[0]
