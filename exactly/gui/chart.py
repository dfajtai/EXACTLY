"""Turn the series of a column into a drawable chart, without any widgets.

The window draws a ``Scene`` on a canvas; the same scene is written as SVG
(``to_svg``) and the lines as CSV (``to_csv``).
"""

from __future__ import annotations

import csv
import io
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from xml.sax.saxutils import escape

from exactly.services.series import SeriesData

PALETTE = (
    "#2563eb",
    "#dc2626",
    "#16a34a",
    "#d97706",
    "#7c3aed",
    "#0891b2",
    "#be185d",
    "#4d7c0f",
    "#475569",
    "#b45309",
)
MAX_LINES = 200
LEGEND_LIMIT = 12  # with more curves than this there is no legend
LEGEND_LABEL = 34  # characters of a name shown in the legend
MARGIN = (64, 30, 44, 46)  # left, top, right, bottom

BY_DATE = "date"
BY_VERSION = "version"
PER_KEY = "keys"
AVERAGE = "average"
TOTAL = "sum"


@dataclass(frozen=True)
class Line:
    """One curve.

    Attributes:
        label: Name shown in the legend and in the data file.
        values: One value per version; ``None`` where there is none.
    """

    label: str
    values: tuple[float | None, ...]


@dataclass(frozen=True)
class Polyline:
    """A curve in pixels.

    Attributes:
        label: Legend name.
        colour: Line colour.
        segments: Runs of connected points (a gap in the data starts a new run).
        points: Every point with its version index and value, for hovering.
    """

    label: str
    colour: str
    segments: tuple[tuple[tuple[float, float], ...], ...]
    points: tuple[tuple[float, float, int, float], ...]


@dataclass(frozen=True)
class Scene:
    """A finished chart.

    Attributes:
        width: Size in pixels.
        height: Size in pixels.
        plot: The plot area ``(left, top, right, bottom)``.
        lines: The curves.
        x_ticks: Pixel position and text of the labels under the chart.
        y_ticks: Pixel position and text of the labels at the side.
        y_label: Name of the charted column.
        legend: Name and colour of each curve, to be listed right of the plot (empty: none).
        legend_x: Pixel position where the legend starts (left edge of the colour boxes).
    """

    width: int
    height: int
    plot: tuple[float, float, float, float]
    lines: tuple[Polyline, ...]
    x_ticks: tuple[tuple[float, str], ...]
    y_ticks: tuple[tuple[float, str], ...]
    y_label: str
    legend: tuple[tuple[str, str], ...] = ()
    legend_x: float = 0.0


def legend_text(label: str) -> str:
    """A curve's name as shown in the legend (long names are cut)."""
    return label if len(label) <= LEGEND_LABEL else label[: LEGEND_LABEL - 1] + "…"


def movers(data: SeriesData, count: int) -> list[str]:
    """Keys whose value changed most (largest difference between highest and lowest)."""
    scored = []
    for item in data.series:
        present = [v for v in item.values if v is not None]
        spread = (max(present) - min(present)) if present else 0.0
        scored.append((spread, item.key))
    scored.sort(key=lambda pair: (-pair[0], pair[1]))
    return [key for spread, key in scored[:count] if spread > 0]


def changed_keys(data: SeriesData) -> list[str]:
    """Keys whose value is not the same in every version they appear in."""
    result = []
    for item in data.series:
        present = {v for v in item.values if v is not None}
        if len(present) > 1:
            result.append(item.key)
    return result


