from __future__ import annotations

import asyncio
import json
from typing import TYPE_CHECKING

import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ResourceError
from mcp.types import TextContent, TextResourceContents

from a2kay.core.typed_errors import NotFoundError, UnknownTypeError
from a2kay.mcp.resources import register_entity_resources
from a2kay.mcp.server import fastmcp_server_from_components
from tests._vault import init_and_build
from tests._verbs import verbs_of

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components


def _resources(tmp_path: Path, *, audit: bool = True) -> tuple[FastMCP, Components]:
    c = init_and_build("res-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config", plugin="numbered")
    mcp = FastMCP("res-test")
    register_entity_resources(
        mcp, store=c.entity_store, ontology=c.ontology, graph=c.graph, intro=c.meta_router.intro, audit=c.emitter if audit else None
    )
    return mcp, c


def _read(mcp: FastMCP, uri: str) -> str:

    async def go() -> str:
        async with Client(mcp) as client:
            (content,) = await client.read_resource(uri)
        assert isinstance(content, TextResourceContents)
        assert content.mimeType == "text/markdown", f"{uri} arrived as {content.mimeType}"
        return content.text

    return asyncio.run(go())


def _read_error(mcp: FastMCP, uri: str) -> BaseException | None:
    with pytest.raises(ResourceError) as info:
        asyncio.run(mcp.read_resource(uri))
    return info.value.__cause__


def _registered(mcp: FastMCP) -> dict[str, str]:

    async def go() -> dict[str, str]:
        templates = {t.uri_template: t.mime_type for t in await mcp.list_resource_templates()}
        return templates | {str(r.uri): r.mime_type for r in await mcp.list_resources()}

    return asyncio.run(go())


def _tool_names(c: Components) -> set[str]:
    return {d.name for d in verbs_of(c)}


def test_entity_resource_returns_markdown(tmp_path: Path) -> None:
    mcp, c = _resources(tmp_path)
    asyncio.run(c.entity_router.create(type_="note", id_="alpha", title="Alpha", body="resource body"))

    assert _registered(mcp).get("kay://entity/{type_}/{id_}") == "text/markdown"

    out = _read(mcp, "kay://entity/note/alpha")
    assert out.startswith("# Alpha\n")
    assert "ref: `note/alpha`" in out
    assert "resource body" in out
    assert not out.startswith("---"), "a rendering of the entity, not the file's frontmatter block"


def test_resource_matches_entity_verb(tmp_path: Path) -> None:
    mcp, c = _resources(tmp_path)
    asyncio.run(c.entity_router.create(type_="note", id_="beta", title="Beta", body="shared content"))

    resource_md = _read(mcp, "kay://entity/note/beta")
    read = asyncio.run(c.entity_router.read(ref="note/beta"))
    assert read.title is not None
    assert resource_md.startswith(f"# {read.title}\n")
    assert f"`{read.ref}`" in resource_md
    assert read.body in resource_md


@pytest.mark.parametrize(
    ("uri", "error"),
    [
        pytest.param("kay://entity/note/ghost", NotFoundError, id="missing_id"),
        pytest.param("kay://entity/no_such_kind/x", UnknownTypeError, id="unknown_type"),
    ],
)
def test_a_bad_address_resource_raises(tmp_path: Path, uri: str, error: type[Exception]) -> None:
    mcp, _ = _resources(tmp_path)
    assert isinstance(_read_error(mcp, uri), error)


def test_index_lists_types_not_documents(tmp_path: Path) -> None:
    mcp, c = _resources(tmp_path)
    asyncio.run(c.entity_router.create(type_="note", id_="one", title="One", body="a"))
    asyncio.run(c.entity_router.create(type_="note", id_="two", title="Two", body="b"))

    out = _read(mcp, "kay://entity")
    assert "note" in out
    assert "read(ref)" in out
    assert "kay://entity/{type_}/{id_}" in out
    assert "kay://entity/note/one" not in out
    assert "kay://entity/note/two" not in out


def test_resources_are_mcp_only_and_additive(tmp_path: Path) -> None:
    mcp, c = _resources(tmp_path)
    assert {"kay://entity/{type_}/{id_}", "kay://entity"} <= set(_registered(mcp))
    tool_names = _tool_names(c)
    assert not any(n.startswith("resource.") or "entity-index" in n for n in tool_names)
    assert any(n.endswith("read") or "entity" in n for n in tool_names)


def test_browse_lists_entities_of_a_type(tmp_path: Path) -> None:
    mcp, c = _resources(tmp_path)
    asyncio.run(c.entity_router.create(type_="note", id_="one", title="First", body="a"))
    asyncio.run(c.entity_router.create(type_="note", id_="two", title="Two", body="b"))

    assert _registered(mcp).get("kay://entity/{type_}") == "text/markdown"

    out = _read(mcp, "kay://entity/note")
    assert "one" in out
    assert "two" in out
    assert "First" in out
    assert "| note/one | First |" in out
    assert "| note/two | Two |" in out
    assert "kay://entity/note/one" not in out, "rows name entities by ref, not by URI"


