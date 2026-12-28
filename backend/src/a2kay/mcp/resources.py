from __future__ import annotations

import json
from typing import TYPE_CHECKING, cast

from fastmcp.resources import ResourceContent

from a2kay.core.calls.call_context import base_visibility, current_call
from a2kay.core.schema import require_type
from a2kay.core.uri import ref as entity_ref
from a2kay.core.vault import sections
from a2kay.services.audit.middleware import audited
from a2kay.services.entity.view import entity_view

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from fastmcp import FastMCP

    from a2kay.core.sensitivity import Visibility
    from a2kay.services.audit.middleware import AuditEmitter
    from a2kay.services.entity.store import EntityStore
    from a2kay.services.graph.store import GraphReads
    from a2kay.services.ontology_store import OntologyStore
    from a2kay.wire.models import EntityRead, IntroResult

_ENTITY_TEMPLATE = "kay://entity/{type_}/{id_}"
_ENTITY_BROWSE = "kay://entity/{type_}"
_ENTITY_INDEX = "kay://entity"
_INTRO = "kay://intro"


def _render_index(ontology: OntologyStore, graph: GraphReads, visibility: Visibility) -> str:
    counts: dict[str, int] = dict.fromkeys(ontology.schemas, 0)
    for node in graph.all_nodes(visibility=visibility):
        counts[node.type] = counts.get(node.type, 0) + 1
    lines = [
        "# a2kay entities",
        "",
        f"Call `read(ref)` with a `type/id` ref, or read `{_ENTITY_TEMPLATE}`.",
        "",
        "| type | count |",
        "| --- | --- |",
    ]
    lines.extend(f"| {type_} | {counts[type_]} |" for type_ in sorted(counts))
    return "\n".join(lines) + "\n"


def _render_browse(type_: str, ontology: OntologyStore, graph: GraphReads, visibility: Visibility) -> str:
    require_type(ontology.schemas, type_)
    rows = sorted((n for n in graph.all_nodes(visibility=visibility) if n.type == type_ and n.derived_from is None), key=lambda n: n.id)
    lines = [f"# {type_} entities", "", "Call `read(ref)` to open one.", "", "| ref | title |", "| --- | --- |"]
    lines.extend(f"| {n.type}/{n.id} | {n.title or ''} |" for n in rows)
    return "\n".join(lines) + "\n"


def render_entity(read: EntityRead) -> str:
    lines = [f"# {read.title or read.ref}", "", f"ref: `{read.ref}`", ""]
    lines.extend(f"- {name}: {_shown(value)}" for name, value in read.fields.items())
    if read.meta.attachments:
        lines.extend(["", "Attachments: " + ", ".join(a.name for a in read.meta.attachments)])
    lines.extend(["", read.body.rstrip("\n")])
    return "\n".join(lines).rstrip("\n") + "\n"


def _shown(value: object) -> str:
    if isinstance(value, list):
        return ", ".join(_shown(v) for v in cast("list[object]", value))
    if not isinstance(value, dict):
        return str(value)
    mapping = cast("dict[str, object]", value)
    if set(mapping) <= {"ref", "title", "sensitivity"} and "ref" in mapping:
        ref, title = mapping.get("ref"), mapping.get("title")
        if ref is None:
            return str(title or "")
        return f'{ref} "{title}"' if title else str(ref)
    return json.dumps(mapping, ensure_ascii=False, default=str)


def render_intro(intro: IntroResult) -> str:
    return "# a2kay knowledge base\n\n```json\n" + intro.model_dump_json(indent=2) + "\n```\n"


def _markdown(text: str) -> list[ResourceContent]:
    return [ResourceContent(content=text, mime_type="text/markdown")]


def register_entity_resources(
    mcp: FastMCP,
    *,
    store: EntityStore,
    ontology: OntologyStore,
    graph: GraphReads,
    intro: Callable[[], Awaitable[IntroResult]],
    audit: AuditEmitter | None = None,
) -> None:

    @mcp.resource(uri=_ENTITY_TEMPLATE, name="entity", mime_type="text/markdown")
    @audited("resource.entity.read", emitter=audit)
    async def _entity_resource(type_: str, id_: str) -> list[ResourceContent]:
        entity = store.get(entity_ref(type_, id_))
        visibility = base_visibility(current_call())
        view = entity_view(entity, ontology.schemas.get(entity.type), graph, section=sections.ALL, visibility=visibility)
        return _markdown(render_entity(view))

    @mcp.resource(uri=_ENTITY_BROWSE, name="entity-browse", mime_type="text/markdown")
    @audited("resource.entity.browse", emitter=audit)
    async def _entity_browse(type_: str) -> list[ResourceContent]:
        return _markdown(_render_browse(type_, ontology, graph, base_visibility(current_call())))

    @mcp.resource(uri=_ENTITY_INDEX, name="entity-index", mime_type="text/markdown")
    @audited("resource.entity.index", emitter=audit)
    async def _entity_index() -> list[ResourceContent]:
        return _markdown(_render_index(ontology, graph, base_visibility(current_call())))

    @mcp.resource(uri=_INTRO, name="intro", mime_type="text/markdown")
    @audited("resource.intro", emitter=audit)
    async def _intro() -> list[ResourceContent]:
        return _markdown(render_intro(await intro()))


__all__ = ["register_entity_resources", "render_entity", "render_intro"]
