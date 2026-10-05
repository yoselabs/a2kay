"""Local embedding for native search — a2kay policy over the `anyembed` package (ADR 0023).

a2kay's choice of model is `bge-m3` (MIT, 1024-d, CLS pooling, one vector space for English
and Russian), picked on the retrieval eval (find-fuzzy-tier design.md). The embedding
mechanism (load, encode, pool, normalize) lives in `anyembed.LocalEmbedder`; a2kay owns two
things here: the model *choice* (`MODEL_NAME`/`EMBED_DIM`; bge-m3 takes no query
instruction) and translating `anyembed`'s `AnyEmbedError` into a2kay's
`SearchAssetMissingError` at the seam (fail loud on a missing baked model rather than a
request-path download).

The `(MODEL_NAME, EMBED_DIM)` pair is the state boundary: the search index stores
`EMBED_DIM` float32 vectors, so a model/dim change means the index must be rebuilt.
"""

from __future__ import annotations

from typing import Any

from anyembed import AnyEmbedError, LocalEmbedder

from a2kay.core.typed_errors import SearchAssetMissingError

MODEL_NAME: str = "BAAI/bge-m3"
EMBED_DIM: int = 1024

#: Typed loosely so the retrieval eval can swap in a candidate with the same two methods.
_embedder: Any = LocalEmbedder(model_name=MODEL_NAME, dim=EMBED_DIM)


def embed_documents(texts: list[str]) -> list[list[float]]:
    """Embed passages for indexing. Returns one ``EMBED_DIM`` vector per text."""
    try:
        vectors: list[list[float]] = _embedder.embed_documents(texts)
    except AnyEmbedError as exc:
        raise SearchAssetMissingError(str(exc), details={"asset": "embedding_model"}) from exc
    return vectors


def embed_query(text: str) -> list[float]:
    """Embed a search query."""
    try:
        vector: list[float] = _embedder.embed_query(text)
    except AnyEmbedError as exc:
        raise SearchAssetMissingError(str(exc), details={"asset": "embedding_model"}) from exc
    return vector
