"""Shared edge-emission primitives for the graph indexer's edge rule.

Split out of ``graph_indexer.py`` (AK014 500-SLOC) because both the top-level
frontmatter loop (``graph_indexer._index_edges_for``) and the statement sub-field
loop (``graph_statement_index.index_statement_edges``) need the identical
"is this value an explicit wikilink, else resolve-or-pend" primitives
(generic-edge-extraction D-A/D-B). Package-private to the graph-indexer family —
not part of the public service surface.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.links import WIKILINK_RE, link_anchor
from a2kay.services.graph_store import Edge

if TYPE_CHECKING:
    from a2kay.services.graph_store import GraphStore


def wikilink_anchor(raw: str) -> str | None:
    """The resolvable anchor of ``raw`` iff it is authored as a full ``[[...]]`` link
    (generic-edge-extraction D-A) — the whole (stripped) string is one wikilink, not
    merely a string containing one. Returns ``None`` for a bare value, so a caller can
    branch on "explicit wikilink" vs "everything else" with one call.
    """
    text = raw.strip()
    if WIKILINK_RE.fullmatch(text) is None:
        return None
    return link_anchor(text)


def emit_relation_edge(
    store: GraphStore,
    source_uri: str,
    edge_type: str,
    ref_text: str,
    *,
    authored: str,
) -> tuple[int, int, str | None]:
    """Resolve ``ref_text`` and upsert one edge (bound or pending), recording ``authored``
    (generic-edge-extraction D-C) on every path. A wikilink-authored bound edge is
    ``origin='wikilink'``; a bare declared-relation bound edge is ``origin='frontmatter_ref'``
    — the same axis :meth:`GraphStore.promote_pending` uses to bind later. Returns
    ``(edges_upserted, pending_edges, target_uri)`` — the target is ``None`` when pending,
    letting callers (statement evidence) collect only resolved targets.
    """
    target_uri, _candidates = store.resolve(ref_text, source_type="unknown")
    if target_uri:
        origin = "wikilink" if authored == "wikilink" else "frontmatter_ref"
        store.upsert_edge(Edge(source_uri=source_uri, target_uri=target_uri, edge_type=edge_type, origin=origin, authored=authored))
        return 1, 0, target_uri
    store.upsert_edge(
        Edge(source_uri=source_uri, target_uri=None, edge_type=edge_type, origin="pending", target_name_text=ref_text, authored=authored),
    )
    return 0, 1, None


__all__ = ["emit_relation_edge", "wikilink_anchor"]