def make_lines(data: SeriesData, keys: Sequence[str], mode: str) -> list[Line]:
    """Build the curves for the chosen keys.

    Args:
        data: The collected series.
        keys: Which keys to include.
        mode: ``PER_KEY`` for one curve per key, ``AVERAGE`` or ``TOTAL`` for a
            single curve over all chosen keys.
    """
    wanted = set(keys)
    chosen = [item for item in data.series if item.key in wanted]
    if mode == PER_KEY:
        return [Line(item.name, item.values) for item in chosen]
    combined: list[float | None] = []
    for index in range(len(data.versions)):
        present = [item.values[index] for item in chosen if item.values[index] is not None]
        if not present:
            combined.append(None)
        elif mode == TOTAL:
            combined.append(float(sum(present)))  # type: ignore[arg-type]
        else:
            combined.append(float(sum(present)) / len(present))  # type: ignore[arg-type]
    name = "Average" if mode == AVERAGE else "Sum"
    return [Line(f"{name} of {len(chosen)} keys", tuple(combined))]


def nice_ticks(low: float, high: float, count: int = 5) -> list[float]:
    """Round tick values that cover ``low`` to ``high``."""
    if not math.isfinite(low) or not math.isfinite(high):
        return [0.0, 1.0]
    if high == low:
        pad = abs(low) * 0.1 or 1.0
        low, high = low - pad, high + pad
    span = _nice(high - low, rounded=False)
    step = _nice(span / max(count - 1, 1), rounded=True)
    start = math.floor(low / step) * step
    end = math.ceil(high / step) * step
    ticks = []
    value = start
    while value <= end + step * 0.5:
        ticks.append(round(value, 10))
        value += step
    return ticks


def _nice(value: float, rounded: bool) -> float:
    """A 1, 2 or 5 times a power of ten near ``value``."""
    exponent = math.floor(math.log10(value))
    fraction = value / 10**exponent
    if rounded:
        nice = 1 if fraction < 1.5 else 2 if fraction < 3 else 5 if fraction < 7 else 10
    else:
        nice = 1 if fraction <= 1 else 2 if fraction <= 2 else 5 if fraction <= 5 else 10
    return float(nice * 10**exponent)


def format_number(value: float) -> str:
    """A tick or value as short text (``1 250 000``, ``0.25``)."""
    if value == int(value) and abs(value) < 1e15:
        return f"{int(value):,}".replace(",", " ")
    return f"{value:.4g}"


def build_scene(
    data: SeriesData,
    lines: Sequence[Line],
    x_mode: str,
    width: int,
    height: int,
    legend: bool = False,
) -> Scene:
    """Place the curves, axes and labels in a drawing of the given size.

    With ``legend`` the names of the curves are listed to the right of the plot, in
    a margin of their own, so they never cover a curve.
    """
    left, top, right, bottom = MARGIN
    names = [legend_text(line.label) for line in lines[:MAX_LINES]]
    legend_width = (max(len(n) for n in names) * 7 + 40) if legend and names else 0
    plot = (float(left), float(top), float(width - right - legend_width), float(height - bottom))
    positions = _x_positions(data, x_mode)
    values = [v for line in lines for v in line.values if v is not None]
    low, high = (min(values), max(values)) if values else (0.0, 1.0)
    ticks = nice_ticks(low, high)
    y_low, y_high = ticks[0], ticks[-1]
    x_low, x_high = min(positions), max(positions)

    def px(position: float) -> float:
        if x_high == x_low:
            return (plot[0] + plot[2]) / 2
        return plot[0] + (position - x_low) / (x_high - x_low) * (plot[2] - plot[0])

    def py(value: float) -> float:
        return plot[3] - (value - y_low) / (y_high - y_low) * (plot[3] - plot[1])

    polylines = []
    for number, line in enumerate(lines[:MAX_LINES]):
        segments: list[list[tuple[float, float]]] = []
        points = []
        run: list[tuple[float, float]] = []
        for index, value in enumerate(line.values):
            if value is None:
                if run:
                    segments.append(run)
                    run = []
                continue
            x, y = px(positions[index]), py(value)
            run.append((x, y))
            points.append((x, y, index, value))
        if run:
            segments.append(run)
        polylines.append(
            Polyline(
                line.label,
                PALETTE[number % len(PALETTE)],
                tuple(tuple(s) for s in segments),
                tuple(points),
            )
        )
    return Scene(
        width,
        height,
        plot,
        tuple(polylines),
        tuple(_x_ticks(data, positions, px, plot)),
        tuple((py(t), format_number(t)) for t in ticks),
        data.column,
        legend=tuple((n, p.colour) for n, p in zip(names, polylines)) if legend_width else (),
        legend_x=plot[2] + 18.0,
    )


