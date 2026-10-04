"""Hybrid retrieval: lex(BM25) + vec(cosine scan) fused by RRF (ADR 0023).

Reciprocal-Rank Fusion needs no score calibration across the two legs. The spike
showed this surfaces the canonical document as top-1 without a reranker; rerank
and graph-boost are v0.1+ (ADR 0023).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from a2kay.services.search import embed

if TYPE_CHECKING:
    from collections.abc import Collection

    from a2kay.services.search.index import SearchStore
    from a2kay.wire.models import SearchMode

_CANDIDATES = 20
_RRF_K = 60


@dataclass(frozen=True)
class Hit:
    node_uri: str | None
    type: str | None
    file: str
    line: int
    snippet: str
    score: float


def _rrf(*rankings: list[tuple[int, float]], k: int = _RRF_K) -> list[tuple[int, float]]:
    fused: dict[int, float] = {}
    for ranking in rankings:
        for rank, (cid, _) in enumerate(ranking):
            fused[cid] = fused.get(cid, 0.0) + 1.0 / (k + rank + 1)
    return sorted(fused.items(), key=lambda x: -x[1])


def _snippet(body: str, width: int = 200) -> str:
    return " ".join(body.split())[:width]


def search(
    store: SearchStore,
    query: str,
    limit: int = 8,
    *,
    kinds: Collection[str] | None = None,
    mode: SearchMode = "hybrid",
    query_vector: list[float] | None = None,
) -> list[Hit]:
    """Run lex+vec retrieval, RRF-fused, returning the top ``limit`` hits.

    ``kinds`` restricts both legs to chunks of those entity kinds. ``mode="lex"`` skips
    the embedding: a job matching exact names (the evidence matcher) has no use for it
    and should not pay for loading the model. ``query_vector`` is ``query`` already
    embedded — the verb computes it off the event loop — and is ignored in ``lex`` mode.
    """
    legs = [store.lex(query, _CANDIDATES, kinds=kinds)]
    if mode == "hybrid":
        vector = query_vector if query_vector is not None else embed.embed_query(query)
        legs.append(store.vec(vector, _CANDIDATES, kinds=kinds))
    hits: list[Hit] = []
    for cid, score in _rrf(*legs)[:limit]:
        row = store.chunk(cid)
        if row is None:
            continue
        hits.append(
            Hit(
                node_uri=row["node_uri"],
                type=row["type_"],
                file=row["file"],
                line=row["line"],
                snippet=_snippet(row["body"]),
                score=round(score, 6),
            )
        )
    return hits
