"""Every route ``intro`` renders runs (mcp-wire-v2 D12.5).

discovery-handshake: "intro maps the vault from the graph" — ``map.routes`` is one call per
everyday question, written out with its arguments. On the cold vault each rendered call is
parsed as written and made through the MCP client; none may fail. A route an agent copies
and that then errors would be worse than no route.
"""

from __future__ import annotations

import ast
import json
from typing import TYPE_CHECKING, Any

import pytest

from tests.contracts._ask import Call

if TYPE_CHECKING:
    from tests.contracts.conftest import ColdServer

pytestmark = pytest.mark.xdist_group("coldvault")


def parse_call(text: str) -> Call:
    """``find(type="capture", where={"status": "@open"})`` as a tool and its arguments."""
    node = ast.parse(text, mode="eval").body
    assert isinstance(node, ast.Call), text
    assert isinstance(node.func, ast.Name), text
    assert not node.args, f"{text}: a route passes every argument by name"
    args: dict[str, Any] = {}
    for keyword in node.keywords:
        assert keyword.arg is not None, text
        args[keyword.arg] = ast.literal_eval(keyword.value)
    return Call(tool=node.func.id, args=args)


def _routes(cold: ColdServer) -> list[dict[str, str]]:
    answer = cold.ask(Call(tool="intro", args={"sections": ["map"]}))
    assert answer.ok, answer.error
    routes: list[dict[str, str]] = answer.data()["map"]["routes"]
    return routes


def test_the_map_renders_routes(cold: ColdServer) -> None:
    asks = {r["ask"] for r in _routes(cold)}
    assert "Who is the owner?" in asks
    assert "What is in the inbox?" in asks  # the cold vault has captures


def test_every_route_runs(cold: ColdServer) -> None:
    failed = {}
    for route in _routes(cold):
        answer = cold.ask(parse_call(route["call"]))
        if not answer.ok:
            failed[route["call"]] = answer.error
    assert failed == {}


def test_a_route_is_parsed_as_written() -> None:
    call = parse_call('find(type="capture", where={"status": "@open"}, order="when")')
    assert call == Call(tool="find", args={"type": "capture", "where": {"status": "@open"}, "order": "when"})
    assert json.dumps(parse_call('intro(sections=["user"])').args) == '{"sections": ["user"]}'


def test_a_route_asks_in_several_phrasings_and_names_what_a_row_carries(cold: ColdServer) -> None:
    fuzzy = [r for r in _routes(cold) if isinstance(parse_call(r["call"]).args.get("text"), list)]
    assert fuzzy, "no route shows `text` as a list of phrasings"
    assert "passages" in fuzzy[0]["ask"]
    assert "read(ref, section)" in fuzzy[0]["ask"]
