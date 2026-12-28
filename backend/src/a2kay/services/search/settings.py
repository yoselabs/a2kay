from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Settings:
    """The tier's tuning, as the retrieval ladder chose it (find-fuzzy-tier design.md).

    One instance (:data:`SETTINGS`); the retrieval eval sets fields per run to compare.
    """

    fill: bool = True
    ctx_prefix: bool = True
    rerank: str | None = "bge-reranker-v2-m3"
    rerank_depth: int = 30
    passages: int = 1
    rerank_first: str | None = "mmarco-mminilm"
    rerank_keep: int = 12
    graph: float = 1.0
    graph_boost: float = 0.5
    first_weight: float = 2.0
    related_floor: float | None = 0.01


SETTINGS = Settings()
