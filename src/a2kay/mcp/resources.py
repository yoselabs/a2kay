"""Entities, and the intro manifest, as readable MCP resources (a2kay-mcp-resources).

Registers four ``@app.mcp.resource`` handlers on the MCP surface:

* ``kay://entity`` — an index of the kinds with counts, pointing at ``read(ref)``;
* ``kay://entity/{type_}`` — a browse tier listing one kind's entities as ``ref | title``,
  from the graph index (no file reads);
* ``kay://entity/{type_}/{id_}`` — one entity rendered as markdown from the same model
  ``read`` returns (mcp-wire-v2 D8): never the file on disk;
* ``kay://intro`` — the L0 ``intro`` manifest as markdown (D7). Additive: no known client
  fetches a resource unprompted, so the ``intro`` tool stays the entry point.

Resources are MCP-only and read-only; they introduce no write path. A resource needs a
URI, so this is the one place the MCP surface shows a ``kay://`` one.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, cast

from fastmcp.resources import ResourceContent

from a2kay.core import sections
from a2kay.core.call_context import base_visibility, current_call
from a2kay.core.uri import ref as entity_ref
from a2kay.services.audit_middleware import audited
from a2kay.services.entity_view import entity_view
from a2kay.services.ontology_store import require_type

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from fastmcp import FastMCP

    from a2kay.core.sensitivity import Visibility
    from a2kay.services.audit_middleware import AuditEmitter
    from a2kay.services.entity_store import EntityStore
    from a2kay.services.graph_store import GraphReads
    from a2kay.services.ontology_store import OntologyStore
    from a2kay.wire.models import EntityRead, IntroResult

# The ``{type_}``/``{id_}`` template variables bind to the equally-named handler params
# by Python name; FastMCP offers no alias layer for resources, so the placeholders take
# the trailing-underscore spelling (glossary Contexts rule). A resolved URI still embeds
# the VALUES (``kay://entity/project/85``).
_ENTITY_TEMPLATE = "kay://entity/{type_}/{id_}"
_ENTITY_BROWSE = "kay://entity/{type_}"
_ENTITY_INDEX = "kay://entity"
_INTRO = "kay://intro"


def _render_index(ontology: OntologyStore, graph: GraphReads, visibility: Visibility) -> str:
    """A compact markdown table of kinds → entity counts (never per-entity URIs), over what
    ``visibility`` admits."""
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
    """A markdown listing of one kind's entities (``ref | title``) from the graph.

    Unknown kind → ``UnknownTypeError`` (with the registered set); a registered kind with
    no entities returns the header only.
    """
    require_type(ontology.schemas, type_)
    rows = sorted((n for n in graph.all_nodes(visibility=visibility) if n.type == type_ and n.derived_from is None), key=lambda n: n.id)
    lines = [f"# {type_} entities", "", "Call `read(ref)` to open one.", "", "| ref | title |", "| --- | --- |"]
    lines.extend(f"| {n.type}/{n.id} | {n.title or ''} |" for n in rows)
    return "\n".join(lines) + "\n"


def render_entity(read: EntityRead) -> str:
    """One entity as markdown, from the read model: title, ref, fields, attachments, body."""
    lines = [f"# {read.title or read.ref}", "", f"ref: `{read.ref}`", ""]
    lines.extend(f"- {name}: {_shown(value)}" for name, value in read.fields.items())
    if read.meta.attachments:
        lines.extend(["", "Attachments: " + ", ".join(a.name for a in read.meta.attachments)])
    lines.extend(["", read.body.rstrip("\n")])
    return "\n".join(lines).rstrip("\n") + "\n"


def _shown(value: Any) -> str:
    """A field value as the rendering shows it: a link as its ref and title."""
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
    """The L0 manifest as markdown: the owner, the map and its routes, the menu, the rules."""
    lines = ["# a2kay knowledge base", ""]
    user = intro.user
    if user is not None:
        owner = user.name or (user.person.title if user.person is not None else None)
        lines.append(f"Owner: {owner}" if owner else "Owner: no profile yet")
        if user.fix:
            lines.append(f"Fix: {user.fix}")
        lines.append("")
    if intro.map is not None:
        lines.extend(["## Kinds", ""])
        for k in intro.map.kinds:
            live = f", {k.live} live" if k.live is not None else ""
            latest = "; latest: " + ", ".join(f"{r.ref} {r.title or ''}".rstrip() for r in k.recent) if k.recent else ""
            lines.append(f"- {k.kind}: {k.count}{live}{latest}")
        lines.extend(["", "## Routes", ""])
        lines.extend(f"- {r.ask} → `{r.call}`" for r in intro.map.routes)
        lines.append("")
    if intro.ontology is not None:
        lines.extend(["## Menu", ""])
        lines.extend(f"- {t.name} ({t.count}): {t.when_to_use}" for t in intro.ontology)
        lines.append("")
    if intro.constitution is not None:
        for rules in (intro.constitution.engine_rules, intro.constitution.plugin_rules, intro.constitution.vault_rules):
            if rules:
                lines.extend(["## Rules", "", rules.strip(), ""])
    return "\n".join(lines).rstrip("\n") + "\n"


def _markdown(text: str) -> list[ResourceContent]:
    """``text`` labelled ``text/markdown`` on the wire.

    Returning a bare ``str`` is not enough for a resource TEMPLATE: FastMCP labels the
    read ``text/plain`` whatever the registration's ``mime_type`` says (fastmcp 3.4.4).
    """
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
    """Install the entity and intro resources on the ``mcp`` surface.

    Each read emits one read-side activity record via ``@audited`` when ``audit`` is
    wired (a2kay-resource-audit), namespaced ``resource.*`` so the activity log separates
    a resource read from a verb call.
    """

    @mcp.resource(uri=_ENTITY_TEMPLATE, name="entity", mime_type="text/markdown")
    @audited("resource.entity.read", emitter=audit)
    async def _entity_resource(type_: str, id_: str) -> list[ResourceContent]:
        entity = store.get(entity_ref(type_, id_))
        # A resource takes no opt-in: what an agent sees without one (entity-sensitivity).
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