def test_browse_excludes_other_types(tmp_path: Path) -> None:
    mcp, c = _resources(tmp_path)
    asyncio.run(c.entity_router.create(type_="note", id_="kept", title="Kept", body="a"))
    asyncio.run(c.entity_router.create(type_="person", id_="301", title="Alice"))

    out = _read(mcp, "kay://entity/note")
    assert "note/kept" in out
    assert "Alice" not in out
    assert "person/301" not in out


def test_three_resource_tiers_compose(tmp_path: Path) -> None:
    mcp, c = _resources(tmp_path)
    assert {"kay://entity", "kay://entity/{type_}", "kay://entity/{type_}/{id_}"} <= set(_registered(mcp))
    tool_names = _tool_names(c)
    assert not any("browse" in n or n == "entity-list" for n in tool_names)


def test_resource_read_emits_one_audit_record(tmp_path: Path) -> None:
    mcp, c = _resources(tmp_path)
    asyncio.run(c.entity_router.create(type_="note", id_="logged", title="Logged", body="x"))

    before = len(c.audit.query(limit=1_000_000))
    _read(mcp, "kay://entity/note/logged")

    rows = c.audit.query(verb="resource.entity.read")
    assert len(rows) == 1
    assert rows[0].result == "ok"
    assert c.audit.query(verb="entity.read") == []
    assert len(c.audit.query(limit=1_000_000)) == before + 1


def test_failed_resource_read_records_error(tmp_path: Path) -> None:
    mcp, c = _resources(tmp_path)
    assert isinstance(_read_error(mcp, "kay://entity/note/ghost"), NotFoundError)
    rows = c.audit.query(verb="resource.entity.read")
    assert len(rows) == 1
    assert rows[0].result.startswith("error:")


def test_resource_read_without_emitter_records_nothing(tmp_path: Path) -> None:
    _, c = _resources(tmp_path)
    asyncio.run(c.entity_router.create(type_="note", id_="quiet", title="Quiet", body="x"))
    before = len(c.audit.query(limit=1_000_000))

    noaudit = FastMCP("res-test-noaudit")
    register_entity_resources(noaudit, store=c.entity_store, ontology=c.ontology, graph=c.graph, intro=c.meta_router.intro, audit=None)
    out = _read(noaudit, "kay://entity/note/quiet")
    assert "x" in out
    assert len(c.audit.query(limit=1_000_000)) == before


def test_the_rendering_shows_a_link_by_ref_and_title_and_no_storage_key(tmp_path: Path) -> None:
    mcp, c = _resources(tmp_path)
    asyncio.run(c.entity_router.create(type_="person", id_="12", title="Robin Vale"))
    asyncio.run(c.entity_router.create(type_="project", id_="85", title="Acme Rollout", fields={"origin_party": "person/12"}, body="Plan."))
    out = _read(mcp, "kay://entity/project/85")
    assert out.startswith("# Acme Rollout\n")
    assert '- origin_party: person/12 "Robin Vale"' in out
    for storage in ("created:", "updated:", "version", "attachments:", "projection"):
        assert storage not in out
    assert out.rstrip().endswith("Plan.")


def test_the_intro_resource_matches_the_tool(tmp_path: Path) -> None:
    mcp, c = _resources(tmp_path)
    asyncio.run(c.entity_router.create(type_="project", id_="1", title="Acme Rollout", body="Notes.\n"))
    asyncio.run(c.entity_router.create(type_="project", id_="2", title="Fabrikam Pilot", body="Notes.\n"))
    assert _registered(mcp).get("kay://intro") == "text/markdown"
    out = _read(mcp, "kay://intro")
    intro = asyncio.run(c.meta_router.intro())
    assert intro.catalog is not None
    assert intro.next is not None
    payload = json.loads(out.split("```json\n", 1)[1].split("\n```", 1)[0])
    assert payload == intro.model_dump(mode="json")

    async def wire() -> None:
        async with Client(fastmcp_server_from_components(c)) as client:
            reply = await client.call_tool("intro", {})
            assert reply.structured_content is None
            assert isinstance(reply.content[0], TextContent)
            sent = {**payload, "catalog": {k: v for k, v in payload["catalog"].items() if k != "total"}}
            assert json.loads(reply.content[0].text) == sent
            tools = await client.list_tools()
            assert all(tool.outputSchema is None for tool in tools)

    asyncio.run(wire())
    assert "Acme Rollout" not in out
    assert "Fabrikam Pilot" not in out


def test_the_intro_tool_stays(tmp_path: Path) -> None:
    _mcp, c = _resources(tmp_path)
    assert any(d.mcp_name == "intro" for d in verbs_of(c) if "mcp" in d.expose)
