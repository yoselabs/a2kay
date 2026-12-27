"""A kind's route is data (ask, verb, args); each surface renders it in the spelling it can run (ADR 0068)."""

from __future__ import annotations

import pytest

from a2kay.core.schema import RouteSpec
from a2kay.core.vault.routes import cli_call, mcp_call

_LATEST = RouteSpec(ask="The latest decisions", verb="find", args={"type": "decision", "order": "-when", "limit": 5, "rows": "compact"})
_LIVE = RouteSpec(ask="Decisions in force", verb="find", args={"type": "decision", "where": {"status": "@live"}, "order": "-when"})
_WORDS = RouteSpec(ask="A topic in other wordings", verb="find", args={"text": ["cache decision", "cache TTL"]})
_NONE = RouteSpec(ask="What fields does a decision have?", verb="intro", args={"kinds": ["decision"]})


@pytest.mark.parametrize(
    ("route", "mcp", "cli"),
    [
        (
            _LATEST,
            'find(type="decision", order="-when", limit=5, rows="compact")',
            "a2kay find --type decision --order=-when --limit 5 --rows compact",
        ),
        (
            _LIVE,
            'find(type="decision", where={"status": "@live"}, order="-when")',
            """a2kay find --type decision --where '{"status": "@live"}' --order=-when""",
        ),
        (_WORDS, 'find(text=["cache decision", "cache TTL"])', """a2kay find --text '["cache decision", "cache TTL"]'"""),
        (_NONE, 'intro(kinds=["decision"])', "a2kay intro --kinds '[\"decision\"]'"),
    ],
)
def test_a_route_renders_in_each_surfaces_spelling(route: RouteSpec, mcp: str, cli: str) -> None:
    assert mcp_call(route) == mcp
    assert cli_call(route) == cli


def test_a_route_survives_the_kinds_yaml_round_trip() -> None:
    """The model is the codec: what a kind file writes is what loads."""
    dumped = _LIVE.model_dump(mode="json")
    assert dumped == {
        "ask": "Decisions in force",
        "verb": "find",
        "args": {"type": "decision", "where": {"status": "@live"}, "order": "-when"},
    }
    assert RouteSpec.model_validate(dumped) == _LIVE
