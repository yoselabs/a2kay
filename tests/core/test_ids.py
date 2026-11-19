"""An id fits its kind's declared shape and length (ADR 0050)."""

from __future__ import annotations

import pytest

from a2kay.core.ids import id_problem
from a2kay.core.schema import EntityType


def _kind(id_spec: dict[str, object]) -> EntityType:
    return EntityType.model_validate(
        {"name": "widget", "file_pattern": "Widgets/{slug}.md", "id": id_spec, "shape": "leaf", "when_to_use": "A widget."}
    )


@pytest.mark.parametrize(
    ("id_", "fits"),
    [("a", True), ("a" * 10, True), ("a" * 11, False), ("two-words", True)],
)
def test_an_id_past_the_kinds_max_length_is_no_id(id_: str, fits: bool) -> None:
    problem = id_problem(_kind({"type": "slug", "max_length": 10}), id_)
    assert (problem is None) is fits
    if not fits:
        assert problem is not None
        assert "10" in problem


def test_a_kind_with_no_max_length_takes_any_length_slug() -> None:
    assert id_problem(_kind({"type": "slug"}), "a" * 200) is None
