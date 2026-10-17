"""Near matches for a create of a kind that declares ``novelty`` (ADR 0055).

The write has already landed when this runs: the server never merges, never chooses an update
over a create, and never refuses on similarity. What it adds is the net under the rule the agent
was given ("``query`` the title first"): the entities of the kind that share the new one's speaker,
an ``about`` target or its parent (a union, since most observations carry only one of the three),
ranked by how much their titles say the same words (the name tier, always) and by the search index
(the text tier, when it is built). A candidate with the same speaker whose title overlaps at least
:data:`~a2kay.services.content_checks.NEAR_DUPLICATE` also earns a ``near_duplicate`` warning, the
same rule the doctor lists; a cold index earns ``novelty_unchecked``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.services.content_checks import NEAR_DUPLICATE, near_duplicate_reason, title_overlap
from a2kay.services.graph_store import CONTAINED_IN, anchor_of
from a2kay.wire.models import Candidate

if TYPE_CHECKING:
    from a2kay.core.entity import Entity
    from a2kay.core.schema import EntityType, NoveltySpec
    from a2kay.core.sensitivity import Visibility
    from a2kay.services.graph_store import GraphReads
    from a2kay.services.retrieval import Retrieval
    from a2kay.wire.models import SearchMatch

#: How many candidates a create returns, best first.
MAX_CANDIDATES = 5
#: How many text hits the text tier reads before it keeps the ones in the pool.
_TEXT_HITS = 20
_ABOUT = "about"
_UNCHECKED = (
    "novelty_unchecked: the search index is not built yet, so near matches were sought by title words only; "
    "`find` the title before trusting there is none"
)
_PARENT = "parent"


def rank(title: str | None, pool: dict[str, tuple[str | None, set[str]]], text: dict[str, float]) -> list[tuple[str, float, SearchMatch]]:
    """``(uri, score, match)`` for each pool member worth showing, best first: the better of the
    title-word overlap (``name``) and the text tier's score scaled to the best hit (``text``).
    ``pool`` maps a uri to its title and what it shares; a member that matches neither way is left out."""
    ranked: list[tuple[str, float, SearchMatch]] = []
    for uri, (other, _shares) in pool.items():
        name, found = title_overlap(title, other), text.get(uri, 0.0)
        score = max(name, found)
        if score > 0:
            ranked.append((uri, round(score, 2), "name" if name >= found else "text"))
    ranked.sort(key=lambda row: (-row[1], row[0]))
    return ranked[:MAX_CANDIDATES]


def candidates(
    entity: Entity, schema: EntityType, graph: GraphReads, retrieval: Retrieval | None, *, visibility: Visibility
) -> tuple[list[Candidate], list[str]]:
    """The candidates a create of ``entity`` returns, and the warnings they earn."""
    novelty: NoveltySpec | None = schema.novelty
    if novelty is None:
        return [], []
    mine = str(entity.ref)
    out_edges = graph.outgoing(mine)
    shares: dict[str, set[str]] = {}

    def gather(uris: set[str], why: str) -> None:
        for uri in uris:
            shares.setdefault(uri, set()).add(why)

    speakers = {e.target_uri for e in out_edges if e.edge_type == novelty.speaker and e.target_uri}
    abouts = {e.target_uri for e in out_edges if e.edge_type == _ABOUT and e.target_uri}
    for target in sorted(speakers):
        gather(graph.match_uris(type_=entity.type, backlinks_of=target, edge_type=novelty.speaker, visibility=visibility), novelty.speaker)
    for target in sorted(abouts):
        gather(graph.match_uris(type_=entity.type, backlinks_of=target, edge_type=_ABOUT, visibility=visibility), _ABOUT)
    parent = next((e.target_uri for e in out_edges if e.edge_type == CONTAINED_IN and e.target_uri), None)
    if parent is not None:
        gather(graph.match_uris(type_=entity.type, parent_uri=parent, transitive=False, visibility=visibility), _PARENT)
    shares.pop(mine, None)
    warm = retrieval is not None and retrieval.text_ready()
    notes = [] if warm else [_UNCHECKED]
    if not shares:
        return [], notes
    nodes = {n.uri: n for n in graph.nodes_at_uris(sorted(shares), visibility=visibility)}
    pool = {uri: (node.title, shares[uri]) for uri, node in nodes.items()}
    text: dict[str, float] = {}
    if warm and retrieval is not None and entity.title:
        found = retrieval.search(entity.title, _TEXT_HITS, kinds=[entity.type], mode="lex", visibility=visibility).hits
        top = max((h.score for h in found), default=0.0)
        text = {h.node_uri: h.score / top for h in found if h.node_uri in pool and top > 0}
    ranked = rank(entity.title, pool, text)
    time_field = schema.time_fields[0] if schema.time_fields else None
    values = graph.field_values([u for u, _, _ in ranked], [time_field] if time_field else [], [novelty.speaker])
    linked = {e.target_uri for e in out_edges if e.target_uri}
    out: list[Candidate] = []
    for uri, score, match in ranked:
        node = nodes[uri]
        held = values.get(uri, {})
        date = (held.get(time_field) or [None])[0] if time_field else None
        out.append(
            Candidate(
                ref=node.anchor,
                title=node.title,
                date=date[:10] if date else None,
                attributed_to=[anchor_of(v) for v in held.get(novelty.speaker, [])],
                score=score,
                match=match,
                shares=sorted(shares[uri]),
            )
        )
        if novelty.speaker in shares[uri] and uri not in linked and title_overlap(entity.title, node.title) >= NEAR_DUPLICATE:
            notes.append(f"near_duplicate: {near_duplicate_reason(node.anchor, novelty)}")
    return out, notes


__all__ = ["MAX_CANDIDATES", "candidates", "rank"]
