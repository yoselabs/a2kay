"""Local embedding for native search — a2kay policy over a GGUF embedder (ADR 0023, find-fuzzy-tier).

a2kay's choice of model is `bge-m3` (MIT, 1024-d, CLS pooling, one vector space for English
and Russian), picked on the retrieval eval, run as the GGUF Q8_0 file on `llama.cpp` (Metal
where there is one): it scores what the `transformers` model scores (cosine >= 0.9996 per
vector, the same nDCG on the eval) in about a quarter of the memory, and loads in seconds.
The mechanism lives in :class:`~a2kay.services.search.gguf.LlamaCppEmbedder` (the shelf's
``anyembed.LlamaCppEmbedder``); a2kay owns the model *choice* here and translates
``AnyEmbedError`` into ``SearchAssetMissingError`` at the seam (fail loud on a missing baked
model rather than a request-path download).

Documents and queries share one encoding — CLS pooling, L2-normalized, no query instruction
(bge-m3 takes none) — so a query vector is comparable with every stored one.

The `(MODEL_NAME, EMBED_DIM)` pair is the state boundary: the search index and the embedding
cache store vectors under it, so a model/dim change means the index must be rebuilt. The
name carries the quantization: a Q8_0 vector is not bit-identical to the fp32 model's.
"""

from __future__ import annotations

from typing import Any

from anyembed import AnyEmbedError

from a2kay.core.typed_errors import SearchAssetMissingError
from a2kay.services.search.gguf import LlamaCppEmbedder

MODEL_NAME: str = "ggml-org/bge-m3-q8_0"
EMBED_DIM: int = 1024
#: Where the baked GGUF file sits in the Hugging Face cache.
GGUF_REPO = "ggml-org/bge-m3-Q8_0-GGUF"
GGUF_FILE = "bge-m3-q8_0.gguf"

#: Typed loosely so the retrieval eval can swap in a candidate with the same two methods.
_embedder: Any = LlamaCppEmbedder(model_id=MODEL_NAME, dim=EMBED_DIM, repo_id=GGUF_REPO, filename=GGUF_FILE, pooling="cls")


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
