"""Match an arriving document to the open statements it might support.

The join reactive verification is made of (evidence-verification D2). A statement's
``basis`` floors at ``asserted`` until evidence resolves, and nothing ever raised it
because doing so required a human to recall that a document they just filed proves
something they wrote earlier. This turns evidence *arrival* into that prompt.

Two passes, unioned, ranked, capped:

* **graph-local** — statements on the arriving entity's container parent, on entities
  it links to, and on entities that link to it. Deterministic, and crucially it reads
  no text, so it fires before any projection has filled the document's body.
* **search-widened** — the arriving entity's chunks matched against each open
  statement's ``content`` through the existing FTS index. This is what catches the case
  the feature exists for: a contract dropped into the inbox, linked to nothing.

Graph hits always outrank search hits (:data:`_GRAPH_BASE` sits above any BM25 score),
because a structural connection is a stronger signal of relevance than word overlap.

The matcher **only proposes**. It never writes ``evidence`` and never moves ``basis`` —
see D3: letting a fuzzy text match silently promote a statement from ``asserted`` to
``documented`` is the exact failure the derived-basis model exists to prevent.

Scoring is constants, not configuration. A knob nobody turns is worse than a number in
a module; if the queue proves noisy, tighten :data:`_MAX_PROPOSALS` first.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from a2kay.core.uri import STATEMENT_TYPE

if TYPE_CHECKING:
    from a2kay.services.evidence_proposals import EvidenceProposalStore, OpenStatement
    from a2kay.services.graph_store import GraphReads
    from a2kay.services.search.index import SearchStore

# Graph hits start here so they sort above any BM25 score (D2: structure beats overlap).
_GRAPH_BASE = 100.0

# Relation bonuses within the graph pass, most-specific first. A statement on the
# document's own container parent is the strongest structural signal available.
_PARENT_BONUS = 3.0
_OUTGOING_BONUS = 2.0
_INCOMING_BONUS = 1.0

# FTS rows to consider per open statement. The query is the statement's content; we
# only care whether the arriving entity is among the hits, so this need not be large.
_LEX_ROWS = 25
# A whole document is the query now, and BM25 tokenizes every term in it. Long
# documents add cost without adding signal, so the query text is capped.
_QUERY_CHARS = 4000

# Hard cap on proposals persisted per arriving document, so one broadly-worded file
# cannot flood the triage queue.
_MAX_PROPOSALS = 5

_CONTAINED_IN = "contained_in"

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Candidate:
    """A scored match awaiting persistence."""

    statement_uri: str
    score: float
    reason: str


def _related_uris(evidence_uri: str, graph: GraphReads) -> dict[str, tuple[float, str]]:
    """Entity uris structurally near ``evidence_uri`` → (bonus, why).

    Keeps the strongest bonus per uri when an entity is reachable more than one way
    (a parent that is also linked stays scored as a parent).
    """
    related: dict[str, tuple[float, str]] = {}

    def offer(uri: str | None, bonus: float, why: str) -> None:
        if not uri or uri == evidence_uri:
            return
        current = related.get(uri)
        if current is None or bonus > current[0]:
            related[uri] = (bonus, why)

    for edge in graph.outgoing(evidence_uri):
        if edge.edge_type == _CONTAINED_IN:
            offer(edge.target_uri, _PARENT_BONUS, "on the document's parent")
        else:
            offer(edge.target_uri, _OUTGOING_BONUS, "on an entity the document links to")
    for edge in graph.backlinks(evidence_uri):
        offer(edge.source_uri, _INCOMING_BONUS, "on an entity that links to the document")
    return related


def _graph_candidates(evidence_uri: str, opens: list[OpenStatement], graph: GraphReads) -> dict[str, Candidate]:
    """Open statements whose subject is structurally near the arriving document."""
    related = _related_uris(evidence_uri, graph)
    found: dict[str, Candidate] = {}
    for stmt in opens:
        hit = related.get(stmt.subject_uri)
        if hit is None:
            continue
        bonus, why = hit
        found[stmt.uri] = Candidate(statement_uri=stmt.uri, score=_GRAPH_BASE + bonus, reason=f"graph: {why}")
    return found


def _search_candidates(
    evidence_uri: str,
    opens: list[OpenStatement],
    search: SearchStore,
    *,
    skip: set[str],
) -> dict[str, Candidate]:
    """Open statements whose content lexically matches the arriving document's text.

    ONE query, with the document's text, restricted to statement chunks — not one
    query per open statement. The old direction cost O(open statements) queries per
    document, and the backstop runs this for every document, so a sweep was
    O(documents x statements): measured at 614 ms per query over a real vault, one
    sweep never finished and `serve` held two cores indefinitely (2026-09-12).
    Statements have been indexed as their own chunks since the 2026-07-14 frontmatter
    change, which is what makes the inversion possible; the type filter keeps the
    statement rows from being crowded out of the top hits by body chunks.

    ``skip`` holds statements the graph pass already claimed, so the stronger reason
    wins without reconsidering them.
    """
    open_uris = {s.uri for s in opens if s.uri not in skip and s.content.strip()}
    if not open_uris:
        return {}
    query = search.text_for(evidence_uri).strip()
    if not query:
        return {}
    try:
        rows = search.lex(query[:_QUERY_CHARS], _LEX_ROWS, type_=STATEMENT_TYPE)
    except Exception:
        log.exception("evidence candidate search failed for %s", evidence_uri)
        return {}
    found: dict[str, Candidate] = {}
    for cid, score in rows:
        chunk = search.chunk(cid)
        uri = chunk.get("node_uri") if chunk else None
        if uri in open_uris and uri not in found:
            found[uri] = Candidate(
                statement_uri=uri,
                score=float(score),
                reason="search: the document's text matches this statement",
            )
    return found


def match_evidence(
    *,
    evidence_uri: str,
    graph: GraphReads,
    proposals: EvidenceProposalStore,
    search: SearchStore | None = None,
    now_iso: str,
) -> list[Candidate]:
    """Find, rank, cap and persist proposals for one arriving document.

    Returns the candidates actually persisted (already-proposed and already-dismissed
    pairs are filtered before the cap, so a repeat sweep neither churns nor resurrects).
    ``search`` may be ``None`` — the graph pass alone is still meaningful, which is why
    it is the one that needs no text.
    """
    opens = proposals.open_statements()
    if not opens:
        return []

    already = proposals.proposed_evidence_for(evidence_uri)
    opens = [s for s in opens if s.uri not in already and s.subject_uri != evidence_uri]
    if not opens:
        return []

    candidates = _graph_candidates(evidence_uri, opens, graph)
    if search is not None:
        candidates.update(_search_candidates(evidence_uri, opens, search, skip=set(candidates)))

    ranked = sorted(candidates.values(), key=lambda c: (-c.score, c.statement_uri))[:_MAX_PROPOSALS]
    for cand in ranked:
        proposals.propose(
            statement_uri=cand.statement_uri,
            evidence_uri=evidence_uri,
            score=cand.score,
            reason=cand.reason,
            created_at=now_iso,
        )
    return ranked


__all__ = ["Candidate", "match_evidence"]
