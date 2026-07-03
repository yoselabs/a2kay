"""Entities as readable MCP resources (a2kay-mcp-resources).

Registers three ``@app.mcp.resource`` handlers on the App's MCP surface, a
discovery path from broad to specific:

* ``kay://entity`` — a static index listing the addressable kinds with counts
  and the address shape, so a client can discover what is attachable without
  receiving a URI per document.
* ``kay://entity/{kind}`` — a browse tier listing the entities of one kind
  (id, title, address), sourced from the graph index (no file reads).
* ``kay://entity/{kind}/{id}`` — a resource *template* returning an entity's
  canonical on-disk markdown (``text/markdown``), resolved on demand. One
  registration covers every entity; nothing is enumerated up front.

Resources are MCP-only by construction (``@app.mcp.*`` is single-surface) and
read-only; they introduce no new write path. Content resolution is the shared
``read_entity_markdown`` so the resource and ``entity.read`` cannot diverge.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.audit_middleware import audited
from a2kay.core.typed_errors import NotFoundError
from a2kay.services.entity_reader import read_entity_markdown

if TYPE_CHECKING:
    from pathlib import Path

    import a2kit

    from a2kay.core.audit_middleware import AuditEmitter
    from a2kay.services.graph_store import GraphStore
    from a2kay.services.ontology_store import OntologyStore

_ENTITY_TEMPLATE = "kay://entity/{kind}/{id}"
_ENTITY_BROWSE = "kay://entity/{kind}"
_ENTITY_INDEX = "kay://entity"


def _render_index(ontology: OntologyStore, graph: GraphStore) -> str:
    """A compact markdown table of kinds → entity counts (never per-document URIs)."""
    counts: dict[str, int] = dict.fromkeys(ontology.schemas, 0)
    for node in graph.all_nodes():
        counts[node.kind] = counts.get(node.kind, 0) + 1
    lines = [
        "# a2kay entities",
        "",
        f"Attach an entity by reading `{_ENTITY_TEMPLATE}`.",
        "",
        "| kind | count |",
        "| --- | --- |",
    ]
    lines.extend(f"| {kind} | {counts[kind]} |" for kind in sorted(counts))
    return "\n".join(lines) + "\n"


def _render_browse(kind: str, ontology: OntologyStore, graph: GraphStore) -> str:
    """A markdown listing of one kind's entities (id, title, address) from the graph.

    Unknown kind → ``NotFoundError``; a registered kind with no entities returns
    the header only. No per-entity file reads — the graph node holds id/title/uri.
    """
    if kind not in ontology.schemas:
        raise NotFoundError(f"kind not registered: {kind}")
    rows = sorted((n for n in graph.all_nodes() if n.kind == kind), key=lambda n: n.id)
    lines = [
        f"# {kind} entities",
        "",
        f"Read `{_ENTITY_TEMPLATE}` to attach one.",
        "",
        "| id | title | uri |",
        "| --- | --- | --- |",
    ]
    lines.extend(f"| {n.id} | {n.title or ''} | {n.uri} |" for n in rows)
    return "\n".join(lines) + "\n"


def register_entity_resources(
    app: a2kit.App, *, vault: Path, ontology: OntologyStore, graph: GraphStore, audit: AuditEmitter | None = None
) -> None:
    """Install the entity content + index resources on ``app``'s MCP surface.

    Each read emits one read-side activity record via ``@audited`` (reusing the
    verb machinery) when ``audit`` is wired; without it, recording is a no-op
    (a2kay-resource-audit). Resource verbs are namespaced ``resource.entity.*``
    so the activity log separates a resource read from an ``entity.*`` verb call.
    """

    @app.mcp.resource(uri=_ENTITY_TEMPLATE, name="entity", mime_type="text/markdown")
    @audited("resource.entity.read", emitter=audit)
    async def _entity_resource(kind: str, id: str) -> str:
        return read_entity_markdown(vault, ontology.schemas, graph, kind, id)

    @app.mcp.resource(uri=_ENTITY_BROWSE, name="entity-browse", mime_type="text/markdown")
    @audited("resource.entity.browse", emitter=audit)
    async def _entity_browse(kind: str) -> str:
        return _render_browse(kind, ontology, graph)

    @app.mcp.resource(uri=_ENTITY_INDEX, name="entity-index", mime_type="text/markdown")
    @audited("resource.entity.index", emitter=audit)
    async def _entity_index() -> str:
        return _render_index(ontology, graph)


__all__ = ["register_entity_resources"]
