"""Local embedding for native search — a2kay policy over a GGUF embedder (ADR 0023, find-fuzzy-tier).

a2kay's choice of model is `embeddinggemma-300m` (768-d, mean pooling, one vector space for
English and Russian), run as the GGUF Q8_0 file on `llama.cpp` (Metal where there is one). On the
retrieval eval it scores what `bge-m3` scored (EN 0.866 vs 0.867, RU 0.957 vs 0.960, the best
first-pass recall) and indexes about 2.1x faster (docs/research/embedder-scan-2026-10.md). Its
weights come under the Gemma Terms of Use, not MIT: a2kay does not ship them, the Hugging Face
download does. The mechanism is the shelf's :class:`anyembed.LlamaCppEmbedder`; a2kay owns the
model *choice* here and translates ``AnyEmbedError`` into ``SearchAssetMissingError`` at the seam
(fail loud on a missing baked model rather than a request-path download).

Documents and queries share one encoding — mean pooling, L2-normalized — and each carries the
model card's prompt (``task: search result | query: `` / ``title: none | text: ``), so a query
lands near the passages that answer it rather than on its own text.

The `(MODEL_NAME, EMBED_DIM)` pair is the state boundary: the search index and the embedding
cache store vectors under it, so a model/dim change means the index must be rebuilt. The
name carries the quantization: a Q8_0 vector is not bit-identical to the full-precision model's.

With ``A2KAY_FAKE_MODELS`` set, every call here goes to :class:`anyembed.testing.HashEmbedder`
instead and no model loads: the test suite sets it, so an a2kay it starts as a child process
embeds without the model cache too.
"""

from __future__ import annotations

import logging
import os
from typing import Any

from anyembed import AnyEmbedError, LlamaCppEmbedder
from anyembed.testing import HashEmbedder

from a2kay.core.typed_errors import SearchAssetMissingError

MODEL_NAME: str = "ggml-org/embeddinggemma-300m-q8_0"
EMBED_DIM: int = 768
#: Where the baked GGUF file sits in the Hugging Face cache.
GGUF_REPO = "ggml-org/embeddinggemma-300M-GGUF"
GGUF_FILE = "embeddinggemma-300M-Q8_0.gguf"
#: The model card's retrieval prompts.
QUERY_PREFIX = "task: search result | query: "
DOCUMENT_PREFIX = "title: none | text: "

#: The longest document the long embedder reads whole: the model's own context. A chunk tops
#: out near 1,200 tokens (a dense markdown table), so this covers every chunk with room left.
LONG_MAX_TOKENS = 2048


def embed_threads() -> int:
    """Threads the embedder computes with: half the CPUs, at least one, so the rerankers and a find keep the rest
    (ADR 0073). The wheel would take all of them for a batch, and spin-wait against the rerankers."""
    return max(1, (os.cpu_count() or 2) // 2)


def _llama(**kwargs: Any) -> Any:
    """``llama_cpp.Llama`` with its threads capped (``n_threads_batch`` defaults to every core, and embedding is a batch)."""
    from llama_cpp import Llama  # noqa: PLC0415 — heavy, lazy

    if not kwargs.get("vocab_only"):
        kwargs |= {"n_threads": embed_threads(), "n_threads_batch": embed_threads()}
    return Llama(**kwargs)


_SETTINGS: dict[str, Any] = {
    "dim": EMBED_DIM,
    "repo_id": GGUF_REPO,
    "filename": GGUF_FILE,
    "pooling": "mean",
    "query_prefix": QUERY_PREFIX,
    "document_prefix": DOCUMENT_PREFIX,
}
#: Typed loosely so the retrieval eval can swap in a candidate with the same two methods.
#: Its 512-token limit keeps one sequence per decode at the size most chunks fit: a larger
#: limit slows every chunk on Metal, so only the few longer ones pay for it.
_embedder: Any = LlamaCppEmbedder(model_id=MODEL_NAME, loader=_llama, **_SETTINGS)
#: The same model with the longer limit, loaded only when a document is over the short one.
#: A text both read whole gets the same vector from either, so both cache under `MODEL_NAME`.
_long_embedder: Any = LlamaCppEmbedder(model_id=MODEL_NAME, max_tokens=LONG_MAX_TOKENS, loader=_llama, **_SETTINGS)

_log = logging.getLogger(__name__)

#: Set to any non-empty value, this process loads no model: the embedder is a hash of the text
#: and the reranker (`rerank.py`) scores every passage alike. Children inherit it.
FAKE_MODELS_ENV = "A2KAY_FAKE_MODELS"
_hash: Any = HashEmbedder(dim=EMBED_DIM, model_id=MODEL_NAME)


def models_faked() -> bool:
    """Whether this process runs with :data:`FAKE_MODELS_ENV` set (read on each call)."""
    return bool(os.environ.get(FAKE_MODELS_ENV))


def _short() -> Any:
    return _hash if models_faked() else _embedder


def _long() -> Any:
    return _hash if models_faked() else _long_embedder


def over_limit(texts: list[str]) -> list[bool]:
    """Which documents the short embedder would truncate, counted from the model's
    vocabulary (no weights, no GPU). A candidate embedder without a count (the retrieval
    eval's) truncates its own way: nothing is routed."""
    count = getattr(_short(), "count_tokens", None)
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
        vectors: list[list[float]] = _short().embed_documents(texts)
    except AnyEmbedError as exc:
        raise SearchAssetMissingError(str(exc), details={"asset": "embedding_model"}) from exc
    return vectors


def embed_long_documents(texts: list[str]) -> list[list[float]]:
    """Embed passages over the short limit, whole up to `LONG_MAX_TOKENS`."""
    try:
        vectors: list[list[float]] = _long().embed_documents(texts)
    except AnyEmbedError as exc:
        raise SearchAssetMissingError(str(exc), details={"asset": "embedding_model"}) from exc
    return vectors


def embed_query(text: str) -> list[float]:
    """Embed a search query."""
    try:
        vector: list[float] = _short().embed_query(text)
    except AnyEmbedError as exc:
        raise SearchAssetMissingError(str(exc), details={"asset": "embedding_model"}) from exc
    return vector
