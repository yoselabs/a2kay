from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from a2kay.services.graph.store import MENTION

if TYPE_CHECKING:
    from collections.abc import Collection

    from a2kay.core.sensitivity import Visibility
    from a2kay.services.graph.store import Edge, GraphReads, Node

_WORD = re.compile(r"[^\W_][\w\-]*", re.UNICODE)
_POSSESSIVE = re.compile("(?:'|\u2019)s\\b", re.IGNORECASE)
_SPAN = 3
_PREFIX_MIN = 3
_ALPHA = 0.5
_EDGE_WEIGHT = {MENTION: 0.5}
LIMIT = 40


@dataclass(frozen=True)
class GraphLeg:
    """What the graph says about a question: entities tied to it, best first, and of those
    the ones of the kind it asks for — its answers, when it names a kind and an entity.
    """

    ranked: list[str] = field(default_factory=list)
    answers: list[str] = field(default_factory=list)


def rank(graph: GraphReads, question: str, kinds: Collection[str], *, unsearched: Collection[str] = (), visibility: Visibility) -> GraphLeg:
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
    spelled = {form: k for k in kinds for form in (k, f"{k}s", f"{k[:-1]}ies" if k.endswith("y") else k)}
    words: list[str] = _WORD.findall(question)
    return next((spelled[w.lower()] for w in words if w.lower() in spelled), None)
