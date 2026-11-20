"""The canvas helpers in ``ui/interact.js`` that need no DOM: a pointer's place on a canvas drawn at a different size than it is shown."""

from __future__ import annotations

from typing import Any

from tests.ui._node import js_map


def _point(cases: list[dict[str, Any]]) -> list[list[float]]:
    expression = (
        "m.canvasPoint({ width: x.width, getBoundingClientRect: () => x.box, height: x.height }, { clientX: x.at[0], clientY: x.at[1] })"
    )
    out: list[list[float]] = js_map("interact.js", expression, cases)
    return out


def test_a_pointer_maps_to_canvas_pixels_whatever_size_the_canvas_is_shown_at() -> None:
    shown_half = {"width": 800, "height": 400, "box": {"left": 100, "top": 50, "width": 400, "height": 200}, "at": [300, 150]}
    same_size = {"width": 400, "height": 200, "box": {"left": 0, "top": 0, "width": 400, "height": 200}, "at": [10, 20]}
    assert _point([shown_half, same_size]) == [[400, 200], [10, 20]]


def test_a_screen_point_maps_into_the_world_and_back_whatever_the_zoom() -> None:
    cam = {"k": 2, "x": 100, "y": 40}
    round_trip = "[m.toWorld(x.cam, x.at), m.toScreen(x.cam, m.toWorld(x.cam, x.at))]"
    out: list[Any] = js_map("interact.js", round_trip, [{"cam": cam, "at": [300, 140]}])
    assert out[0][0] == [100, 50]
    assert out[0][1] == [300, 140]


def test_zooming_keeps_the_point_under_the_pointer_still_and_stays_within_limits() -> None:
    cam = {"k": 1, "x": 0, "y": 0}
    case = {"cam": cam, "at": [200, 100]}
    out: list[Any] = js_map(
        "interact.js",
        "(() => { const n = m.zoomAt(x.cam, x.at, 2); const far = m.zoomAt(x.cam, x.at, 1e9); const near = m.zoomAt(x.cam, x.at, 1e-9);"
        " return { k: n.k, still: m.toWorld(n, x.at), far: far.k, near: near.k }; })()",
        [case],
    )
    assert out[0]["k"] == 2
    assert out[0]["still"] == [200, 100]
    assert out[0]["far"] <= 8
    assert out[0]["near"] >= 0.1
