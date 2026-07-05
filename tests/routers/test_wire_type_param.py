"""OKF wire-param invariant: the entity classifier surfaces as ``type`` (okf-type-rename D-D).

The Python identifier is ``type_`` (``type`` is a builtin), exposed on the
MCP wire via ``Annotated[str, Field(alias="type")]``. a2kit's MCP adapter rewrites
each verb's ``__signature__`` (carrying the aliased annotation) and FastMCP builds
the emitted tool schema from it — so the wire property is ``type`` while the Python
param binds ``type_``. This pins the emitted MCP tool schema for ``create``
and ``read`` so a dropped alias (which would leak ``type_`` onto the wire)
fails CI, AND proves a ``type``-keyed call binds and round-trips end to end.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

from a2kit.packages.testing import client as tc

from a2kay.app import build_app


def _wire_props(tmp_path: Path, tool_name: str) -> set[str]:
    app = build_app(instance="wire-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")

    async def _run() -> set[str]:
        async with tc.TestClient(app) as c:
            tools = await c._client.list_tools()
            for t in tools:
                if t.name == tool_name:
                    return set(t.inputSchema.get("properties", {}))
        raise AssertionError(f"no such MCP tool: {tool_name}")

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
    app = build_app(instance="wire-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")

    async def _run() -> None:
        async with tc.TestClient(app) as c:
            await c._client.call_tool("entity_create", {"type": "note", "id": "hello", "slug": "hello", "body": "hi"})

    asyncio.run(_run())
    persisted = (tmp_path / "vault" / "Notes" / "hello.md").read_text()
    assert "type: note" in persisted
    assert "id: hello" in persisted
