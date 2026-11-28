"""The related tier of ``find(text=…)``: what answers when words alone do not (find-fuzzy-tier).

The name and text tiers are exact — a name, or every word somewhere in the entity — and
counted. This tier is not: it ranks entities only *similar* to the text, and is never
counted. Its pipeline:

1. **candidates** — per phrasing, an any-word BM25 leg and a cosine leg over chunks,
   fused by Reciprocal Rank Fusion; a caller's extra phrasings are more legs of the
   same fusion (the first phrasing weighs most);
2. **graph** — entities a ranked list from the graph adds (the caller's graph leg:
   linked names and their neighbours), fused as one more leg;
3. **rerank** — cross-encoders read the question with the best passage of the top entities
   and order them by how well they answer it: a small one over all of them, then the main one
   over the best few.

What comes back is an ordered list of entities, each with its best chunks: the rows'
order, and the passages a row shows. Steps 1-2 are :func:`candidates` (index reads, on
the caller's thread); step 3 is :func:`rerank`, whose model call alone runs in a worker
thread — a cross-encoder takes 0.3-1 s, and on the event loop it stalled every verb.
"""

from __future__ import annotations

from collections.abc import Hashable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from a2kay.services.search.stages import stage

if TYPE_CHECKING:
    from collections.abc import Collection, Sequence

    from a2kay.core.sensitivity import Visibility
    from a2kay.services.search.index import SearchStore


#: Reciprocal rank fusion's constant: a leg's rank r adds ``weight / (RRF_K + r + 1)``.
RRF_K = 60
#: Candidate chunks per leg. The cosine leg is a full scan anyway.
POOL = 200


@dataclass
class Settings:
    """The tier's tuning, as the retrieval ladder chose it (find-fuzzy-tier design.md).

    One instance (:data:`SETTINGS`); the retrieval eval sets fields per run to compare.
    """

    #: The related tier fills the page after the name and text rows, not only when they are empty.
    fill: bool = True
    #: Embed each chunk under its context header (kind · title · parent title · headings):
    #: what a chunk is part of, which its own text rarely says (find-fuzzy-tier D6).
    ctx_prefix: bool = True
    #: The reranker (a key of ``rerank.MODELS``); ``None`` keeps the fused order.
    rerank: str | None = "bge-reranker-v2-m3"
    #: Entities the reranker reads, from the top of the fused order.
    rerank_depth: int = 30
    #: Passages per entity the reranker reads (and a row shows).
    passages: int = 1
    #: A cheap first-stage reranker (a key of ``rerank.MODELS``) over all ``rerank_depth`` entities;
    #: only the ``rerank_keep`` best of them (fused position and first-stage rank, equally weighted)
    #: go to the main reranker. ``None`` sends every entity to the main reranker.
    rerank_first: str | None = "mmarco-mminilm"
    rerank_keep: int = 12
    #: Weight of the graph leg in the fusion; 0 turns it off.
    graph: float = 1.0
    #: What the graph's answers gain after the rerank, all alike. The reranker reads text,
    #: and the text of "a decision in a project Robin owns" never says Robin; without this
    #: it demotes exactly what the graph found.
    graph_boost: float = 0.5
    #: Weight of the first phrasing's legs against each extra phrasing's (1.0 each).
    first_weight: float = 2.0
    #: The main reranker's P(relevant) under which a ``related`` row is left out. A conservative
    #: provisional value: ``python -m evals.retrieval --floor`` measures true against noise rows on the
    #: real models and prints the value to set (a2kay-ba8o.60). ``None`` keeps every row.
    related_floor: float | None = 0.01


SETTINGS = Settings()


@dataclass(frozen=True)
class Related:
    """One entity (or non-entity file) the tier ranks, and its best chunks, best first."""

    key: str
    cids: tuple[int, ...]
    score: float
    #: The main reranker read it and rated it under :attr:`Settings.related_floor` (a graph answer never is).
    weak: bool = False
    #: ``score`` is the main reranker's rating (the head it read), not a fused score.
    scored: bool = False


def candidates(
    store: SearchStore,
    texts: Sequence[str],
    vectors: Sequence[list[float] | None],
    *,
    graph: Sequence[str] = (),
    extra: Sequence[tuple[list[int], float]] = (),
    n: int,
    visibility: Visibility,
    within: Collection[str] | None = None,
) -> list[Related]:
    """Up to ``n`` keys similar to ``texts`` (the first is the question), in fused order.

    ``vectors`` holds each text embedded (``None`` where it is not). ``graph`` is the
    graph leg: keys already ranked by the caller, best first. ``extra`` are more ranked
    chunk legs with their weights (a question's every-word legs). ``within`` is the keys the
    caller's filters admit: each leg ranks inside them, so a narrow filter is not left
    with nothing of a pool the whole vault filled.
    """
    first = SETTINGS.first_weight if len(texts) > 1 else 1.0
    legs: list[tuple[list[int], float]] = []
    for i, (text, vector) in enumerate(zip(texts, vectors, strict=True)):
        weight = first if i == 0 else 1.0
        with stage("fts"):
            legs.append(([cid for cid, _ in store.lex(text, POOL, visibility=visibility, within=within)], weight))
        if vector is not None:
            with stage("vector"):
                legs.append(([cid for cid, _ in store.vec(vector, POOL, visibility=visibility, within=within)], weight))
    if graph and SETTINGS.graph > 0:
        with stage("vector"):
            best = store.best_by_key(vectors[0], [k for k in graph if within is None or k in within], visibility=visibility)
        legs.append(([best[k] for k in graph if k in best], SETTINGS.graph))
    legs += [(list(ranking), weight) for ranking, weight in extra]
    with stage("fuse"):
        fused = rrf(legs)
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
    return [Related(k, tuple(c), scores[k]) for k, c in grouped.items()]