def _x_positions(data: SeriesData, x_mode: str) -> list[float]:
    """Where each version sits on the x axis."""
    if x_mode == BY_DATE:
        stamps = [v.when.timestamp() for v in data.versions]
        if len(set(stamps)) > 1:
            return stamps
    return [float(i) for i in range(len(data.versions))]


def _x_ticks(
    data: SeriesData,
    positions: Sequence[float],
    px: Callable[[float], float],
    plot: tuple[float, float, float, float],
) -> list[tuple[float, str]]:
    """Labels under the chart: one per version, thinned out if there are many."""
    count = len(data.versions)
    room = max(1, int((plot[2] - plot[0]) // 70))
    step = max(1, math.ceil(count / room))
    labels = []
    for index in range(0, count, step):
        version = data.versions[index]
        text = version.label or version.when.strftime("%Y-%m-%d")
        labels.append((px(positions[index]), text if len(text) <= 14 else text[:13] + "…"))
    return labels


def _svg_text(x: float, y: float, text: str, anchor: str = "start", bold: bool = False) -> str:
    """One SVG text element."""
    weight = ' font-weight="bold"' if bold else ""
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" fill="#374151"{weight}>'
        f"{escape(text)}</text>"
    )


def to_svg(scene: Scene) -> str:
    """The chart as a self-contained SVG document."""
    left, top, right, bottom = scene.plot
    size = f'width="{scene.width}" height="{scene.height}"'
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" {size} viewBox="0 0 {scene.width} '
        f'{scene.height}" font-family="sans-serif" font-size="11">',
        f'<rect {size} fill="#ffffff"/>',
    ]
    for y, text in scene.y_ticks:
        parts.append(
            f'<line x1="{left:.1f}" y1="{y:.1f}" x2="{right:.1f}" y2="{y:.1f}" stroke="#e5e7eb"/>'
        )
        parts.append(_svg_text(left - 6, y + 4, text, "end"))
    for x, text in scene.x_ticks:
        parts.append(_svg_text(x, bottom + 18, text, "middle"))
    parts.append(
        f'<rect x="{left:.1f}" y="{top:.1f}" width="{right - left:.1f}" '
        f'height="{bottom - top:.1f}" fill="none" stroke="#9ca3af"/>'
    )
    parts.append(_svg_text(14, top + 8, scene.y_label, bold=True))
    for line in scene.lines:
        for segment in line.segments:
            if len(segment) > 1:
                points = " ".join(f"{x:.1f},{y:.1f}" for x, y in segment)
                parts.append(
                    f'<polyline points="{points}" fill="none" stroke="{line.colour}" '
                    'stroke-width="2"/>'
                )
        for x, y, _index, _value in line.points:
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3" fill="{line.colour}"/>')
    for number, (name, colour) in enumerate(scene.legend):
        y = top + 8 + number * 16
        parts.append(
            f'<rect x="{scene.legend_x:.1f}" y="{y - 5:.1f}" width="12" height="10" '
            f'fill="{colour}"/>'
        )
        parts.append(_svg_text(scene.legend_x + 18, y + 4, name))
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def to_csv(data: SeriesData, lines: Sequence[Line]) -> str:
    """The curves as CSV: one row per version, one column per curve."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["version", "name", "saved", *[line.label for line in lines]])
    for index, version in enumerate(data.versions):
        writer.writerow(
            [
                version.seq,
                version.label or "",
                version.when.strftime("%Y-%m-%d %H:%M"),
                *["" if line.values[index] is None else line.values[index] for line in lines],
            ]
        )
    return buffer.getvalue()
