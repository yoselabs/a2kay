"""Every error an MCP tool returns carries a catalogue code (mcp-surface, error-catalogue 2.2).

Each MCP tool is driven into the failure paths it has, over an in-process FastMCP client:
the result is an error, its structured content is an envelope v2, its text is the
envelope's message, and its code is one the catalogue lists — and the one the scenario
names. No failure, typed or not, reaches the client as FastMCP's masked tool error.
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any

import pytest
from fastmcp import Client

from a2kay.mcp.server import fastmcp_server_from_components
from tests._helpers import run
from tests._vault import init_and_build
from tests.test_error_catalogue import CATALOGUE

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components

_V2_KEYS = {"code", "message", "hint", "retryable", "details", "envelope_version"}
STALE = "0" * 64


@pytest.fixture
def c(tmp_path: Path) -> Components:
    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "cfg")
    for i in (1, 2, 3):
        run(c.entity_router.create(type_="project", id_=str(i), slug=f"p{i}", frontmatter={"title": f"Project {i}"}))
    run(c.entity_router.create(type_="note", id_="broken", slug="broken", frontmatter={"title": "Broken"}))
    broken = c.layout.vault_root / run(c.entity_router.read(type_="note", id_="broken")).path
    broken.write_text("---\ntitle: Broken\n<<<<<<< HEAD\nstatus: a\n=======\nstatus: b\n>>>>>>> theirs\n---\n", encoding="utf-8")
    return c


def _calls(c: Components, cursor: str) -> list[tuple[str, dict[str, Any], str]]:
    """``(tool, arguments, expected code)`` — at least one failure for every MCP tool."""
    return [
        ("entity_read", {"type": "starship", "id": "1"}, "unknown_type"),
        ("entity_read", {"type": "project", "id": "404"}, "not_found"),
        ("entity_read", {"type": "project", "id": "1", "section": "nope"}, "unknown_section"),
        ("entity_read", {"type": "note", "id": "broken"}, "entity_unreadable"),
        ("entity_read", {"type": "project"}, "invalid_argument"),
        ("entity_create", {"type": "project", "id": "1", "slug": "again", "frontmatter": {"title": "Again"}}, "id_exists"),
        ("entity_create", {"type": "project", "id": "9", "slug": "bad", "frontmatter": {"mood": "x"}}, "validation_failed"),
        ("entity_create", {"type": "note", "frontmatter": {"status": "draft"}}, "id_required"),
        ("entity_update", {"type": "project", "id": "1", "version": STALE, "frontmatter": {"title": "X"}}, "version_conflict"),
        ("entity_update", {"type": "project", "id": "1"}, "invalid_argument"),
        ("entity_update", {"type": "note", "id": "broken", "version": STALE, "frontmatter": {"title": "X"}}, "entity_unreadable"),
        ("entity_delete", {"type": "project", "id": "2", "version": STALE}, "version_conflict"),
        ("entity_delete", {"type": "project", "id": "404"}, "not_found"),
        ("entity_move", {"type": "project", "id": "3", "version": STALE}, "version_conflict"),
        ("entity_download", {"type": "project", "id": "1", "format": "gzip"}, "invalid_argument"),
        ("entity_download", {"type": "project", "id": "1"}, "no_attachment"),
        ("entity_fetch_resource", {"uri": "https://example.com/x"}, "invalid_argument"),
        ("graph_query", {"type": "project", "where": {"mood": "x"}}, "invalid_filter"),
        ("graph_query", {"type": "project", "order": "-priority"}, "bad_order"),
        ("graph_query", {"type": "project", "cursor": "not-a-cursor"}, "invalid_argument"),
        ("graph_query", {"type": "note", "cursor": cursor}, "cursor_mismatch"),
        ("graph_query", {"type": "starship"}, "unknown_type"),
        ("graph_validate_vault", {"bogus": 1}, "invalid_argument"),
        ("meta_intro", {"bogus": 1}, "invalid_argument"),
        ("meta_feedback", {"situation": "x"}, "invalid_argument"),
        ("search", {}, "invalid_argument"),
    ]


async def _first_cursor(client: Client) -> str:
    page = await client.call_tool("graph_query", {"type": "project", "limit": 1})
    cursor = (page.structured_content or {}).get("next_cursor")
    assert cursor, "the fixture needs a second page to mint a cursor"
    return str(cursor)


def _assert_catalogued(tool: str, result: Any, expected: str) -> dict[str, Any]:
    assert result.is_error is True, f"{tool}: did not fail"
    envelope = (result.structured_content or {}).get("error")
    assert isinstance(envelope, dict), f"{tool}: no envelope — {result.content}"
    assert set(envelope) == _V2_KEYS
    assert envelope["envelope_version"] == "2"
    assert envelope["code"] in CATALOGUE
    assert envelope["code"] == expected, f"{tool}: {envelope['code']} ≠ {expected} — {envelope['message']}"
    assert result.content[0].text == envelope["message"]
    assert "reason" not in envelope["details"]
    return envelope


def test_every_tool_failure_is_a_catalogued_envelope(c: Components) -> None:
    server = fastmcp_server_from_components(c)

    async def scenario() -> list[tuple[str, Any, str]]:
        async with Client(server) as client:
            cursor = await _first_cursor(client)
            calls = _calls(c, cursor)
            out = []
            for tool, args, expected in calls:
                out.append((tool, await client.call_tool(tool, args, raise_on_error=False), expected))
            return out

    results = asyncio.run(scenario())
    for tool, result, expected in results:
        _assert_catalogued(tool, result, expected)
    tools = {t.name for t in asyncio.run(_tools(server))}
    assert {tool for tool, _, _ in results} == tools, "every MCP tool is driven into a failure"


async def _tools(server: Any) -> list[Any]:
    async with Client(server) as client:
        return await client.list_tools()


def test_an_untyped_failure_is_internal_error_with_a_trace_id(
    c: Components, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    store = c.entity_router._store

    def broken_get(_ref: object) -> object:
        msg = "secret-internal-detail"
        raise KeyError(msg)

    monkeypatch.setattr(store, "get", broken_get)
    server = fastmcp_server_from_components(c)

    async def call() -> Any:
        async with Client(server) as client:
            return await client.call_tool("entity_read", {"type": "project", "id": "1"}, raise_on_error=False)

    with caplog.at_level(logging.ERROR, logger="a2kay.mcp.server"):
        result = asyncio.run(call())

    envelope = _assert_catalogued("entity_read", result, "internal_error")
    trace_id = envelope["details"]["trace_id"]
    assert set(envelope["details"]) == {"trace_id"}
    assert envelope["retryable"] is False
    assert "secret-internal-detail" not in str(envelope)
    logged = [r for r in caplog.records if trace_id in r.getMessage()]
    assert logged, "the server log names the trace id"
    assert logged[0].exc_info is not None
    assert isinstance(logged[0].exc_info[1], KeyError)
