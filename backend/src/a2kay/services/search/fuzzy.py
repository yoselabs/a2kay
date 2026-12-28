from __future__ import annotations

from collections.abc import Hashable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from a2kay.services.search.settings import SETTINGS
from a2kay.services.search.stages import stage

if TYPE_CHECKING:
    from collections.abc import Collection, Sequence

    from a2kay.core.sensitivity import Visibility
    from a2kay.services.search.index import SearchStore


RRF_K = 60
POOL = 200


@dataclass(frozen=True)
class Related:
    """One entity (or non-entity file) the tier ranks, and its best chunks, best first."""

    key: str
    cids: tuple[int, ...]
    score: float
    weak: bool = False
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
    for cid, score in fused:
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
    return weight / (RRF_K + rank + 1)


def rrf[K: Hashable](legs: Sequence[tuple[Sequence[K], float]]) -> list[tuple[K, float]]:
    fused: dict[K, float] = {}
    for ranking, weight in legs:
        for rank_, key in enumerate(ranking):
            fused[key] = fused.get(key, 0.0) + rrf_score(rank_, weight)
    return sorted(fused.items(), key=lambda x: -x[1])


def rerank_warming() -> bool:
    if SETTINGS.rerank is None:
        return False
    from a2kay.services.search import rerank as model_  # noqa: PLC0415

    return any(model_.warming(m) for m in (SETTINGS.rerank, SETTINGS.rerank_first) if m is not None)


def rerank(store: SearchStore, question: str, found: list[Related], answers: Sequence[str] = ()) -> list[Related]:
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
        ordered = tuple(sorted(r.cids, key=lambda c: -scores[c]))
        best = scores[ordered[0]] + (SETTINGS.graph_boost if r.key in answered else 0.0)
        floor = SETTINGS.related_floor
        weak = floor is not None and best < floor and r.key not in answered
        ranked.append((best, position, Related(r.key, ordered, best, weak, scored=True)))
    ranked.sort(key=lambda x: (-x[0], x[1]))
    return [r for _, _, r in ranked] + tail


def _read(store: SearchStore, question: str, entities: Sequence[Related], model: str) -> dict[int, float]:
    from a2kay.services.search import rerank as model_  # noqa: PLC0415

    cids = [cid for r in entities for cid in r.cids]
    with stage("rerank2" if model == SETTINGS.rerank else "rerank1", len(cids)):
        headers = store.headers(cids)
        bodies = {cid: (row["body"] if (row := store.chunk(cid)) is not None else "") for cid in cids}
        passages = [f"{headers.get(cid, '')}\n{bodies[cid]}".strip() for cid in cids]
        return dict(zip(cids, model_.score(question, passages, model), strict=True))


def _first_stage(
    store: SearchStore, question: str, head: list[Related], answered: set[str], first: str
) -> tuple[list[Related], list[Related]]:
    scores = _read(store, question, head, first)
    best = [max(scores[c] for c in r.cids) + (SETTINGS.graph_boost if r.key in answered else 0.0) for r in head]
    by_stage = sorted(range(len(head)), key=lambda i: (-best[i], i))
    stage_rank = {i: n for n, i in enumerate(by_stage)}
    mixed = sorted(range(len(head)), key=lambda i: (-(rrf_score(i) + rrf_score(stage_rank[i])), i))
    keep = SETTINGS.rerank_keep
    return [head[i] for i in mixed[:keep]], [head[i] for i in mixed[keep:]]
