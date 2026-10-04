"""Phase 3 (sunset-a2kit-dependency): the FastMCP path beside the App path.

`fastmcp_server_from_components(c)` builds a **plain** `fastmcp.FastMCP` — no
`a2kit.App`, no a2kit DI container — by registering each router's bound verb
methods (which already close over their constructor-injected stores) as tools.
These tests pin the same agent-facing behavior the App path guarantees:

  * the MCP surface is exactly the frozen twelve (mirrors
    `test_mcp_surface_invariant` on the App path);
  * a real verb round-trips end-to-end through an in-memory `fastmcp.Client`
    (create → read), calling the same router method the App path calls;

all WITHOUT constructing an `a2kit.App`.
"""

from __future__ import annotations

import asyncio
import json
import re
from typing import TYPE_CHECKING, Any

from fastmcp import Client, FastMCP

from a2kay.mcp.server import build_internal_server, fastmcp_server_from_components
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

# The frozen agent-facing surface (design "Surface invariant"), identical to the
# set `test_mcp_surface_invariant` freezes on the App path.
_FROZEN_MCP_TOOLS = {
    "entity_create",
    "entity_update",
    "entity_delete",
    "entity_move",
    "entity_read",
    "search",
    "graph_query",
    "graph_validate_vault",
    "meta_intro",
    "meta_feedback",
    "entity_download",
    "entity_fetch_resource",
}


def _server(tmp_path: Path) -> FastMCP:
    c = init_and_build("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    return fastmcp_server_from_components(c)


def test_returns_plain_fastmcp(tmp_path: Path) -> None:
    server = _server(tmp_path)
    assert isinstance(server, FastMCP)


def test_mcp_surface_is_exactly_the_frozen_twelve(tmp_path: Path) -> None:
    server = _server(tmp_path)

    async def _names() -> set[str]:
        async with Client(server) as client:
            return {t.name for t in await client.list_tools()}

    names = asyncio.run(_names())
    assert names == _FROZEN_MCP_TOOLS, f"surface drift: {names ^ _FROZEN_MCP_TOOLS}"


def _descriptions(tmp_path: Path) -> dict[str, str]:
    server = _server(tmp_path)

    async def _list() -> dict[str, str]:
        async with Client(server) as client:
            return {t.name: t.description or "" for t in await client.list_tools()}

    return asyncio.run(_list())


def test_tool_descriptions_name_only_tools_an_agent_can_call(tmp_path: Path) -> None:
    """A description pointing at ``graph.backlinks`` sends an agent after a tool it does not have.

    MCP names are ``{router}_{leaf}``; the dotted spelling is the audit/CLI name, and
    several dotted verbs (``ontology.describe``) are not on MCP at all.
    """
    dotted = re.compile(r"\b(?:admin|entity|graph|meta|ontology|search)\.[a-z_]+\b")
    found = {name: dotted.findall(text) for name, text in _descriptions(tmp_path).items()}
    assert {name: refs for name, refs in found.items() if refs} == {}


def test_every_tool_has_a_description(tmp_path: Path) -> None:
    """The description is the verb's docstring; without one an agent sees only a name."""
    assert sorted(name for name, text in _descriptions(tmp_path).items() if not text.strip()) == []


# Every canonical verb a loopback job's ``ctx`` reaches over the spoke — the
# internal ``api`` surface must expose all of them (sunset Phase 5).
_LOOPBACK_VERBS = {
    "entity_read",
    "entity_create",
    "entity_update",
    "entity_delete",
    "entity_move",
    "entity_write_distilled",
    "meta_write_context_overlay",
    "graph_backlinks",
    "graph_broken_refs",
    "graph_walk",
    "graph_pending",
    "graph_edges",
    # `ctx.list` and `ctx.graph.query` are the same verb now (a2kay-641.5).
    "graph_query",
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


def test_internal_surface_is_wider_than_the_mcp_twelve(tmp_path: Path) -> None:
    c = init_and_build("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")

    async def _names(server: FastMCP) -> set[str]:
        async with Client(server) as client:
            return {t.name for t in await client.list_tools()}

    internal = asyncio.run(_names(build_internal_server(c)))
    # `entity_write_distilled` is api-only (surfaces=_SPOKE) — on the spoke, off
    # the agent-facing twelve. Its presence here proves the surface widened.
    assert "entity_write_distilled" in internal
    assert "entity_write_distilled" not in _FROZEN_MCP_TOOLS


def test_create_then_read_roundtrips_through_the_client(tmp_path: Path) -> None:
    server = _server(tmp_path)

    async def _roundtrip() -> object:
        async with Client(server) as client:
            await client.call_tool(
                "entity_create",
                {"type": "project", "id": "p1", "slug": "p1", "frontmatter": {"title": "First"}},
            )
            return await client.call_tool("entity_read", {"type": "project", "id": "p1"})

    res: Any = asyncio.run(_roundtrip())
    # The read result carries the created entity — assert its title survives the
    # round-trip regardless of which wire channel FastMCP populated.
    blob = json.dumps(res.structured_content) + (res.content[0].text if res.content else "")
    assert "First" in blob


# The envelope keys the agent surface serializes (envelope v2, frozen by
# tests/test_preservation_surfaces.py). Skill self-correction reads {code, details}.
_FROZEN_ENVELOPE_KEYS = {"code", "message", "hint", "retryable", "details", "envelope_version"}


def test_typed_error_renders_the_frozen_envelope(tmp_path: Path) -> None:
    """A raised A2KayError surfaces as is_error + structured `{"error": envelope}`.

    Preserves the App-path error contract (Invariant B) on the FastMCP path: the
    agent gets prose in `content` for the LLM AND the machine-readable envelope in
    `structured_content` — not the bare, envelope-less ToolError FastMCP emits for
    an unhandled exception.
    """
    server = _server(tmp_path)

    async def _err() -> Any:
        async with Client(server) as client:
            return await client.call_tool("entity_read", {"type": "project", "id": "does-not-exist"}, raise_on_error=False)

    res: Any = asyncio.run(_err())
    assert res.is_error is True
    envelope = res.structured_content["error"]
    assert set(envelope.keys()) == _FROZEN_ENVELOPE_KEYS
    assert envelope["code"] == "not_found"
    assert envelope["details"] == {"ref": "project/does-not-exist"}
    # The message reaches the LLM channel, the same string the envelope carries.
    assert res.content[0].text == envelope["message"]
