from __future__ import annotations

import logging
import os
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, TypedDict

from any_proc.cpus import available_cpus
from anyembed import AnyEmbedError, LlamaCppEmbedder
from anyembed.testing import HashEmbedder

from a2kay.core.typed_errors import SearchAssetMissingError

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

    from anyembed import Embedder
    from anyembed.llamacpp import Pooling
    from llama_cpp import Llama

MODEL_NAME: str = "ggml-org/embeddinggemma-300m-q8_0"
EMBED_DIM: int = 768
GGUF_REPO = "ggml-org/embeddinggemma-300M-GGUF"
GGUF_FILE = "embeddinggemma-300M-Q8_0.gguf"
QUERY_PREFIX = "task: search result | query: "
DOCUMENT_PREFIX = "title: none | text: "

LONG_MAX_TOKENS = 2048


def embed_threads() -> int:
    return max(1, available_cpus() // 2)


def _llama(**kwargs: Any) -> Llama:  # pyrefly: ignore[explicit-any]
    from llama_cpp import Llama  # noqa: PLC0415

    if not kwargs.get("vocab_only"):
        kwargs |= {"n_threads": embed_threads(), "n_threads_batch": embed_threads()}
    return Llama(**kwargs)


class _Settings(TypedDict):
    dim: int
    repo_id: str
    filename: str
    pooling: Pooling
    query_prefix: str
    document_prefix: str


def _llama_embedder(*, max_tokens: int) -> LlamaCppEmbedder:
    return LlamaCppEmbedder(
        model_id=MODEL_NAME,
        dim=_SETTINGS["dim"],
        repo_id=_SETTINGS["repo_id"],
        filename=_SETTINGS["filename"],
        pooling=_SETTINGS["pooling"],
        query_prefix=_SETTINGS["query_prefix"],
        document_prefix=_SETTINGS["document_prefix"],
        max_tokens=max_tokens,
        loader=_llama,
    )


_SETTINGS: _Settings = {
    "dim": EMBED_DIM,
    "repo_id": GGUF_REPO,
    "filename": GGUF_FILE,
    "pooling": "mean",
    "query_prefix": QUERY_PREFIX,
    "document_prefix": DOCUMENT_PREFIX,
}
_embedder = _llama_embedder(max_tokens=512)
_long_embedder = _llama_embedder(max_tokens=LONG_MAX_TOKENS)

_log = logging.getLogger(__name__)

FAKE_MODELS_ENV = "A2KAY_FAKE_MODELS"
_hash = HashEmbedder(dim=EMBED_DIM, model_id=MODEL_NAME)


@dataclass(frozen=True)
class QueryTiming:
    """One query embedding: ``wait_ms`` it spent behind a document batch in flight when it arrived (the embedder
    runs one call at a time), ``run_ms`` the rest. ``behind_batch`` is whether a batch of the same embedder was in flight at
    the start. ``wait_ms`` is approximate (see :class:`_Activity`): it reads 0 when a batch takes the lock just after the
    query registered, and the short and long embedders have separate locks.
    """

    wait_ms: int
    run_ms: int
    behind_batch: bool


class _Activity:
    def __init__(self) -> None:
        self._mutex = threading.Lock()
        self.reset()

    def reset(self) -> None:
        self._batches = {"short": 0, "long": 0}
        self._waiting: list[list[float | None]] = []
        self.last_query: QueryTiming | None = None

    @property
    def batch_in_flight(self) -> bool:
        return any(self._batches.values())

    @contextmanager
    def batch(self, which: str = "short") -> Generator[None]:
        with self._mutex:
            self._batches[which] += 1
        try:
            yield
        finally:
            with self._mutex:
                self._batches[which] -= 1
                if which == "short":
                    now = time.monotonic()
                    for mark in self._waiting:
                        if mark[1] is None:
                            mark[1] = now

    def query(self, call: Callable[[], list[float]]) -> tuple[list[float], QueryTiming]:
        started = time.monotonic()
        mark: list[float | None] = [started, None]
        with self._mutex:
            behind = self._batches["short"] > 0
            if behind:
                self._waiting.append(mark)
        try:
            vector = call()
        finally:
            ended = time.monotonic()
            with self._mutex:
                if behind:
                    self._waiting.remove(mark)
        total = ended - started
        first_end = mark[1]
        waited = min(total, (first_end - started) if first_end is not None else total) if behind else 0.0
        timing = QueryTiming(round(waited * 1000), round((total - waited) * 1000), behind)
        self.last_query = timing
        return vector, timing


activity = _Activity()

_find_log = logging.getLogger("a2kay.startup")


def models_faked() -> bool:
    return bool(os.environ.get(FAKE_MODELS_ENV))


def _short() -> Embedder:
    return _hash if models_faked() else _embedder


def _long() -> Embedder:
    return _hash if models_faked() else _long_embedder


def over_limit(texts: list[str]) -> list[bool]:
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
    try:
        with activity.batch():
            vectors: list[list[float]] = _short().embed_documents(texts)
    except AnyEmbedError as exc:
        raise SearchAssetMissingError(str(exc), details={"asset": "embedding_model"}) from exc
    return vectors


def embed_long_documents(texts: list[str]) -> list[list[float]]:
    try:
        with activity.batch("long"):
            vectors: list[list[float]] = _long().embed_documents(texts)
    except AnyEmbedError as exc:
        raise SearchAssetMissingError(str(exc), details={"asset": "embedding_model"}) from exc
    return vectors


def warm_query(text: str) -> list[float]:
    try:
        vector: list[float] = _short().embed_query(text)
    except AnyEmbedError as exc:
        raise SearchAssetMissingError(str(exc), details={"asset": "embedding_model"}) from exc
    return vector


def embed_query(text: str) -> list[float]:
    try:
        vector, timing = activity.query(lambda: _short().embed_query(text))
    except AnyEmbedError as exc:
        raise SearchAssetMissingError(str(exc), details={"asset": "embedding_model"}) from exc
    _find_log.info(
        "find: query embedded, wait_ms=%d run_ms=%d behind_batch=%s", timing.wait_ms, timing.run_ms, str(timing.behind_batch).lower()
    )
    return vector
