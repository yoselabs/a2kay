"""Entities as readable MCP resources (a2kay-mcp-resources).

`kay://entity/{type_}/{id_}` returns an entity's canonical markdown; `kay://entity`
is a compact types index. Both are MCP-only, additive, and read-only. We exercise
the recorded handler functions directly (the exact callables a2kit installs on the
FastMCP server) and assert the registrations on the MCP surface.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from a2kay.app import app_from_components, build_components
from a2kay.core.typed_errors import NotFoundError, UnknownTypeError
from a2kay.mcp_resources import register_entity_resources


def _app_and_components(tmp_path: Path) -> tuple[Any, Any]:
    c = build_components("res-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config", pack="k")
    return app_from_components(c), c


def _registration(app: Any, uri: str) -> Any:
    for reg in app.mcp.registrations:
        if reg.kind == "resource" and reg.fastmcp_kwargs.get("uri") == uri:
            return reg
    return None


def test_entity_resource_returns_markdown(tmp_path: Path) -> None:
    app, c = _app_and_components(tmp_path)
    asyncio.run(c.entity_router.create(type_="note", id_="alpha", slug="alpha", body="resource body"))

    reg = _registration(app, "kay://entity/{type_}/{id_}")
    assert reg is not None, "entity resource template must be registered"
    assert reg.fastmcp_kwargs.get("mime_type") == "text/markdown"

    out = asyncio.run(reg.fn(type_="note", id_="alpha"))
    assert "resource body" in out
    assert "type: note" in out


def test_resource_matches_entity_verb(tmp_path: Path) -> None:
    app, c = _app_and_components(tmp_path)
    asyncio.run(c.entity_router.create(type_="note", id_="beta", slug="beta", body="shared content"))

    reg = _registration(app, "kay://entity/{type_}/{id_}")
    resource_md = asyncio.run(reg.fn(type_="note", id_="beta"))
    read = asyncio.run(c.entity_router.read(type_="note", id_="beta"))
    # The verb parses the same file the resource returns verbatim.
    assert read.body in resource_md
    assert f"type: {read.type}" in resource_md


def test_missing_id_resource_raises(tmp_path: Path) -> None:
    app, _ = _app_and_components(tmp_path)
    reg = _registration(app, "kay://entity/{type_}/{id_}")
    with pytest.raises(NotFoundError):
        asyncio.run(reg.fn(type_="note", id_="ghost"))


def test_unknown_type_resource_raises(tmp_path: Path) -> None:
    app, _ = _app_and_components(tmp_path)
    reg = _registration(app, "kay://entity/{type_}/{id_}")
    with pytest.raises(UnknownTypeError):
        asyncio.run(reg.fn(type_="no_such_kind", id_="x"))


def test_index_lists_types_not_documents(tmp_path: Path) -> None:
    app, c = _app_and_components(tmp_path)
    asyncio.run(c.entity_router.create(type_="note", id_="one", slug="one", body="a"))
    asyncio.run(c.entity_router.create(type_="note", id_="two", slug="two", body="b"))

    reg = _registration(app, "kay://entity")
    assert reg is not None, "entity index resource must be registered"
    out = asyncio.run(reg.fn())
    assert "note" in out
    assert "kay://entity/{type_}/{id_}" in out  # advertises the address shape
    # It lists types with counts, not per-document URIs.
    assert "kay://entity/note/one" not in out
    assert "kay://entity/note/two" not in out


def test_resources_are_mcp_only_and_additive(tmp_path: Path) -> None:
    app, _ = _app_and_components(tmp_path)
    resource_uris = {r.fastmcp_kwargs.get("uri") for r in app.mcp.registrations if r.kind == "resource"}
    assert {"kay://entity/{type_}/{id_}", "kay://entity"} <= resource_uris
    # Resources are an MCP-surface concept; they are not projected as tools. (The
    # ``entity_fetch_resource`` verb is a tool by design — surface-hardening F1 — so
    # match the resource *registration* namespaces, not any name containing "resource".)
    tool_names = {d.name for d in app.tools()}
    assert not any(n.startswith("resource.") or "entity-index" in n for n in tool_names)
    # The entity verb surface is intact (resources are purely additive).
    assert any(n.endswith("read") or "entity" in n for n in tool_names)


# --- a2kay-entity-browse: the middle kay://entity/{type_} tier ----------------


def test_browse_lists_entities_of_a_type(tmp_path: Path) -> None:
    app, c = _app_and_components(tmp_path)
    asyncio.run(c.entity_router.create(type_="note", id_="one", slug="one", frontmatter={"title": "First"}, body="a"))
    asyncio.run(c.entity_router.create(type_="note", id_="two", slug="two", body="b"))

    reg = _registration(app, "kay://entity/{type_}")
    assert reg is not None, "browse resource template must be registered"
    assert reg.fastmcp_kwargs.get("mime_type") == "text/markdown"

    out = asyncio.run(reg.fn(type_="note"))
    assert "one" in out
    assert "two" in out
    assert "First" in out  # title when set
    assert "kay://entity/note/one" in out
    assert "kay://entity/note/two" in out


def test_browse_excludes_other_types(tmp_path: Path) -> None:
    app, c = _app_and_components(tmp_path)
    asyncio.run(c.entity_router.create(type_="note", id_="kept", slug="kept", body="a"))
    # Seed a person so a non-note entity exists; it must not appear in the note listing.
    asyncio.run(c.entity_router.create(type_="person", id_="alice", slug="alice", frontmatter={"title": "Alice"}))

    reg = _registration(app, "kay://entity/{type_}")
    out = asyncio.run(reg.fn(type_="note"))
    assert "kept" in out
    assert "alice" not in out
    assert "kay://entity/person/alice" not in out


def test_browse_empty_type_lists_nothing(tmp_path: Path) -> None:
    app, _ = _app_and_components(tmp_path)
    reg = _registration(app, "kay://entity/{type_}")
    out = asyncio.run(reg.fn(type_="note"))  # registered type, no entities
    assert "kay://entity/note/" not in out  # no rows
    assert out.strip()  # but a header is still returned (not empty/None)


def test_browse_unknown_type_raises(tmp_path: Path) -> None:
    app, _ = _app_and_components(tmp_path)
    reg = _registration(app, "kay://entity/{type_}")
    with pytest.raises(UnknownTypeError):
        asyncio.run(reg.fn(type_="no_such_kind"))


def test_three_resource_tiers_compose(tmp_path: Path) -> None:
    app, _ = _app_and_components(tmp_path)
    resource_uris = {r.fastmcp_kwargs.get("uri") for r in app.mcp.registrations if r.kind == "resource"}
    assert {"kay://entity", "kay://entity/{type_}", "kay://entity/{type_}/{id_}"} <= resource_uris
    # The browse tier is additive — not projected as a tool.
    tool_names = {d.name for d in app.tools()}
    assert not any("browse" in n or n == "entity-list" for n in tool_names)


# --- a2kay-resource-audit: resource reads emit a read-side activity record ----


class _CaptureMcp:
    """Records @app.mcp.resource registrations without a real FastMCP server."""

    def __init__(self) -> None:
        self.regs: dict[str, Any] = {}

    def resource(self, *, uri: str, **_kw: Any) -> Any:
        def _wrap(fn: Any) -> Any:
            self.regs[uri] = fn
            return fn

        return _wrap


class _FakeApp:
    def __init__(self) -> None:
        self.mcp = _CaptureMcp()


def test_resource_read_emits_one_audit_record(tmp_path: Path) -> None:
    app, c = _app_and_components(tmp_path)
    asyncio.run(c.entity_router.create(type_="note", id_="logged", slug="logged", body="x"))

    before = c.audit.count()
    reg = _registration(app, "kay://entity/{type_}/{id_}")
    asyncio.run(reg.fn(type_="note", id_="logged"))

    rows = c.audit.query(verb="resource.entity.read")
    assert len(rows) == 1
    assert rows[0].result == "ok"
    # Distinct from the entity verb.
    assert c.audit.query(verb="entity.read") == []
    assert c.audit.count() == before + 1


def test_failed_resource_read_records_error(tmp_path: Path) -> None:
    app, c = _app_and_components(tmp_path)
    reg = _registration(app, "kay://entity/{type_}/{id_}")
    with pytest.raises(NotFoundError):
        asyncio.run(reg.fn(type_="note", id_="ghost"))
    rows = c.audit.query(verb="resource.entity.read")
    assert len(rows) == 1
    assert rows[0].result.startswith("error:")


def test_index_and_browse_reads_are_recorded(tmp_path: Path) -> None:
    app, c = _app_and_components(tmp_path)
    asyncio.run(reg_fn(app, "kay://entity"))
    asyncio.run(reg_fn(app, "kay://entity/{type_}", type_="note"))
    assert len(c.audit.query(verb="resource.entity.index")) == 1
    assert len(c.audit.query(verb="resource.entity.browse")) == 1


def test_resource_read_without_emitter_records_nothing(tmp_path: Path) -> None:
    _, c = _app_and_components(tmp_path)
    asyncio.run(c.entity_router.create(type_="note", id_="quiet", slug="quiet", body="x"))
    before = c.audit.count()

    fake = _FakeApp()
    register_entity_resources(fake.mcp, vault=c.layout.vault_root, ontology=c.ontology, graph=c.graph, audit=None)
    out = asyncio.run(fake.mcp.regs["kay://entity/{type_}/{id_}"](type_="note", id_="quiet"))
    assert "x" in out  # read still works
    assert c.audit.count() == before  # nothing recorded


def reg_fn(app: Any, uri: str, **kwargs: Any) -> Any:
    """Call the recorded handler for ``uri`` with kwargs (await at call site)."""
    return _registration(app, uri).fn(**kwargs)
