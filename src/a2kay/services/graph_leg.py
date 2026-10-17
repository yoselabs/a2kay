"""The graph leg of ``find``'s related tier: entities a question names, and their neighbourhood.

"Decisions in projects Robin owns" shares no word with the decisions it asks for; what
connects them is the graph — Robin, the projects that name him, the decisions inside
those projects. This leg ranks entities by that walk:

1. **link** — every 1-3 word span of the question (a possessive ``'s`` dropped) that is
   exactly an entity's name (ref, id, title, alias), or a capitalised word that starts
   one (``Robin`` → *Robin Vale*), is a seed;
2. **walk** — a two-hop spread from the seeds over every edge, both directions, each hop
   passing on half of what it got, split over the node's edges (personalized PageRank,
   truncated at two steps);
3. **kind** — when the question names a kind (``decisions``, ``assessments``, ``calls``), nodes
   of the first kind it names are the answer and come first ("assessments in Lev's projects"
   asks for assessments); the seeds and the path to them follow.

No model, no text index: the graph store only.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from a2kay.services.graph_store import MENTION

if TYPE_CHECKING:
    from collections.abc import Collection

    from a2kay.core.sensitivity import Visibility
    from a2kay.services.graph_store import Edge, GraphReads, Node

_WORD = re.compile(r"[^\W_][\w\-]*", re.UNICODE)
_POSSESSIVE = re.compile("(?:'|\u2019)s\\b", re.IGNORECASE)
_SPAN = 3
#: Shortest capitalised word that seeds by prefix: "Lev" yes, "It" no.
_PREFIX_MIN = 3
#: Share of a node's mass that crosses one edge per step; the rest stays.
_ALPHA = 0.5
#: An edge's weight by type: a body mention is a weaker tie than a declared field or folder.
_EDGE_WEIGHT = {MENTION: 0.5}
#: Most entities the leg returns.
LIMIT = 40


@dataclass(frozen=True)
class GraphLeg:
    """What the graph says about a question: entities tied to it, best first, and of those
    the ones of the kind it asks for — its answers, when it names a kind and an entity."""

    ranked: list[str] = field(default_factory=list)
    answers: list[str] = field(default_factory=list)


def rank(graph: GraphReads, question: str, kinds: Collection[str], *, unsearched: Collection[str] = (), visibility: Visibility) -> GraphLeg:
    """The entities the graph ties to ``question``; empty when it names nothing.

    Only what ``visibility`` admits seeds, carries mass or ranks: a withheld node is not a
    hop either, or its neighbours would rank by their nearness to it (entity-sensitivity).
    """
    seeds = _link(graph, question, unsearched, visibility)
    if not seeds:
        return GraphLeg()
    mass = _spread(graph, {s.uri: 1.0 / len(seeds) for s in seeds}, visibility)
    wanted = _kind_named(question, kinds)
    types = {n.uri: n.type for n in graph.nodes_at_uris(list(mass), visibility=visibility)}
    ordered = sorted(
        (u for u in mass if types.get(u) is not None and types[u] not in unsearched),
        key=lambda u: (types[u] != wanted if wanted else False, -mass[u], u),
    )[:LIMIT]
    seeded = {s.uri for s in seeds}
    return GraphLeg(ordered, [u for u in ordered if wanted is not None and types[u] == wanted and u not in seeded])


def _link(graph: GraphReads, question: str, unsearched: Collection[str], visibility: Visibility) -> list[Node]:
    words: list[str] = _WORD.findall(_POSSESSIVE.sub("", question))
    found: dict[str, Node] = {}
    for size in range(_SPAN, 0, -1):
        for i in range(len(words) - size + 1):
            span = " ".join(words[i : i + size])
            for node in graph.nodes_named(span, visibility=visibility):
                if node.derived_from is None and node.type not in unsearched:
                    found.setdefault(node.uri, node)
    for word in words:
        if len(word) >= _PREFIX_MIN and word[0].isupper():
            for node in graph.nodes_prefixed(word, visibility=visibility):
                first = (node.title or "").split(maxsplit=1)
                if first and first[0].lower() == word.lower() and node.type not in unsearched:
                    found.setdefault(node.uri, node)
    return list(found.values())


def _spread(graph: GraphReads, seeds: dict[str, float], visibility: Visibility, steps: int = 2) -> dict[str, float]:
    """Mass after ``steps`` of: keep ``1 - alpha``, pass ``alpha`` over the node's edges by weight."""
    mass = dict(seeds)
    frontier = dict(seeds)
    for _ in range(steps):
        nxt: dict[str, float] = {}
        for uri, m in frontier.items():
            ends = [(e.target_uri if e.source_uri == uri else e.source_uri, _EDGE_WEIGHT.get(e.edge_type, 1.0)) for e in _edges(graph, uri)]
            levels = graph.levels([n for n, _ in ends if n is not None])
            edges = [(n, w) for n, w in ends if n is not None and n != uri and visibility.admits(levels.get(n, 0))]
            total = sum(w for _, w in edges)
            for neighbour, w in edges:
                nxt[neighbour] = nxt.get(neighbour, 0.0) + _ALPHA * m * w / total
        for uri, m in nxt.items():
            mass[uri] = mass.get(uri, 0.0) + m
        frontier = nxt
    return mass


def _edges(graph: GraphReads, uri: str) -> list[Edge]:
    return [*graph.outgoing(uri), *graph.backlinks(uri)]


def _kind_named(question: str, kinds: Collection[str]) -> str | None:
    """The first kind ``question`` names as a word, singular or plural."""
    spelled = {form: k for k in kinds for form in (k, f"{k}s", f"{k[:-1]}ies" if k.endswith("y") else k)}
    words: list[str] = _WORD.findall(question)
    return next((spelled[w.lower()] for w in words if w.lower() in spelled), None)
