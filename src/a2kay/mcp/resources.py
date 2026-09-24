"""Entities as readable MCP resources (a2kay-mcp-resources).

Registers three ``@app.mcp.resource`` handlers on the App's MCP surface, a
discovery path from broad to specific:

* ``kay://entity`` — a static index listing the addressable types with counts
  and the address shape, so a client can discover what is attachable without
  receiving a URI per document.
* ``kay://entity/{type_}`` — a browse tier listing the entities of one type
  (id, title, address), sourced from the graph index (no file reads).
* ``kay://entity/{type_}/{id_}`` — a resource *template* returning an entity's
  canonical on-disk markdown (``text/markdown``), resolved on demand. One
  registration covers every entity; nothing is enumerated up front.

Resources are MCP-only by construction (``@app.mcp.*`` is single-surface) and
read-only; they introduce no new write path. Content resolution is the shared
``read_entity_markdown`` so the resource and ``entity.read`` cannot diverge.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol, TypeVar

from a2kay.services.audit_middleware import audited
from a2kay.services.entity_reader import read_entity_markdown
from a2kay.services.ontology_store import require_type

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from a2kay.services.audit_middleware import AuditEmitter
    from a2kay.services.graph_store import GraphStore
    from a2kay.services.ontology_store import OntologyStore

# The ``{type_}``/``{id_}`` template variables are the OKF classifier + identity
# value. These are raw FastMCP resource templates (not router verbs): FastMCP binds
# each path variable to the equally-named handler param by Python name and, unlike
# the tool surface, offers no ``Field(alias=…)`` layer for resources — it validates
# that the template vars are a subset of the raw param names. Since those params are
# Python locals that would shadow the ``type``/``id`` builtins, they carry the
# trailing-underscore quirk (glossary Contexts rule), so the template placeholders
# take the same spelling to keep the name binding. This is a placeholder LABEL only:
# a resolved URI still embeds the VALUES (``kay://entity/project/85``) with no
# underscore, identical to before — the wire keys and resolved addresses are unchanged.
_ENTITY_TEMPLATE = "kay://entity/{type_}/{id_}"
_ENTITY_BROWSE = "kay://entity/{type_}"
_ENTITY_INDEX = "kay://entity"


def _render_index(ontology: OntologyStore, graph: GraphStore) -> str:
    """A compact markdown table of types → entity counts (never per-document URIs)."""
    counts: dict[str, int] = dict.fromkeys(ontology.schemas, 0)
    for node in graph.all_nodes():
        counts[node.type] = counts.get(node.type, 0) + 1
    lines = [
        "# a2kay entities",
        "",
        f"Attach an entity by reading `{_ENTITY_TEMPLATE}`.",
        "",
        "| type | count |",
        "| --- | --- |",
    ]
    lines.extend(f"| {type_} | {counts[type_]} |" for type_ in sorted(counts))
    return "\n".join(lines) + "\n"


def _render_browse(type_: str, ontology: OntologyStore, graph: GraphStore) -> str:
    """A markdown listing of one type's entities (id, title, address) from the graph.

    Unknown type → ``UnknownTypeError`` (with the registered set); a registered
    type with no entities returns the header only. No per-entity file reads — the
    graph node holds id/title/uri.
    """
    require_type(ontology.schemas, type_)
    rows = sorted((n for n in graph.all_nodes() if n.type == type_), key=lambda n: n.id)
    lines = [
        f"# {type_} entities",
        "",
        f"Read `{_ENTITY_TEMPLATE}` to attach one.",
        "",
        "| id | title | uri |",
        "| --- | --- | --- |",
    ]
    lines.extend(f"| {n.id} | {n.title or ''} | {n.uri} |" for n in rows)
    return "\n".join(lines) + "\n"


_H = TypeVar("_H", bound="Callable[..., Any]")


class ResourceHost(Protocol):
    """What this module needs of a server: the one decorator it calls.

    Not :class:`fastmcp.FastMCP`. The docstring below already said "any object exposing
    the ``.resource(...)`` decorator" while the annotation said otherwise, and the
    annotation is the half a checker reads — so the test's capture double, which is
    exactly that object, was a type error for being what the docstring asked for.
    """

    def resource(self, *, uri: str, name: str, mime_type: str) -> Callable[[_H], _H]: ...


def register_entity_resources(
    mcp: ResourceHost, *, vault: Path, ontology: OntologyStore, graph: GraphStore, audit: AuditEmitter | None = None
) -> None:
    """Install the entity content + index resources on the ``mcp`` surface.

    ``mcp`` is anything exposing the FastMCP
    ``.resource(uri=…, name=…, mime_type=…)`` decorator — the serve path passes the real
    ``fastmcp.FastMCP``.

    Each read emits one read-side activity record via ``@audited`` (reusing the
    verb machinery) when ``audit`` is wired; without it, recording is a no-op
    (a2kay-resource-audit). Resource verbs are namespaced ``resource.entity.*``
    so the activity log separates a resource read from an ``entity.*`` verb call.
    """

    @mcp.resource(uri=_ENTITY_TEMPLATE, name="entity", mime_type="text/markdown")
    @audited("resource.entity.read", emitter=audit)
    async def _entity_resource(type_: str, id_: str) -> str:
        return read_entity_markdown(vault, ontology.schemas, graph, type_, id_)

    @mcp.resource(uri=_ENTITY_BROWSE, name="entity-browse", mime_type="text/markdown")
    @audited("resource.entity.browse", emitter=audit)
    async def _entity_browse(type_: str) -> str:
        return _render_browse(type_, ontology, graph)

    @mcp.resource(uri=_ENTITY_INDEX, name="entity-index", mime_type="text/markdown")
    @audited("resource.entity.index", emitter=audit)
    async def _entity_index() -> str:
        return _render_index(ontology, graph)


__all__ = ["register_entity_resources"]
