"""Entities as readable MCP resources (a2kay-mcp-resources).

`kay://entity/{type_}/{id_}` returns an entity's canonical markdown; `kay://entity`
is a compact types index. Both are MCP-only, additive, and read-only. The resources
are registered on a real FastMCP server and read through a real client, so the URI
template's binding to the handler's parameters and the MIME type a client receives
are both under test — a capturing stand-in exercised neither, and hid a template
read arriving as `text/plain`.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ResourceError
from mcp.types import TextResourceContents

from a2kay.core.typed_errors import NotFoundError, UnknownTypeError
from a2kay.mcp.resources import register_entity_resources
from a2kay.verb_derivation import derive_descriptors
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components


def _resources(tmp_path: Path, *, audit: bool = True) -> tuple[FastMCP, Components]:
    c = init_and_build("res-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config", pack="k")
    mcp = FastMCP("res-test")
    register_entity_resources(mcp, vault=c.layout.vault_root, ontology=c.ontology, graph=c.graph, audit=c.emitter if audit else None)
    return mcp, c


def _read(mcp: FastMCP, uri: str) -> str:
    """Read ``uri`` as a client would; every entity resource must arrive as markdown."""

    async def go() -> str:
        async with Client(mcp) as client:
            (content,) = await client.read_resource(uri)
        assert isinstance(content, TextResourceContents)
        assert content.mimeType == "text/markdown", f"{uri} arrived as {content.mimeType}"
        return content.text

    return asyncio.run(go())


def _read_error(mcp: FastMCP, uri: str) -> BaseException | None:
    """The a2kay error behind a failed read. FastMCP wraps it in a ResourceError."""
    with pytest.raises(ResourceError) as info:
        asyncio.run(mcp.read_resource(uri))
    return info.value.__cause__


def _registered(mcp: FastMCP) -> dict[str, str]:
    """Every registered resource and template: address → declared MIME type."""

    async def go() -> dict[str, str]:
        templates = {t.uri_template: t.mime_type for t in await mcp.list_resource_templates()}
        return templates | {str(r.uri): r.mime_type for r in await mcp.list_resources()}

    return asyncio.run(go())


def _tool_names(c: Components) -> set[str]:
    return {d.name for router in c.routers for d in derive_descriptors(router)}


def test_entity_resource_returns_markdown(tmp_path: Path) -> None:
    mcp, c = _resources(tmp_path)
    asyncio.run(c.entity_router.create(type_="note", id_="alpha", slug="alpha", frontmatter={"title": "Alpha"}, body="resource body"))

    assert _registered(mcp).get("kay://entity/{type_}/{id_}") == "text/markdown"

    out = _read(mcp, "kay://entity/note/alpha")
    assert "resource body" in out
    assert "type: note" in out


def test_resource_matches_entity_verb(tmp_path: Path) -> None:
    mcp, c = _resources(tmp_path)
    asyncio.run(c.entity_router.create(type_="note", id_="beta", slug="beta", frontmatter={"title": "Beta"}, body="shared content"))

    resource_md = _read(mcp, "kay://entity/note/beta")
    read = asyncio.run(c.entity_router.read(type_="note", id_="beta"))
    # The verb parses the same file the resource returns verbatim.
    assert read.body in resource_md
    assert f"type: {read.type}" in resource_md


def test_missing_id_resource_raises(tmp_path: Path) -> None:
    mcp, _ = _resources(tmp_path)
    assert isinstance(_read_error(mcp, "kay://entity/note/ghost"), NotFoundError)


def test_unknown_type_resource_raises(tmp_path: Path) -> None:
    mcp, _ = _resources(tmp_path)
    assert isinstance(_read_error(mcp, "kay://entity/no_such_kind/x"), UnknownTypeError)


def test_index_lists_types_not_documents(tmp_path: Path) -> None:
    mcp, c = _resources(tmp_path)
    asyncio.run(c.entity_router.create(type_="note", id_="one", slug="one", frontmatter={"title": "One"}, body="a"))
    asyncio.run(c.entity_router.create(type_="note", id_="two", slug="two", frontmatter={"title": "Two"}, body="b"))

    out = _read(mcp, "kay://entity")
    assert "note" in out
    assert "kay://entity/{type_}/{id_}" in out  # advertises the address shape
    # It lists types with counts, not per-document URIs.
    assert "kay://entity/note/one" not in out
    assert "kay://entity/note/two" not in out


def test_resources_are_mcp_only_and_additive(tmp_path: Path) -> None:
    mcp, c = _resources(tmp_path)
    assert {"kay://entity/{type_}/{id_}", "kay://entity"} <= set(_registered(mcp))
    # Resources are an MCP-surface concept; they are not projected as verbs. (The
    # ``entity_fetch_resource`` verb is a tool by design — surface-hardening F1 — so
    # match the resource *registration* namespaces, not any name containing "resource".)
    tool_names = _tool_names(c)
    assert not any(n.startswith("resource.") or "entity-index" in n for n in tool_names)
    # The entity verb surface is intact (resources are purely additive).
    assert any(n.endswith("read") or "entity" in n for n in tool_names)


# --- a2kay-entity-browse: the middle kay://entity/{type_} tier ----------------


def test_browse_lists_entities_of_a_type(tmp_path: Path) -> None:
    mcp, c = _resources(tmp_path)
    asyncio.run(c.entity_router.create(type_="note", id_="one", slug="one", frontmatter={"title": "First"}, body="a"))
    asyncio.run(c.entity_router.create(type_="note", id_="two", slug="two", frontmatter={"title": "Two"}, body="b"))

    assert _registered(mcp).get("kay://entity/{type_}") == "text/markdown"

    out = _read(mcp, "kay://entity/note")
    assert "one" in out
    assert "two" in out
    assert "First" in out  # title when set
    assert "kay://entity/note/one" in out
    assert "kay://entity/note/two" in out


def test_browse_excludes_other_types(tmp_path: Path) -> None:
    mcp, c = _resources(tmp_path)
    asyncio.run(c.entity_router.create(type_="note", id_="kept", slug="kept", frontmatter={"title": "Kept"}, body="a"))
    # Seed a person so a non-note entity exists; it must not appear in the note listing.
    asyncio.run(c.entity_router.create(type_="person", id_="301", slug="alice", frontmatter={"title": "Alice"}))

    out = _read(mcp, "kay://entity/note")
    assert "kept" in out
    assert "alice" not in out
    assert "kay://entity/person/301" not in out


def test_browse_empty_type_lists_nothing(tmp_path: Path) -> None:
    mcp, _ = _resources(tmp_path)
    out = _read(mcp, "kay://entity/note")  # registered type, no entities
    assert "kay://entity/note/" not in out  # no rows
    assert out.strip()  # but a header is still returned (not empty/None)


def test_browse_unknown_type_raises(tmp_path: Path) -> None:
    mcp, _ = _resources(tmp_path)
    assert isinstance(_read_error(mcp, "kay://entity/no_such_kind"), UnknownTypeError)


def test_three_resource_tiers_compose(tmp_path: Path) -> None:
    mcp, c = _resources(tmp_path)
    assert {"kay://entity", "kay://entity/{type_}", "kay://entity/{type_}/{id_}"} <= set(_registered(mcp))
    # The browse tier is additive — not projected as a verb.
    tool_names = _tool_names(c)
    assert not any("browse" in n or n == "entity-list" for n in tool_names)


# --- a2kay-resource-audit: resource reads emit a read-side activity record ----


def test_resource_read_emits_one_audit_record(tmp_path: Path) -> None:
    mcp, c = _resources(tmp_path)
    asyncio.run(c.entity_router.create(type_="note", id_="logged", slug="logged", frontmatter={"title": "Logged"}, body="x"))

    before = c.audit.count()
    _read(mcp, "kay://entity/note/logged")

    rows = c.audit.query(verb="resource.entity.read")
    assert len(rows) == 1
    assert rows[0].result == "ok"
    # Distinct from the entity verb.
    assert c.audit.query(verb="entity.read") == []
    assert c.audit.count() == before + 1


def test_failed_resource_read_records_error(tmp_path: Path) -> None:
    mcp, c = _resources(tmp_path)
    assert isinstance(_read_error(mcp, "kay://entity/note/ghost"), NotFoundError)
    rows = c.audit.query(verb="resource.entity.read")
    assert len(rows) == 1
    assert rows[0].result.startswith("error:")


def test_index_and_browse_reads_are_recorded(tmp_path: Path) -> None:
    mcp, c = _resources(tmp_path)
    _read(mcp, "kay://entity")
    _read(mcp, "kay://entity/note")
    assert len(c.audit.query(verb="resource.entity.index")) == 1
    assert len(c.audit.query(verb="resource.entity.browse")) == 1


def test_resource_read_without_emitter_records_nothing(tmp_path: Path) -> None:
    _, c = _resources(tmp_path)
    asyncio.run(c.entity_router.create(type_="note", id_="quiet", slug="quiet", frontmatter={"title": "Quiet"}, body="x"))
    before = c.audit.count()

    # Register a second set of resources with NO emitter → reads record nothing.
    noaudit = FastMCP("res-test-noaudit")
    register_entity_resources(noaudit, vault=c.layout.vault_root, ontology=c.ontology, graph=c.graph, audit=None)
    out = _read(noaudit, "kay://entity/note/quiet")
    assert "x" in out  # read still works
    assert c.audit.count() == before  # nothing recorded
