"""Every route a kind declares runs, in both spellings (ADR 0068, mcp-wire-v2 D12.5).

A kind's YAML may declare `routes: [{ask, verb, args}]`: the calls its owner vouches for. `intro(kinds=[…])`
shows each in the caller's spelling, `find(type="inbox", …)` over MCP and `a2kay find --type inbox …` at a
terminal. On the cold vault the MCP spelling is parsed as written and made through the MCP client, and the
CLI spelling goes through the CLI's own parser; none may fail. A route an agent copies and that then errors
would be worse than no route.
"""

from __future__ import annotations

import ast
import json
import shlex
from typing import TYPE_CHECKING

import pytest

from a2kay.cli.verbs import parse_verb
from a2kay.core.vault.routes import cli_call, mcp_call
from tests._helpers import dig
from tests.contracts._ask import Call

if TYPE_CHECKING:
    from a2kay.core.schema import RouteSpec
    from tests.contracts.conftest import ColdServer

pytestmark = pytest.mark.xdist_group("coldvault")


def parse_call(text: str) -> Call:
    """``find(type="inbox", where={"status": "@open"})`` as a tool and its arguments."""
    node = ast.parse(text, mode="eval").body
    assert isinstance(node, ast.Call), text
    assert isinstance(node.func, ast.Name), text
    assert not node.args, f"{text}: a route passes every argument by name"
    args: dict[str, object] = {}
    for keyword in node.keywords:
        assert keyword.arg is not None, text
        args[keyword.arg] = ast.literal_eval(keyword.value)
    return Call(tool=node.func.id, args=args)


def _declared(cold: ColdServer) -> dict[str, list[RouteSpec]]:
    """Every kind of the cold vault that declares routes."""
    schemas = cold.components.ontology.schemas
    return {name: list(schema.routes) for name, schema in sorted(schemas.items()) if schema.routes}


def test_the_kernel_declares_latest_and_live_routes_on_the_kinds_an_agent_files_under(cold: ColdServer) -> None:
    declared = _declared(cold)
    assert {"project", "research", "conversation"} <= set(declared)
    for kind in ("project", "research", "conversation"):
        assert len(declared[kind]) >= 2, kind
        assert any(r.args.get("order") == "-when" for r in declared[kind]), f"{kind} has no `latest` route"


def test_every_declared_route_runs_over_mcp(cold: ColdServer) -> None:
    failed = {}
    for kind, routes in _declared(cold).items():
        for route in routes:
            text = mcp_call(route)
            answer = cold.ask(parse_call(text))
            if not answer.ok:
                failed[f"{kind}: {text}"] = answer.error
    assert failed == {}


def test_every_declared_route_is_a_command_the_cli_parses_into_the_same_call(cold: ColdServer) -> None:
    for kind, routes in _declared(cold).items():
        for route in routes:
            words = shlex.split(cli_call(route))
            assert words[0] == "a2kay", cli_call(route)
            (slug, leaf), kwargs = parse_verb(words[1:])
            expected = {("type_" if k == "type" else k): v for k, v in route.args.items()}
            assert {k: v for k, v in kwargs.items() if k in expected} == expected, f"{kind}: {cli_call(route)}"
            assert (slug, leaf) in {("graph", "query"), ("meta", "intro")}, f"{kind}: {cli_call(route)}"


def test_intro_kind_shows_the_declared_routes_as_rendered(cold: ColdServer) -> None:
    for kind, routes in _declared(cold).items():
        answer = cold.ask(Call(tool="intro", args={"kinds": [kind]}))
        assert answer.ok, answer.error
        shown = dig(answer.data(), "kinds", 0, "routes")
        assert shown == [{"ask": r.ask, "call": mcp_call(r)} for r in routes], kind


def test_a_route_is_parsed_as_written() -> None:
    call = parse_call('find(type="inbox", where={"status": "@open"}, order="when")')
    assert call == Call(tool="find", args={"type": "inbox", "where": {"status": "@open"}, "order": "when"})
    assert json.dumps(parse_call('intro(kinds=["a", "b"])').args) == '{"kinds": ["a", "b"]}'
