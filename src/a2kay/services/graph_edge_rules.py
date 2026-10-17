"""Shared edge-emission primitives for the graph indexer's edge rule.

Nothing here reads the store to decide what to emit. Extraction sees one entity's
file and emits rows keyed on the raw text it found; binding those rows to targets is
``index_vault``'s job, once, after the whole walk.

Split out of ``graph_indexer.py`` (AK014 500-SLOC) because both the top-level
frontmatter loop (``graph_indexer._index_edges_for``) and the inline-item link
loop (``graph_inline_index.emit_link``) need the identical
"is this value an explicit wikilink, else resolve-or-pend" primitives
(generic-edge-extraction D-A/D-B). Package-private to the graph-indexer family —
not part of the public service surface.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from any_markdown import parse_one

from a2kay.core.uri import resolution_key
from a2kay.services.graph_store import Edge

if TYPE_CHECKING:
    from a2kay.services.graph_store import GraphWrites, Origin


def wikilink_anchor(raw: str) -> str | None:
    """The resolvable anchor of ``raw`` iff it is authored as a full ``[[...]]`` link
    (generic-edge-extraction D-A) — the whole (stripped) string is one wikilink, not
    merely a string containing one. Returns ``None`` for a bare value, so a caller can
    branch on "explicit wikilink" vs "everything else" with one call.
    """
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
    """Emit one written reference, WAITING for a target (edge-lifecycle).

    It does not resolve, and that is the rule rather than an omission: extraction is
    a pure function of ONE entity's file. Resolving here made a unit's output depend
    on what other units had already derived, so the same vault produced a different
    graph depending on the order it was walked in — measured, not supposed: a
    assessment whose evidence was written after it stayed unbacked forever, because the
    later reindex that bound the evidence had no reason to revisit the assessment.
    ``index_vault`` binds every waiting row once, after the walk.
    """
    store.upsert_edge(
        Edge(source_uri=source_uri, edge_type=edge_type, key=resolution_key(text), text=text, origin=origin, source_span=source_span),
    )


__all__ = ["emit_ref", "wikilink_anchor"]
