from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from a2kay.services.content_checks import NEAR_DUPLICATE, near_duplicate_reason, title_overlap
from a2kay.services.graph.store import CONTAINED_IN, anchor_of
from a2kay.wire.models import Candidate, Nearest

if TYPE_CHECKING:
    from a2kay.core.entity import Entity
    from a2kay.core.schema import EntityType, NoveltySpec
    from a2kay.core.sensitivity import Visibility
    from a2kay.services.graph.store import GraphReads
    from a2kay.services.search.retrieval import Retrieval
    from a2kay.wire.models import SearchMatch

MAX_CANDIDATES = 5
_TEXT_HITS = 20
_ABOUT = "about"
_UNCHECKED = "novelty_unchecked: search index not built; matched by title words only, `find` before trusting none"
_PARENT = "parent"


@dataclass(frozen=True)
class NearMatches:
    """What a create says about its near matches: ``full`` the ones that earn the agent's attention (the
    same speaker, titles overlapping at least :data:`NEAR_DUPLICATE`), else ``nearest`` and the ``count``
    of those found: a weak match is worth a number and its best, not five rows (a2kay-wl94.3).
    """

    full: list[Candidate] = field(default_factory=list)
    nearest: Nearest | None = None
    count: int = 0
    notes: list[str] = field(default_factory=list)


def rank(title: str | None, pool: dict[str, tuple[str | None, set[str]]], text: dict[str, float]) -> list[tuple[str, float, SearchMatch]]:
    ranked: list[tuple[str, float, SearchMatch]] = []
    for uri, (other, _shares) in pool.items():
        name, found = title_overlap(title, other), text.get(uri, 0.0)
        score = max(name, found)
        if score > 0:
            ranked.append((uri, round(score, 2), "name" if name >= found else "text"))
    ranked.sort(key=lambda row: (-row[1], row[0]))
    return ranked[:MAX_CANDIDATES]


def _report(strong: list[Candidate], found: list[Candidate], notes: list[str]) -> NearMatches:
    if strong:
        return NearMatches(full=strong, notes=notes)
    nearest = Nearest(ref=found[0].ref, title=found[0].title, score=found[0].score) if found else None
    return NearMatches(nearest=nearest, count=len(found), notes=notes)


def _sharing(
    entity: Entity, novelty: NoveltySpec, graph: GraphReads, *, visibility: Visibility, skip: frozenset[str]
) -> dict[str, set[str]]:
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
    for uri in [u for u in shares if u == mine or anchor_of(u) in skip]:
        del shares[uri]
    return shares


def candidates(
    entity: Entity,
    schema: EntityType,
    graph: GraphReads,
    retrieval: Retrieval | None,
    *,
    visibility: Visibility,
    skip: frozenset[str] = frozenset(),
) -> NearMatches:
    novelty: NoveltySpec | None = schema.novelty
    if novelty is None:
        return NearMatches()
    mine = str(entity.ref)
    out_edges = graph.outgoing(mine)
    shares = _sharing(entity, novelty, graph, visibility=visibility, skip=skip)
    warm = retrieval is not None and retrieval.text_ready()
    notes = [] if warm else [_UNCHECKED]
    if not shares:
        return NearMatches(notes=notes)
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
    strong: list[Candidate] = []
    for uri, score, match in ranked:
        node = nodes[uri]
        held = values.get(uri, {})
        date = (held.get(time_field) or [None])[0] if time_field else None
        candidate = Candidate(
            ref=node.anchor,
            title=node.title,
            date=date[:10] if date else None,
            attributed_to=[anchor_of(v) for v in held.get(novelty.speaker, [])],
            score=score,
            match=match,
            shares=sorted(shares[uri]),
        )
        out.append(candidate)
        if novelty.speaker in shares[uri] and title_overlap(entity.title, node.title) >= NEAR_DUPLICATE:
            strong.append(candidate)
            if uri not in linked:
                notes.append(f"near_duplicate: {near_duplicate_reason(node.anchor, novelty)}")
    return _report(strong, out, notes)


__all__ = ["MAX_CANDIDATES", "NearMatches", "candidates", "rank"]
