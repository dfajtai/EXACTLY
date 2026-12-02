"""Series of a column over versions, and the chart made of it."""

from __future__ import annotations

import os
import xml.dom.minidom
from datetime import datetime
from pathlib import Path
from typing import Callable

import pytest

from exactly.errors import InputError
from exactly.gui import chart
from exactly.services.series import collect_series, numeric_columns
from exactly.services.snapshot import take_snapshot

Make = Callable[..., Path]

HEADER = ["Id", "Name", "Salary", "Note"]


@pytest.fixture
def project(make_workbook: Make, tmp_path: Path) -> Path:
    versions = [
        (
            datetime(2024, 1, 1),
            [["1", "Ann", 100, "a"], ["2", "Bob", 200, "b"], ["3", "Cy", 300, "c"]],
        ),
        (
            datetime(2024, 2, 1),
            [["1", "Ann", 110, "a"], ["2", "Bob", 200, "b"], ["4", "Di", "n/a", "d"]],
        ),
        (
            datetime(2024, 4, 1),
            [["1", "Ann", 130, "a"], ["2", "Bob", 200, "b"], ["4", "Di", 60, "d"]],
        ),
    ]
    path = tmp_path / "p.exactly"
    for number, (when, rows) in enumerate(versions, start=1):
        book = make_workbook(tmp_path / f"v{number}.xlsx", [HEADER, *rows])
        os.utime(book, (when.timestamp(), when.timestamp()))
        take_snapshot(path, book, ["Id"], dataset="people", label=f"v{number}")
    return path


def test_numeric_columns_skip_keys_and_text(project: Path) -> None:
    assert numeric_columns(project, "people") == ["Salary"]


def test_series_follow_each_key_over_the_versions(project: Path) -> None:
    data = collect_series(project, "people", "Salary")

    assert [v.seq for v in data.versions] == [1, 2, 3]
    assert [v.label for v in data.versions] == ["v1", "v2", "v3"]
    by_key = {s.key: s.values for s in data.series}
    assert by_key["1"] == (100.0, 110.0, 130.0)
    assert by_key["2"] == (200.0, 200.0, 200.0)
    assert by_key["3"] == (300.0, None, None)  # gone after version 1
    assert by_key["4"] == (None, None, 60.0)  # "n/a" is not a number


def test_unknown_column_is_an_error(project: Path) -> None:
    with pytest.raises(InputError, match="No version"):
        collect_series(project, "people", "Nope")


def test_choosing_keys(project: Path) -> None:
    data = collect_series(project, "people", "Salary")

    assert chart.changed_keys(data) == ["1"]
    assert chart.movers(data, 5) == ["1"]  # only Ann's pay really moved


def test_lines_per_key_average_and_sum(project: Path) -> None:
    data = collect_series(project, "people", "Salary")

    per_key = chart.make_lines(data, ["1", "2"], chart.PER_KEY)
    assert [line.label for line in per_key] == ["1", "2"]
    (average,) = chart.make_lines(data, ["1", "2"], chart.AVERAGE)
    assert average.values == (150.0, 155.0, 165.0)
    (total,) = chart.make_lines(data, ["1", "2", "4"], chart.TOTAL)
    assert total.values == (300.0, 310.0, 390.0)


def test_nice_ticks_cover_the_range() -> None:
    ticks = chart.nice_ticks(98, 312)
    assert ticks[0] <= 98 and ticks[-1] >= 312
    assert len(ticks) >= 3
    assert (
        chart.nice_ticks(5, 5)[0] < 5 < chart.nice_ticks(5, 5)[-1]
    )  # a flat line still gets a scale
    assert chart.format_number(1250000) == "1 250 000"
    assert chart.format_number(0.25) == "0.25"


def test_scene_places_points_inside_the_plot_and_breaks_gaps(project: Path) -> None:
    data = collect_series(project, "people", "Salary")
    lines = chart.make_lines(data, ["1", "3"], chart.PER_KEY)

    scene = chart.build_scene(data, lines, chart.BY_DATE, 800, 400)

    left, top, right, bottom = scene.plot
    for line in scene.lines:
        for x, y, _index, _value in line.points:
            assert left <= x <= right and top <= y <= bottom
    ann = scene.lines[0]
    assert len(ann.segments) == 1 and len(ann.segments[0]) == 3
    assert len(scene.lines[1].points) == 1  # Cy only in version 1
    xs = [p[0] for p in ann.points]
    assert (xs[1] - xs[0]) < (xs[2] - xs[1])  # Jan-Feb is shorter than Feb-Apr on a date axis
    even = chart.build_scene(data, lines, chart.BY_VERSION, 800, 400).lines[0].points
    assert round(even[1][0] - even[0][0]) == round(even[2][0] - even[1][0])


def test_svg_and_csv(project: Path) -> None:
    data = collect_series(project, "people", "Salary")
    lines = chart.make_lines(data, ["1", "3"], chart.PER_KEY)
    scene = chart.build_scene(data, lines, chart.BY_DATE, 640, 360)

    svg = chart.to_svg(scene)
    xml.dom.minidom.parseString(svg)  # well-formed
    assert "<polyline" in svg and "Salary" in svg

    rows = chart.to_csv(data, lines).splitlines()
    assert rows[0] == "version,name,saved,1,3"
    assert rows[1].startswith("1,v1,2024-01-01") and rows[1].endswith(",100.0,300.0")
    assert rows[3].endswith(",130.0,")


def test_the_legend_has_a_margin_of_its_own_and_covers_no_curve(project: Path) -> None:
    data = collect_series(project, "people", "Salary")
    lines = chart.make_lines(data, ["1", "2", "3"], chart.PER_KEY)

    plain = chart.build_scene(data, lines, chart.BY_DATE, 800, 400)
    with_legend = chart.build_scene(data, lines, chart.BY_DATE, 800, 400, legend=True)

    assert plain.legend == ()
    assert [name for name, _colour in with_legend.legend] == ["1", "2", "3"]
    assert [colour for _name, colour in with_legend.legend] == [p.colour for p in with_legend.lines]
    assert with_legend.plot[2] < plain.plot[2]  # the plot gave room to the legend
    assert with_legend.legend_x > with_legend.plot[2]  # and the legend starts right of it
    assert with_legend.legend_x + 12 < with_legend.width
    for line in with_legend.lines:
        assert all(x <= with_legend.plot[2] for x, _y, _i, _v in line.points)


def test_long_names_are_cut_and_the_svg_lists_the_legend(project: Path) -> None:
    assert chart.legend_text("short") == "short"
    cut = chart.legend_text("x" * 40)
    assert len(cut) == chart.LEGEND_LABEL and cut.endswith("…")

    data = collect_series(project, "people", "Salary")
    lines = chart.make_lines(data, ["1", "2"], chart.PER_KEY)
    svg = chart.to_svg(chart.build_scene(data, lines, chart.BY_DATE, 640, 360, legend=True))
    xml.dom.minidom.parseString(svg)
    assert svg.count("<rect") == 2 + 2  # background, plot frame and one box per curve
