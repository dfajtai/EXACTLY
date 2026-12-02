"""The frame of the main window: a side bar, pages with a title and a hint, a step guide.

Widgets only, no project logic. Built-in tkinter widgets, so it looks the same
way on Windows 7 and newer.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable, Iterable, Sequence
from tkinter import font, ttk

from exactly.gui.common import ACCENT, MUTED

INK = "#1f2937"
DISABLED_INK = "#9aa3b2"
SIDEBAR_BG = "#e8ecf2"
SIDEBAR_HOVER = "#d9e0ea"
SIDEBAR_ACTIVE = "#ffffff"
_STEP_MARK = {"done": "✓ ", "next": "▶ ", "todo": ""}
_STEP_STYLE = {"done": "Added.TLabel", "next": "Accent.TLabel", "todo": "Muted.TLabel"}


class Sidebar:
    """A column of section buttons with the program name and the open project on top."""

    def __init__(
        self,
        parent: tk.Misc,
        title: str,
        items: Sequence[tuple[str, str]],
        on_select: Callable[[str], None],
    ) -> None:
        """Build the side bar.

        Args:
            parent: Where to put it.
            title: Program name shown on top.
            items: ``(key, label)`` of each section, in order.
            on_select: Called with the key when a section is clicked.
        """
        self.frame = tk.Frame(parent, background=SIDEBAR_BG, width=196)
        self.frame.pack_propagate(False)
        base = font.nametofont("TkDefaultFont")
        self._plain = base.copy()
        self._bold = base.copy()
        self._bold.configure(weight="bold")
        big = base.copy()
        big.configure(size=base.cget("size") + 3, weight="bold")
        self._fonts = (self._plain, self._bold, big)  # keep alive
        self._on_select = on_select
        self._rows: dict[str, tuple[tk.Frame, tk.Frame, tk.Label]] = {}
        self._active: str | None = None
        self._disabled: set[str] = set()

        tk.Label(
            self.frame,
            text=title,
            font=big,
            background=SIDEBAR_BG,
            foreground=INK,
            anchor="w",
            padx=16,
        ).pack(fill="x", pady=(16, 0))
        self.project = tk.Label(
            self.frame,
            text="No project open",
            background=SIDEBAR_BG,
            foreground=MUTED,
            anchor="w",
            justify="left",
            padx=16,
            wraplength=170,
        )
        self.project.pack(fill="x", pady=(2, 14))
        for key, label in items:
            self._add(key, label)

    def _add(self, key: str, label: str) -> None:
        """Add one section button."""
        row = tk.Frame(self.frame, background=SIDEBAR_BG, cursor="hand2")
        row.pack(fill="x")
        bar = tk.Frame(row, width=4, background=SIDEBAR_BG)
        bar.pack(side="left", fill="y")
        text = tk.Label(
            row,
            text=label,
            background=SIDEBAR_BG,
            foreground=INK,
            font=self._plain,
            anchor="w",
            padx=14,
            pady=9,
        )
        text.pack(side="left", fill="x", expand=True)
        self._rows[key] = (row, bar, text)

        def click(_event: object) -> None:
            self._on_select(key)

        def enter(_event: object) -> None:
            self._paint(key, hover=True)

        def leave(_event: object) -> None:
            self._paint(key, hover=False)

        for widget in (row, bar, text):
            widget.bind("<Button-1>", click)
            widget.bind("<Enter>", enter)
            widget.bind("<Leave>", leave)

    def _paint(self, key: str, hover: bool = False) -> None:
        """Colour a section button for its state."""
        row, bar, text = self._rows[key]
        active = key == self._active
        off = key in self._disabled
        hover = hover and not off
        colour = SIDEBAR_ACTIVE if active else (SIDEBAR_HOVER if hover else SIDEBAR_BG)
        for widget in (row, text):
            widget.configure(background=colour)
        bar.configure(background=ACCENT if active else colour)
        text.configure(
            font=self._bold if active else self._plain,
            foreground=DISABLED_INK if off else INK,
        )

    def set_enabled(self, keys: Iterable[str], enabled: bool) -> None:
        """Grey out (or restore) sections.

        A greyed-out section can still be clicked, so the window can say why it is
        not available.
        """
        for key in keys:
            if key not in self._rows:
                continue
            if enabled:
                self._disabled.discard(key)
            else:
                self._disabled.add(key)
            for widget in self._rows[key]:
                widget.configure(cursor="hand2" if enabled else "arrow")
            self._paint(key)

    def select(self, key: str) -> None:
        """Mark a section as the one shown."""
        before, self._active = self._active, key
        if before in self._rows:
            self._paint(before)
        self._paint(key)

    def set_project(self, text: str) -> None:
        """Show the open project (or a note that there is none)."""
        self.project.configure(text=text)


class Page:
    """One section of the window: a title, a short explanation and the content.

    The content (``body``) can be replaced by a friendly message with buttons
    (``show_empty``), for example when no project is open.
    """

    def __init__(self, parent: tk.Misc, title: str, hint: str) -> None:
        """Build the page.

        Args:
            parent: Where the pages are kept.
            title: Big title.
            hint: One or two sentences: what the page is for and what to do.
        """
        self.frame = ttk.Frame(parent)
        head = ttk.Frame(self.frame, padding=(20, 16, 20, 6))
        head.pack(fill="x")
        base = font.nametofont("TkDefaultFont")
        self._title_font = base.copy()
        self._title_font.configure(size=base.cget("size") + 5, weight="bold")
        ttk.Label(head, text=title, font=self._title_font).pack(anchor="w")
        self.hint = ttk.Label(head, text=hint, style="Muted.TLabel", justify="left", wraplength=700)
        self.hint.pack(anchor="w", pady=(3, 0))
        head.bind("<Configure>", lambda e: self.hint.configure(wraplength=max(320, e.width - 40)))
        self.header = head
        self.body = ttk.Frame(self.frame, padding=(20, 6, 20, 12))
        self.body.pack(fill="both", expand=True)
        self._empty = ttk.Frame(self.frame, padding=(40, 50))
        self._message = ttk.Label(
            self._empty, style="Bold.TLabel", justify="center", wraplength=520
        )
        self._message.pack(pady=(0, 14))
        self._buttons = ttk.Frame(self._empty)
        self._buttons.pack()

    def show_empty(self, message: str, actions: Sequence[tuple[str, Callable[[], None]]]) -> None:
        """Replace the content with a message and buttons."""
        self.body.pack_forget()
        self._message.configure(text=message)
        for child in self._buttons.winfo_children():
            child.destroy()
        for number, (text, command) in enumerate(actions):
            ttk.Button(
                self._buttons,
                text=text,
                command=command,
                style="Accent.TButton" if number == 0 else "TButton",
            ).pack(side="left", padx=5)
        self._empty.pack(fill="both", expand=True)

    def show_body(self) -> None:
        """Show the content again."""
        self._empty.pack_forget()
        self.body.pack(fill="both", expand=True)


class Steps:
    """The four-step guide: ``Add versions › Check columns › Review changes › Analyse``.

    Every step can be clicked. The finished steps get a check mark and the
    next one is highlighted.
    """

    def __init__(self, parent: tk.Misc, steps: Sequence[tuple[str, Callable[[], None]]]) -> None:
        """Build the guide.

        Args:
            parent: Where to put it.
            steps: ``(label, action)`` of each step, in order.
        """
        self.frame = ttk.Frame(parent)
        self._labels: list[tuple[ttk.Label, str]] = []
        for number, (text, action) in enumerate(steps, start=1):
            if number > 1:
                ttk.Label(self.frame, text="  ›  ", style="Muted.TLabel").pack(side="left")
            label = ttk.Label(self.frame, text="", cursor="hand2")
            label.pack(side="left")
            label.bind("<Button-1>", _call(action))
            self._labels.append((label, f"{number}  {text}"))
        self.update(["todo"] * len(steps))

    def update(self, states: Sequence[str]) -> None:
        """Show each step as ``done``, ``next`` or ``todo``."""
        for (label, text), state in zip(self._labels, states):
            label.configure(text=_STEP_MARK[state] + text, style=_STEP_STYLE[state])


def _call(action: Callable[[], None]) -> Callable[[object], None]:
    """Make a click handler that runs ``action`` and ignores the event."""

    def handler(_event: object) -> None:
        action()

    return handler
