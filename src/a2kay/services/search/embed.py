"""Local embedding for native search — a2kay policy over the `anyembed` package (ADR 0023).

a2kay's choice of model is `bge-small-en-v1.5` (already shipped for docling), the BGE
recipe. The embedding mechanism (load, encode, pool, normalize) lives in
`anyembed.LocalEmbedder`; a2kay owns two things here: the model *choice*
(`MODEL_NAME`/`EMBED_DIM`/the BGE query prefix) and translating `anyembed`'s
`AnyEmbedError` into a2kay's `SearchAssetMissingError` at the seam (fail loud on a
missing baked model rather than a request-path download).

The `(MODEL_NAME, EMBED_DIM)` pair is the state boundary: the search index stores
`EMBED_DIM` float32 vectors, so a model/dim change means the index must be rebuilt.
"""

from __future__ import annotations

from anyembed import AnyEmbedError, LocalEmbedder

from a2kay.core.typed_errors import SearchAssetMissingError

MODEL_NAME = "BAAI/bge-small-en-v1.5"
EMBED_DIM = 384
_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "

_embedder = LocalEmbedder(model_name=MODEL_NAME, dim=EMBED_DIM, query_prefix=_QUERY_PREFIX)


def embed_documents(texts: list[str]) -> list[list[float]]:
    """Embed passages for indexing. Returns one ``EMBED_DIM`` vector per text."""
    try:
        return _embedder.embed_documents(texts)
    except AnyEmbedError as exc:
        raise SearchAssetMissingError(str(exc), details={"asset": "embedding_model"}) from exc


def embed_query(text: str) -> list[float]:
    """Embed a search query (BGE instruction prefix applied)."""
    try:
        return _embedder.embed_query(text)
    except AnyEmbedError as exc:
        raise SearchAssetMissingError(str(exc), details={"asset": "embedding_model"}) from exc
