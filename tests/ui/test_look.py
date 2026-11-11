"""A kind's look (``ui/look.js``, ADR 0082): colour and icon derived from its name and shape, never from a table, so a
kind the UI has never seen is drawn like every other and keeps the same look from one load to the next."""

from __future__ import annotations

from typing import Any

from tests.ui._node import js_map

_TONES = {"sky", "violet", "emerald", "amber", "rose", "slate"}


def _look(kinds: list[tuple[str, str]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = js_map("look.js", "m.look(x[0], x[1])", [list(k) for k in kinds])
    return out


def test_a_kind_gets_a_tone_from_the_palette_and_the_same_one_every_time() -> None:
    first, again = _look([("telescope", "leaf")]), _look([("telescope", "leaf")])
    assert first == again
    assert first[0]["tone"] in _TONES


def test_a_plugin_kind_is_styled_by_its_kind_name() -> None:
    plain, scoped = _look([("harbor", "leaf"), ("acme.harbor", "leaf")])
    assert plain == scoped


def test_the_icon_is_the_kinds_letter_and_a_container_gets_its_own_mark() -> None:
    leaf, container = _look([("harbor", "leaf"), ("harbor", "container")])
    assert leaf["icon"] == "H"
    assert container["icon"] != leaf["icon"]
    assert container["tone"] == leaf["tone"]


def test_kinds_spread_over_more_than_one_tone() -> None:
    names = ["conversation", "person", "project", "task", "decision", "note", "source", "ask"]
    assert len({look["tone"] for look in _look([(n, "leaf") for n in names])}) >= 3
