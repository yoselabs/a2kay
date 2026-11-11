"""Rules of `a2kay.mcp.server` that one call decides."""

from __future__ import annotations

import pytest

from a2kay.mcp.server import _listed


@pytest.mark.parametrize(
    ("texts", "expected"),
    [
        ([], {"items": []}),
        (['[{"name": "a"}]'], {"items": [{"name": "a"}]}),
        (["[]"], {"items": []}),
        (["not json"], {"text": ["not json"]}),
        (['{"a": 1}'], {"text": ['{"a": 1}']}),
        (["[1]", "[2]"], {"text": ["[1]", "[2]"]}),
    ],
)
def test_a_list_verbs_text_reply_becomes_the_items_of_a_page(texts: list[str], expected: dict[str, object]) -> None:
    assert _listed(texts) == expected
