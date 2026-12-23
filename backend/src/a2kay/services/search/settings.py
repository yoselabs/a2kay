"""The related tier's tuning, read by the ranking (``fuzzy``) and by the index it embeds (``index.vectors``)."""

from __future__ import annotations

from dataclasses import dataclass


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
