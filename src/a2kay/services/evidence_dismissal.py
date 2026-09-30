"""Dismissing a proposed evidence link writes the decision into the vault (a2kay-3ok).

A dismissal is a human decision, so it goes in a file: the statement item gains the
evidence under ``rejected_evidence``. The indexer turns that field into edges like any
link field, and the proposal store skips a pair with one. The proposal table then holds
nothing a matching run cannot rebuild.

The rejection sits on the statement item itself, so it travels with the item when its
``content`` is edited, which changes the item's uri.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from a2kay.core.typed_errors import NotFoundError
from a2kay.core.uri import parse as parse_uri
from a2kay.services.evidence_proposals import REJECTED_FIELD, STATEMENT_KIND
from a2kay.services.graph_inline_index import inline_items

if TYPE_CHECKING:
    from collections.abc import Mapping

    from a2kay.core.schema import EntityType
    from a2kay.core.uri import EntityURI
    from a2kay.services.entity_store import EntityStore
    from a2kay.services.graph_store import GraphReads, Node


def _link(evidence: Node) -> str:
    """A ``type/id`` anchor, which binds across kinds without ambiguity."""
    anchor = f"{evidence.type}/{evidence.id}"
    return f"[[{anchor}|{evidence.title}]]" if evidence.title else f"[[{anchor}]]"


def _already_rejected(graph: GraphReads, statement_uri: str, evidence_uri: str) -> bool:
    return any(e.edge_type == REJECTED_FIELD and e.target_uri == evidence_uri for e in graph.outgoing(statement_uri))


def dismiss(
    *,
    statement_uri: str,
    evidence_uri: str,
    graph: GraphReads,
    store: EntityStore,
    schemas: Mapping[str, EntityType],
) -> EntityURI | None:
    """Record that ``evidence_uri`` does not back ``statement_uri``.

    Returns the subject entity written, or ``None`` when the statement already rejects
    that evidence. Raises ``NotFoundError`` when the statement is not an indexed
    statement item or the evidence is not an entity. The caller holds the store's write
    lock and reindexes the returned entity.
    """
    statement = graph.get_node(statement_uri)
    if statement is None or statement.type != STATEMENT_KIND or statement.derived_from is None:
        msg = f"no statement {statement_uri}"
        raise NotFoundError(msg)
    evidence = graph.get_node(evidence_uri)
    if evidence is None or evidence.derived_from is not None:
        msg = f"no entity {evidence_uri}"
        raise NotFoundError(msg)
    if _already_rejected(graph, statement_uri, evidence_uri):
        return None

    owner = store.get(parse_uri(statement.derived_from))
    items = inline_items(statement.derived_from, schemas.get(owner.type), owner.frontmatter)
    item = next((i for i in items if i.uri == statement_uri), None)
    if item is None:
        msg = f"no statement {statement_uri} in {statement.derived_from}"
        raise NotFoundError(msg)
    link = _link(evidence)

    def rejected(entry: Mapping[str, Any]) -> dict[str, Any]:
        existing = entry.get(REJECTED_FIELD)
        values = list(existing) if isinstance(existing, list) else []
        return {**entry, REJECTED_FIELD: [*values, link]}

    # `inline_items` hands back the frontmatter's own item mappings, so identity
    # picks out the one statement to change.
    entries = [rejected(e) if e is item.values else e for e in owner.frontmatter[item.field.name]]
    store.save(parse_uri(statement.derived_from), set={item.field.name: entries})
    return parse_uri(statement.derived_from)


__all__ = ["dismiss"]
