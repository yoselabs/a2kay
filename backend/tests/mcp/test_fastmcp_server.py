from __future__ import annotations

import asyncio
import dataclasses
import json
import re
from typing import TYPE_CHECKING, override

import verbs
from fastmcp import Client, FastMCP
from mcp.types import TextContent

from a2kay.mcp.server import build_internal_server, fastmcp_server_from_components
from tests._helpers import structured
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from fastmcp.client.client import CallToolResult
    from mcp.types import Tool


_FROZEN_MCP_TOOLS = {"intro", "find", "read", "create", "update", "delete", "attachment", "feedback"}


def _server(tmp_path: Path) -> FastMCP:
    c = init_and_build("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    return fastmcp_server_from_components(c)


def _descriptions(tmp_path: Path) -> dict[str, str]:
    server = _server(tmp_path)

    async def _list() -> dict[str, str]:
        async with Client(server) as client:
            return {t.name: t.description or "" for t in await client.list_tools()}

    return asyncio.run(_list())


def test_tool_descriptions_name_only_tools_an_agent_can_call(tmp_path: Path) -> None:
    dotted = re.compile(r"\b(?:admin|entity|graph|meta|ontology|search)\.[a-z_]+\b")
    found = {name: dotted.findall(text) for name, text in _descriptions(tmp_path).items()}
    assert {name: refs for name, refs in found.items() if refs} == {}


def test_an_off_host_server_does_not_describe_arguments_it_does_not_offer(tmp_path: Path) -> None:
    c = init_and_build("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")

    async def _described(*, same_host: bool) -> dict[str, str]:
        async with Client(fastmcp_server_from_components(c, same_host=same_host)) as client:
            return {t.name: t.description or "" for t in await client.list_tools()}

    remote, local = asyncio.run(_described(same_host=False)), asyncio.run(_described(same_host=True))
    for tool in ("create", "update"):
        assert "body_file" not in remote[tool]
        assert "`attach`" not in remote[tool]
        assert "body_file" in local[tool]
    assert "cannot read your files" in remote["create"]
    assert "Import" in remote["create"]
    assert "items" in remote["create"]


def test_every_tool_has_a_description(tmp_path: Path) -> None:
    assert sorted(name for name, text in _descriptions(tmp_path).items() if not text.strip()) == []


_LOOPBACK_VERBS = {
    "entity_read",
    "entity_create",
    "entity_update",
    "entity_delete",
    "entity_attachment",
    "entity_write_distilled",
    "graph_backlinks",
    "graph_broken_refs",
    "graph_walk",
    "graph_pending",
    "graph_edges",
    "graph_query",
    "search_search",
}


def test_internal_server_exposes_the_full_loopback_surface(tmp_path: Path) -> None:
    c = init_and_build("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    internal = build_internal_server(c)

    async def _names(server: FastMCP) -> set[str]:
        async with Client(server) as client:
            return {t.name for t in await client.list_tools()}

    names = asyncio.run(_names(internal))
    missing = _LOOPBACK_VERBS - names
    assert not missing, f"internal spoke surface missing loopback verbs: {missing}"


def test_internal_surface_is_wider_than_the_mcp_eight(tmp_path: Path) -> None:
    c = init_and_build("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")

    async def _names(server: FastMCP) -> set[str]:
        async with Client(server) as client:
            return {t.name for t in await client.list_tools()}

    internal = asyncio.run(_names(build_internal_server(c)))
    assert "entity_write_distilled" in internal
    assert "entity_write_distilled" not in _FROZEN_MCP_TOOLS


def test_create_then_read_roundtrips_through_the_client(tmp_path: Path) -> None:
    server = _server(tmp_path)

    async def _roundtrip() -> CallToolResult:
        async with Client(server) as client:
            await client.call_tool("create", {"type": "project", "body": "Notes.\n", "id": "p1", "title": "First"})
            return await client.call_tool("read", {"ref": "project/p1"})

    res = asyncio.run(_roundtrip())
    blob = json.dumps(structured(res))
    assert "First" in blob


_FROZEN_ENVELOPE_KEYS = {"code", "message", "hint", "retryable", "details", "envelope_version"}


def test_typed_error_renders_the_frozen_envelope(tmp_path: Path) -> None:
    server = _server(tmp_path)

    async def _err() -> CallToolResult:
        async with Client(server) as client:
            return await client.call_tool("read", {"ref": "project/does-not-exist"}, raise_on_error=False)

    res = asyncio.run(_err())
    assert res.is_error is True
    assert res.structured_content is not None
    envelope = res.structured_content["error"]
    assert set(envelope.keys()) == _FROZEN_ENVELOPE_KEYS
    assert envelope["code"] == "not_found"
    assert envelope["details"] == {"ref": "project/does-not-exist"}
    first = res.content[0]
    assert isinstance(first, TextContent)
    assert first.text.startswith(envelope["message"])


def test_two_verbs_with_one_mcp_name_refuse_to_compose(tmp_path: Path) -> None:
    import pytest  # noqa: PLC0415

    from a2kay.routers import _base as verb  # noqa: PLC0415

    c = init_and_build("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")

    class _Twin(verb.Router):
        slug = "twin"
        group_description = "Two verbs that claim one MCP name."

        @verb.write(destructive=False, idempotent=True)
        async def update(self) -> None:
            """A second `update`."""

        tools = (update,)

    class _Twinned(type(c)):
        @property
        @override
        def routers(self) -> list[verb.Router]:
            return [*super().routers, _Twin()]

    twinned = _Twinned(**{f.name: getattr(c, f.name) for f in dataclasses.fields(c)})
    with pytest.raises(verbs.DuplicateToolError, match="'update'"):
        fastmcp_server_from_components(twinned)


def test_read_without_an_output_schema_still_returns_structured_content(tmp_path: Path) -> None:
    server = _server(tmp_path)

    async def _run() -> tuple[Tool, CallToolResult]:
        async with Client(server) as client:
            tools = {t.name: t for t in await client.list_tools()}
            created = await client.call_tool("create", {"type": "project", "body": "Notes.\n", "title": "Acme Rollout"})
            return tools["read"], await client.call_tool("read", {"ref": structured(created)["ref"]})

    tool, res = asyncio.run(_run())
    assert tool.outputSchema is None
    assert structured(res)["title"] == "Acme Rollout"


_NEGOTIATED_PROTOCOL = "2025-11-25"


def test_a_client_negotiates_the_pinned_protocol_revision(tmp_path: Path) -> None:
    server = _server(tmp_path)

    async def _init() -> int | str | None:
        async with Client(server) as client:
            return client.initialize_result.protocolVersion if client.initialize_result else None

    assert asyncio.run(_init()) == _NEGOTIATED_PROTOCOL
