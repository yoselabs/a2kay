"""OKF wire-param invariant: the entity classifier surfaces as ``type`` (okf-type-rename D-D).

The Python identifier is ``type_`` (``type`` is a builtin), exposed on the
MCP wire via ``Annotated[str, Field(alias="type")]``. FastMCP builds each tool's
emitted schema from the verb signature (carrying the aliased annotation) — so the
wire property is ``type`` while the Python param binds ``type_``. This pins the
emitted MCP tool schema for ``create`` and ``read`` so a dropped alias (which would
leak ``type_`` onto the wire) fails CI, AND proves a ``type``-keyed call binds and
round-trips end to end — driven through the real FastMCP server (no a2kit App).
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from fastmcp import Client

from a2kay.mcp.server import fastmcp_server_from_components
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path


def _wire_props(tmp_path: Path, tool_name: str) -> set[str]:
    c = init_and_build("wire-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    server = fastmcp_server_from_components(c)

    async def _run() -> set[str]:
        async with Client(server) as client:
            for t in await client.list_tools():
                if t.name == tool_name:
                    return set(t.inputSchema.get("properties", {}))
        msg = f"no such MCP tool: {tool_name}"
        raise AssertionError(msg)

    return asyncio.run(_run())


def test_create_exposes_classifier_as_type(tmp_path: Path) -> None:
    props = _wire_props(tmp_path, "entity_create")
    assert "type" in props, f"entity_create must expose the classifier as `type`; got {sorted(props)}"
    assert "kind" not in props
    assert "type_" not in props, "the Python identifier must not leak onto the wire"


def test_read_exposes_classifier_as_type(tmp_path: Path) -> None:
    props = _wire_props(tmp_path, "entity_read")
    assert "type" in props, f"entity_read must expose the classifier as `type`; got {sorted(props)}"
    assert "kind" not in props
    assert "type_" not in props


def test_read_exposes_id_bare(tmp_path: Path) -> None:
    """``id`` surfaces bare on the wire; the Python ``id_`` must not leak (builtins-shadowing)."""
    props = _wire_props(tmp_path, "entity_read")
    assert "id" in props, f"entity_read must expose the identity as `id`; got {sorted(props)}"
    assert "id_" not in props, "the Python identifier `id_` must not leak onto the wire"


def test_download_exposes_id_and_format_bare(tmp_path: Path) -> None:
    """``download`` exposes ``id``/``format`` bare; ``id_``/``format_`` must not leak."""
    props = _wire_props(tmp_path, "entity_download")
    assert {"type", "id", "format"} <= props, f"entity_download must expose type/id/format; got {sorted(props)}"
    assert "id_" not in props
    assert "format_" not in props


def test_type_keyed_create_binds_and_persists(tmp_path: Path) -> None:
    """A ``type``/``id``-keyed wire call binds to ``type_``/``id_`` and persists ``type:``/``id:``."""
    c = init_and_build("wire-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    server = fastmcp_server_from_components(c)

    async def _run() -> None:
        async with Client(server) as client:
            args = {"type": "note", "id": "hello", "slug": "hello", "frontmatter": {"title": "Hello"}, "body": "hi"}
            await client.call_tool("entity_create", args)

    asyncio.run(_run())
    persisted = (tmp_path / "vault" / "Notes" / "hello.md").read_text()
    assert "type: note" in persisted
    assert "id: hello" in persisted
