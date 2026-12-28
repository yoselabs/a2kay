from __future__ import annotations

from typing import TYPE_CHECKING

from any_markdown import parse_one

from a2kay.core.uri import resolution_key
from a2kay.services.graph.store import Edge

if TYPE_CHECKING:
    from a2kay.services.graph.store import GraphWrites, Origin


def wikilink_anchor(raw: str) -> str | None:
    link = parse_one(raw)
    return None if link is None else link.anchor


def emit_ref(
    store: GraphWrites,
    source_uri: str,
    edge_type: str,
    text: str,
    *,
    origin: Origin,
    source_span: str | None = None,
) -> None:
    store.upsert_edge(
        Edge(source_uri=source_uri, edge_type=edge_type, key=resolution_key(text), text=text, origin=origin, source_span=source_span),
    )


__all__ = ["emit_ref", "wikilink_anchor"]