def rrf_score(rank: int, weight: float = 1.0) -> float:
    """What a leg's ``rank`` (0-based) adds to a fused score: ``weight / (RRF_K + rank + 1)``."""
    return weight / (RRF_K + rank + 1)


def rrf[K: Hashable](legs: Sequence[tuple[Sequence[K], float]]) -> list[tuple[K, float]]:
    """Reciprocal rank fusion of ranked legs, each with its weight, best first.

    The one fusion: chunk ids for the retrieval legs, entity keys for the text tier. An
    unweighted fusion passes 1.0 for every leg. Ties keep the order a key was first seen
    in, leg by leg.
    """
    fused: dict[K, float] = {}
    for ranking, weight in legs:
        for rank_, key in enumerate(ranking):
            fused[key] = fused.get(key, 0.0) + rrf_score(rank_, weight)
    return sorted(fused.items(), key=lambda x: -x[1])  # stable: ties keep leg order


def rerank_warming() -> bool:
    """Whether a ``find`` keeps the fused order because a rerank model is still loading in serve's warm-up."""
    if SETTINGS.rerank is None:
        return False
    from a2kay.services.search import rerank as model_  # noqa: PLC0415 — pulls the model stack only when on

    return any(model_.warming(m) for m in (SETTINGS.rerank, SETTINGS.rerank_first) if m is not None)


def rerank(store: SearchStore, question: str, found: list[Related], answers: Sequence[str] = ()) -> list[Related]:
    """The top :attr:`Settings.rerank_depth` entities reordered by the reranker; the rest after.

    ``answers`` are the keys the graph leg holds to be what was asked for, which the
    reranker cannot see. Synchronous: the caller runs it in a worker thread
    (a2kay-6x01.48), so the passages are read and scored off the loop.
    With the reranker off, either model still loading in serve's warm-up
    (reranker-warmup: the fused order now beats a wait of tens of seconds), or nothing found:
    ``found`` as it is.

    Two stages (a2kay-6x01.34): the main model costs ~170 ms a pair on the CPU this ships on,
    so a small first-stage model reads every candidate and only the best
    :attr:`Settings.rerank_keep` go to the main one; the cut ones follow in the first stage's
    order, ahead of the entities past the depth.
    """
    if SETTINGS.rerank is None or not found or rerank_warming():
        return found

    head, tail = found[: SETTINGS.rerank_depth], found[SETTINGS.rerank_depth :]
    answered = set(answers) if SETTINGS.graph > 0 else set()
    first = SETTINGS.rerank_first
    if first is not None and len(head) > SETTINGS.rerank_keep:
        head, cut = _first_stage(store, question, head, answered, first)
        tail = cut + tail
    scores = _read(store, question, head, SETTINGS.rerank)
    ranked: list[tuple[float, int, Related]] = []
    for position, r in enumerate(head):
        # A row shows its passages in the reranker's order, best first.
        ordered = tuple(sorted(r.cids, key=lambda c: -scores[c]))
        best = scores[ordered[0]] + (SETTINGS.graph_boost if r.key in answered else 0.0)
        floor = SETTINGS.related_floor
        weak = floor is not None and best < floor and r.key not in answered
        ranked.append((best, position, Related(r.key, ordered, best, weak, scored=True)))
    ranked.sort(key=lambda x: (-x[0], x[1]))
    return [r for _, _, r in ranked] + tail


def _read(store: SearchStore, question: str, entities: Sequence[Related], model: str) -> dict[int, float]:
    """Each candidate passage of ``entities`` scored against ``question`` by ``model``, by chunk id."""
    from a2kay.services.search import rerank as model_  # noqa: PLC0415 — pulls the model stack only when on

    cids = [cid for r in entities for cid in r.cids]
    # The first stage and the main one are two stages of a find's timing line (stages.py).
    with stage("rerank2" if model == SETTINGS.rerank else "rerank1", len(cids)):
        headers = store.headers(cids)
        bodies = {cid: (row["body"] if (row := store.chunk(cid)) is not None else "") for cid in cids}
        passages = [f"{headers.get(cid, '')}\n{bodies[cid]}".strip() for cid in cids]
        return dict(zip(cids, model_.score(question, passages, model), strict=True))


def _first_stage(
    store: SearchStore, question: str, head: list[Related], answered: set[str], first: str
) -> tuple[list[Related], list[Related]]:
    """``head`` split into the :attr:`Settings.rerank_keep` entities worth the main reranker's time, and the rest.

    Entities are ranked by RRF of their fused position and the first stage's score (the graph's
    answers gain the same boost as after the main rerank). Both lists come back best first.
    """
    scores = _read(store, question, head, first)
    best = [max(scores[c] for c in r.cids) + (SETTINGS.graph_boost if r.key in answered else 0.0) for r in head]
    by_stage = sorted(range(len(head)), key=lambda i: (-best[i], i))
    stage_rank = {i: n for n, i in enumerate(by_stage)}
    mixed = sorted(range(len(head)), key=lambda i: (-(rrf_score(i) + rrf_score(stage_rank[i])), i))
    keep = SETTINGS.rerank_keep
    return [head[i] for i in mixed[:keep]], [head[i] for i in mixed[keep:]]
