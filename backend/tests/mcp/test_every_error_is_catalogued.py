"""Every error an MCP tool returns carries a catalogue code (mcp-surface, error-catalogue 2.2).

Each MCP tool is driven into the failure paths it has, over an in-process FastMCP client:
the result is an error, its structured content is an envelope v2, its text is the
envelope's message, and its code is one the catalogue lists — and the one the scenario
names. No failure, typed or not, reaches the client as FastMCP's masked tool error.
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

import pytest
from fastmcp import Client
from fastmcp.client.client import CallToolResult
from mcp.types import TextContent, Tool

from a2kay.core.uri import ref as entity_ref
from a2kay.mcp.server import fastmcp_server_from_components
from tests._helpers import as_map, as_str, decider, run, structured
from tests._vault import init_and_build
from tests.architecture.test_error_catalogue import CATALOGUE

if TYPE_CHECKING:
    from pathlib import Path

    from fastmcp.server import FastMCP

    from a2kay.app import Components

_V2_KEYS = {"code", "message", "hint", "retryable", "details", "envelope_version"}
STALE = "0" * 64


@pytest.fixture
def c(tmp_path: Path) -> Components:
    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "cfg")
    for i in (1, 2, 3):
        run(c.entity_router.create(type_="project", id_=str(i), title=f"Project {i}", body="Notes.\n"))
    run(c.entity_router.create(type_="decision", fields=decider(c.entity_router), title="Use DuckDB", parent="project/3", body="Notes.\n"))
    run(c.entity_router.create(type_="note", id_="broken", title="Broken"))
    broken = c.layout.vault_root / c.entity_store.locate(entity_ref("note", "broken"))
    broken.write_text("---\ntitle: Broken\n<<<<<<< HEAD\nstatus: a\n=======\nstatus: b\n>>>>>>> theirs\n---\n", encoding="utf-8")
    return c


def _calls(c: Components, cursor: str) -> list[tuple[str, dict[str, object], str]]:
    """``(tool, arguments, expected code)`` — at least one failure for every MCP tool."""
    return [
        ("read", {"ref": "starship/1"}, "not_found"),
        ("read", {"ref": "project/404"}, "not_found"),
        ("read", {"ref": "Nobody Answers To This"}, "not_found"),
        ("read", {"ref": "project/1", "section": "nope"}, "unknown_section"),
        ("read", {"ref": "note/broken"}, "entity_unreadable"),
        ("read", {}, "invalid_argument"),
        ("create", {"type": "starship", "title": "Zephyr"}, "unknown_type"),
        ("create", {"type": "project", "body": "Notes.\n", "id": "1", "title": "Again"}, "id_exists"),
        ("create", {"type": "project", "body": "Notes.\n", "id": "9", "title": "Bad", "fields": {"mood": "x"}}, "validation_failed"),
        ("create", {"type": "note", "title": " "}, "id_required"),
        ("create", {"type": "project", "body": "Notes.\n", "title": "Owned", "fields": {"created": "2026-01-01"}}, "server_owned_key"),
        ("update", {"ref": "project/1", "version": STALE, "title": "X"}, "version_conflict"),
        ("update", {"ref": "project/1"}, "invalid_argument"),
        ("update", {"ref": "project/1", "version": STALE, "add": {"status": ["a"]}}, "invalid_argument"),
        ("update", {"ref": "project/1", "version": STALE, "unset": None}, "unknown_argument"),
        ("update", {"ref": "note/broken", "version": STALE, "title": "X"}, "entity_unreadable"),
        ("update", {"ref": "decision/1", "version": STALE, "parent": "project/1"}, "version_conflict"),
        ("delete", {"ref": "project/2", "version": STALE}, "version_conflict"),
        ("delete", {"ref": "project/404"}, "not_found"),
        ("attachment", {"ref": "project/1", "format": "gzip"}, "invalid_argument"),
        ("attachment", {"ref": "project/1"}, "no_attachment"),
        ("find", {"type": "project", "where": {"mood": "x"}}, "invalid_filter"),
        ("find", {"type": "project", "where": {"path": "x"}}, "invalid_filter"),
        ("find", {"backlinks_of": "project/1", "edge": "sponsor"}, "invalid_filter"),
        ("find", {"type": "project", "edge": "owner"}, "invalid_argument"),
        ("find", {"type": "project", "counts": ["mood"]}, "invalid_argument"),
        ("find", {"type": "project", "order": "-priority"}, "bad_order"),
        ("find", {"type": "project", "cursor": "not-a-cursor"}, "invalid_argument"),
        ("find", {"type": "note", "cursor": cursor}, "cursor_mismatch"),
        ("find", {"type": "project", "cursor": "k4.0000000000"}, "cursor_expired"),
        ("find", {"type": "starship"}, "unknown_type"),
        ("find", {"parent": "project/404"}, "not_found"),
        ("intro", {"bogus": 1}, "unknown_argument"),
        ("intro", {"view": "memory"}, "invalid_argument"),
        ("intro", {"kinds": ["starship"]}, "unknown_type"),
        ("feedback", {"situation": "x"}, "invalid_argument"),
    ]


async def _first_cursor(client: Client) -> str:
    page = await client.call_tool("find", {"type": "project", "limit": 1})
    cursor = structured(page).get("next_cursor")
    assert cursor, "the fixture needs a second page to mint a cursor"
    return str(cursor)


def _assert_catalogued(tool: str, result: CallToolResult, expected: str) -> dict[str, object]:
    assert result.is_error is True, f"{tool}: did not fail"
    envelope = (result.structured_content or {}).get("error")
    assert isinstance(envelope, dict), f"{tool}: no envelope — {result.content}"
    first = result.content[0]
    assert isinstance(first, TextContent)
    details = as_map(envelope["details"])
    assert set(envelope) == _V2_KEYS
    assert envelope["envelope_version"] == "2"
    assert envelope["code"] in CATALOGUE
    assert envelope["code"] == expected, f"{tool}: {envelope['code']} ≠ {expected} — {envelope['message']}"
    assert first.text.startswith(envelope["message"])
    assert "reason" not in details
    return envelope


def test_every_tool_failure_is_a_catalogued_envelope(c: Components) -> None:
    server = fastmcp_server_from_components(c)

    async def scenario() -> list[tuple[str, CallToolResult, str]]:
        async with Client(server) as client:
            cursor = await _first_cursor(client)
            calls = _calls(c, cursor)
            out: list[tuple[str, CallToolResult, str]] = []
            for tool, args, expected in calls:
                result = await client.call_tool(tool, args, raise_on_error=False)
                assert isinstance(result, CallToolResult)
                out.append((tool, result, expected))
            return out

    results = asyncio.run(scenario())
    for tool, result, expected in results:
        _assert_catalogued(tool, result, expected)
    tools = {t.name for t in asyncio.run(_tools(server))}
    assert {tool for tool, _, _ in results} == tools, "every MCP tool is driven into a failure"


async def _tools(server: FastMCP) -> list[Tool]:
    client = Client(server)
    async with client:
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

    async def call() -> CallToolResult:
        async with Client(server) as client:
            result = await client.call_tool("read", {"ref": "project/1"}, raise_on_error=False)
            assert isinstance(result, CallToolResult)
            return result

    with caplog.at_level(logging.ERROR, logger="a2kay.mcp.server"):
        result = asyncio.run(call())

    envelope = _assert_catalogued("read", result, "internal_error")
    details = as_map(envelope["details"])
    trace_id = as_str(details["trace_id"])
    assert set(details) == {"trace_id"}
    assert envelope["retryable"] is False
    assert "secret-internal-detail" not in str(envelope)
    logged = [r for r in caplog.records if trace_id in r.getMessage()]
    assert logged, "the server log names the trace id"
    exc_info = logged[0].exc_info
    assert isinstance(exc_info, tuple)
    assert isinstance(exc_info[1], KeyError)
