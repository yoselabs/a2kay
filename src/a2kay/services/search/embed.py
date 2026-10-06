"""Local embedding for native search — a2kay policy over a GGUF embedder (ADR 0023, find-fuzzy-tier).

a2kay's choice of model is `bge-m3` (MIT, 1024-d, CLS pooling, one vector space for English
and Russian), picked on the retrieval eval, run as the GGUF Q8_0 file on `llama.cpp` (Metal
where there is one): it scores what the `transformers` model scores (cosine >= 0.9996 per
vector, the same nDCG on the eval) in about a quarter of the memory, and loads in seconds.
The mechanism is the shelf's :class:`anyembed.LlamaCppEmbedder`; a2kay owns the model *choice*
here and translates ``AnyEmbedError`` into ``SearchAssetMissingError`` at the seam (fail loud on
a missing baked model rather than a request-path download).

Documents and queries share one encoding — CLS pooling, L2-normalized, no query instruction
(bge-m3 takes none) — so a query vector is comparable with every stored one.

The `(MODEL_NAME, EMBED_DIM)` pair is the state boundary: the search index and the embedding
cache store vectors under it, so a model/dim change means the index must be rebuilt. The
name carries the quantization: a Q8_0 vector is not bit-identical to the fp32 model's.
"""

from __future__ import annotations

import logging
from typing import Any

from anyembed import AnyEmbedError, LlamaCppEmbedder

from a2kay.core.typed_errors import SearchAssetMissingError

MODEL_NAME: str = "ggml-org/bge-m3-q8_0"
EMBED_DIM: int = 1024
#: Where the baked GGUF file sits in the Hugging Face cache.
GGUF_REPO = "ggml-org/bge-m3-Q8_0-GGUF"
GGUF_FILE = "bge-m3-q8_0.gguf"

#: The longest document the long embedder reads whole. bge-m3 reads 8,192 tokens; a chunk
#: tops out near 1,200 (a dense markdown table), so this covers every chunk with room left.
LONG_MAX_TOKENS = 2048
#: The cache identity of a document embedded by the long embedder. It differs from
#: `MODEL_NAME` so a vector the short limit truncated is never served for the same text.
LONG_MODEL_NAME = f"{MODEL_NAME}@{LONG_MAX_TOKENS}"

#: Typed loosely so the retrieval eval can swap in a candidate with the same two methods.
#: Its 512-token limit keeps one sequence per decode at the size most chunks fit: a larger
#: limit slows every chunk on Metal, so only the few longer ones pay for it.
_embedder: Any = LlamaCppEmbedder(model_id=MODEL_NAME, dim=EMBED_DIM, repo_id=GGUF_REPO, filename=GGUF_FILE, pooling="cls")
#: Loaded only when a document is over the short limit.
_long_embedder: Any = LlamaCppEmbedder(
    model_id=LONG_MODEL_NAME, dim=EMBED_DIM, repo_id=GGUF_REPO, filename=GGUF_FILE, pooling="cls", max_tokens=LONG_MAX_TOKENS
)

_log = logging.getLogger(__name__)


def over_limit(texts: list[str]) -> list[bool]:
    """Which documents the short embedder would truncate, counted from the model's
    vocabulary (no weights, no GPU). A candidate embedder without a count (the retrieval
    eval's) truncates its own way: nothing is routed."""
    count = getattr(_embedder, "count_tokens", None)
    if count is None:
        return [False] * len(texts)
    try:
        counts: list[int] = count(texts)
    except AnyEmbedError as exc:
        raise SearchAssetMissingError(str(exc), details={"asset": "embedding_model"}) from exc
    longest = max(counts, default=0)
    if longest > LONG_MAX_TOKENS:
        _log.warning("a document of %d tokens is cut at %d by the long embedder", longest, LONG_MAX_TOKENS)
    limit: int = _embedder.max_tokens
    return [n > limit for n in counts]


def embed_documents(texts: list[str]) -> list[list[float]]:
    """Embed passages for indexing. Returns one ``EMBED_DIM`` vector per text."""
    try:
        vectors: list[list[float]] = _embedder.embed_documents(texts)
    except AnyEmbedError as exc:
        raise SearchAssetMissingError(str(exc), details={"asset": "embedding_model"}) from exc
    return vectors


def embed_long_documents(texts: list[str]) -> list[list[float]]:
    """Embed passages over the short limit, whole up to `LONG_MAX_TOKENS`."""
    try:
        vectors: list[list[float]] = _long_embedder.embed_documents(texts)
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
