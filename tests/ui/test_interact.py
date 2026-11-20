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
