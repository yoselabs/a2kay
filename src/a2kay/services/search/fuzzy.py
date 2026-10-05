"""The related tier of ``find(text=…)``: what answers when words alone do not (find-fuzzy-tier).

The name and text tiers are exact — a name, or every word somewhere in the entity — and
counted. This tier is not: it ranks entities only *similar* to the text, and is never
counted. Its pipeline:

1. **candidates** — per phrasing, an any-word BM25 leg and a cosine leg over chunks,
   fused by Reciprocal Rank Fusion; a caller's extra phrasings are more legs of the
   same fusion (the first phrasing weighs most);
2. **graph** — entities a ranked list from the graph adds (the caller's graph leg:
   linked names and their neighbours), fused as one more leg;
3. **rerank** — a cross-encoder reads the question with the best passages of the top
   entities and orders them by how well they answer it.

What comes back is an ordered list of entities, each with its best chunks: the rows'
order, and the passages a row shows.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from collections.abc import Sequence

    from a2kay.services.search.index import SearchStore

_RRF_K = 60
#: Candidate chunks per leg. The cosine leg is a full scan anyway.
POOL = 200


@dataclass
class Settings:
    """The tier's knobs. One instance (:data:`SETTINGS`); the retrieval eval sets it per run."""

    #: The related tier fills the page after the name and text rows, not only when they are empty.
    fill: bool = False
    #: Embed each chunk under its context header (kind · title · parent title · headings).
    ctx_prefix: bool = False
    #: The reranker (a key of ``rerank.MODELS``); ``None`` keeps the fused order.
    rerank: str | None = None
    #: Entities the reranker reads, from the top of the fused order.
    rerank_depth: int = 30
    #: Passages per entity the reranker reads (and a row may show).
    passages: int = 2
    #: ``pure`` orders by the reranker alone; ``position`` blends it with the fused rank (qmd).
    blend: Literal["pure", "position"] = "pure"
    #: Weight of the graph leg in the fusion; 0 turns it off.
    graph: float = 0.0
    #: What the graph leg adds to a reranked answer's score: ``boost / (1 + rank / 5)``.
    #: The reranker reads text, and the text of "a decision in a project Robin owns" never
    #: says Robin; without this it demotes exactly what the graph found.
    graph_boost: float = 0.0
    #: How fast the boost decays down the graph's order of answers; 0 boosts every answer alike.
    graph_decay: float = 0.2
    #: Weight of the first phrasing's legs against each extra phrasing's (1.0 each).
    first_weight: float = 2.0
    extra: dict[str, object] = field(default_factory=dict)


SETTINGS = Settings()


@dataclass(frozen=True)
class Related:
    """One entity (or non-entity file) the tier ranks, and its best chunks, best first."""

    key: str
    cids: tuple[int, ...]
    score: float


def rank(
    store: SearchStore,
    texts: Sequence[str],
    vectors: Sequence[list[float] | None],
    *,
    graph: Sequence[str] = (),
    answers: Sequence[str] = (),
    n: int,
) -> list[Related]:
    """Up to ``n`` keys similar to ``texts`` (the first is the question), best first.

    ``vectors`` holds each text embedded (``None`` where it is not). ``graph`` is the
    graph leg: keys already ranked by the caller, best first; ``answers`` are those of
    them the graph holds to be what was asked for, which the reranker cannot see.
    """
    first = SETTINGS.first_weight if len(texts) > 1 else 1.0
    legs: list[tuple[list[int], float]] = []
    for i, (text, vector) in enumerate(zip(texts, vectors, strict=True)):
        weight = first if i == 0 else 1.0
        legs.append(([cid for cid, _ in store.lex(text, POOL)], weight))
        if vector is not None:
            legs.append(([cid for cid, _ in store.vec(vector, POOL)], weight))
    if graph and SETTINGS.graph > 0:
        best = store.best_by_key(vectors[0], graph)
        legs.append(([best[k] for k in graph if k in best], SETTINGS.graph))
    fused = _rrf(legs)
    keys = store.keys_of([cid for cid, _ in fused])
    grouped: dict[str, list[int]] = {}
    scores: dict[str, float] = {}
    for cid, score in fused:  # best-first: the first chunk seen per key is its best
        key = keys.get(cid)
        if key is None:
            continue
        if key not in grouped:
            if len(grouped) >= n:
                continue
            grouped[key] = []
            scores[key] = score
        if len(grouped[key]) < SETTINGS.passages:
            grouped[key].append(cid)
    out = [Related(k, tuple(c), scores[k]) for k, c in grouped.items()]
    if SETTINGS.rerank is not None and out:
        out = _rerank(store, texts[0], out, answers)
    return out


def _rrf(legs: Sequence[tuple[list[int], float]]) -> list[tuple[int, float]]:
    fused: dict[int, float] = {}
    for ranking, weight in legs:
        for rank_, cid in enumerate(ranking):
            fused[cid] = fused.get(cid, 0.0) + weight / (_RRF_K + rank_ + 1)
    return sorted(fused.items(), key=lambda x: -x[1])  # stable: ties keep leg order


def _rerank(store: SearchStore, question: str, found: list[Related], answers: Sequence[str]) -> list[Related]:
    """The top :attr:`Settings.rerank_depth` entities reordered by the reranker; the rest after."""
    from a2kay.services.search import rerank  # noqa: PLC0415 — pulls the model stack only when on

    head, tail = found[: SETTINGS.rerank_depth], found[SETTINGS.rerank_depth :]
    cids = [cid for r in head for cid in r.cids]
    headers = store.headers(cids)
    bodies = {cid: (row["body"] if (row := store.chunk(cid)) is not None else "") for cid in cids}
    passages = [f"{headers.get(cid, '')}\n{bodies[cid]}".strip() for cid in cids]
    model = SETTINGS.rerank or rerank.DEFAULT
    scores = dict(zip(cids, rerank.score(question, passages, model), strict=True))
    by_graph = {k: i for i, k in enumerate(answers)} if SETTINGS.graph > 0 else {}
    ranked: list[tuple[float, int, Related]] = []
    for position, r in enumerate(head):
        # A row shows its passages in the reranker's order, best first.
        ordered = tuple(sorted(r.cids, key=lambda c: -scores[c]))
        best = scores[ordered[0]]
        if SETTINGS.blend == "position":
            w = 0.75 if position < 3 else 0.60 if position < 10 else 0.40
            best = w * (1.0 / (position + 1)) + (1 - w) * best
        if r.key in by_graph:
            best += SETTINGS.graph_boost / (1 + by_graph[r.key] * SETTINGS.graph_decay)
        ranked.append((best, position, Related(r.key, ordered, best)))
    ranked.sort(key=lambda x: (-x[0], x[1]))
    return [r for _, _, r in ranked] + tail
