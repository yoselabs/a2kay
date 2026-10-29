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
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from anyembed import AnyEmbedError, LlamaCppEmbedder
from anyembed.testing import HashEmbedder

from a2kay.core.typed_errors import SearchAssetMissingError

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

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


#: Where a container's CPU quota is written (cgroup v2: ``cpu.max``; v1: ``cpu.cfs_quota_us`` and ``cpu.cfs_period_us``).
CGROUP_DIR = Path("/sys/fs/cgroup")


def host_cpus() -> int:
    """The cores this process may be scheduled on: its affinity where the OS has one, else the machine's count."""
    try:
        affinity: set[int] = getattr(os, "sched_getaffinity")(0)  # noqa: B009 — absent on macOS, so the type checker has no attribute to see
        return max(1, len(affinity))
    except (AttributeError, OSError):
        return os.cpu_count() or 1


def available_cpus(cgroup: Path | None = None) -> int:
    """The CPUs this process may use: :func:`host_cpus`, or the container's CPU quota (compose ``cpus:``) when lower.

    ``os.cpu_count()`` is the host's, so under ``cpus: 2`` on a 16-core host a thread count taken from it starts
    eight threads that spin-wait for two CPUs of quota. A quota is rounded up (1.5 CPUs is 2); a missing,
    unlimited or unreadable one is no quota. cgroup v2 keeps it in ``cpu.max`` at the root; v1 in
    ``cpu/`` or ``cpu,cpuacct/`` under it."""
    host = host_cpus()
    root = CGROUP_DIR if cgroup is None else cgroup
    quota = period = ""
    try:
        quota, period = (root / "cpu.max").read_text(encoding="utf-8").split()[:2]
    except (OSError, ValueError):
        for folder in (root, root / "cpu", root / "cpu,cpuacct"):
            try:
                quota = (folder / "cpu.cfs_quota_us").read_text(encoding="utf-8").strip()
                period = (folder / "cpu.cfs_period_us").read_text(encoding="utf-8").strip()
                break
            except OSError:
                continue
        else:
            return host
    try:
        cpus = -(-int(quota) // int(period))
    except (ValueError, ZeroDivisionError):
        return host  # "max", "-1" or garbage: no quota
    return host if cpus < 1 else min(host, cpus)


def embed_threads() -> int:
    """Threads the embedder computes with: half the CPUs it may use, at least one, so the rerankers and a find keep the
    rest (ADR 0073). The wheel would take all of them for a batch, and spin-wait against the rerankers."""
    return max(1, available_cpus() // 2)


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


@dataclass(frozen=True)
class QueryTiming:
    """One query embedding: ``wait_ms`` it spent behind a document batch in flight when it arrived (the embedder
    runs one call at a time), ``run_ms`` the rest. ``behind_batch`` is whether a batch of the same embedder was in flight at
    the start. ``wait_ms`` is approximate (see :class:`_Activity`): it reads 0 when a batch takes the lock just after the
    query registered, and the short and long embedders have separate locks."""

    wait_ms: int
    run_ms: int
    behind_batch: bool


class _Activity:
    """What the embedder is doing, seen from outside it: the document batches in flight, and the queries waiting behind one.

    ``anyembed`` holds one lock per embedder instance around its model, and the short and the long embedder are two
    instances with two locks: a query (the short one) waits only for a *short* batch; a long batch costs it cores, not the
    lock, and so counts as in flight but never as ``behind_batch``. The lock cannot be watched, so the wait is read as the
    time to the first short-batch end after the query began (never more than the call took). It is approximate: a batch
    that takes the lock just after the query registered, or a query that wins the lock first, reads as 0."""

    def __init__(self) -> None:
        self._mutex = threading.Lock()
        self.reset()

    def reset(self) -> None:
        self._batches = {"short": 0, "long": 0}
        self._waiting: list[list[float | None]] = []
        self.last_query: QueryTiming | None = None

    @property
    def batch_in_flight(self) -> bool:
        """Whether a document batch, short or long, is inside an embedder now."""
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
        """Run ``call`` (one query embedding); returns its vector and its :class:`QueryTiming`, also kept as ``last_query``."""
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


#: The one embedder's activity, read by ``/healthz`` and the find log (a2kay-6x01.35.5).
activity = _Activity()

#: The startup log: one line per query embedding, so a slow find says whether it waited behind a batch.
_find_log = logging.getLogger("a2kay.startup")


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
        with activity.batch():
            vectors: list[list[float]] = _short().embed_documents(texts)
    except AnyEmbedError as exc:
        raise SearchAssetMissingError(str(exc), details={"asset": "embedding_model"}) from exc
    return vectors


def embed_long_documents(texts: list[str]) -> list[list[float]]:
    """Embed passages over the short limit, whole up to `LONG_MAX_TOKENS`."""
    try:
        with activity.batch("long"):
            vectors: list[list[float]] = _long().embed_documents(texts)
    except AnyEmbedError as exc:
        raise SearchAssetMissingError(str(exc), details={"asset": "embedding_model"}) from exc
    return vectors


def warm_query(text: str) -> list[float]:
    """Run the model once on ``text`` and say nothing: the idle keep-warm's touch (search_warm). It is no
    query, so it leaves out the find log's line and the activity ``/healthz`` reports as the last query."""
    try:
        vector: list[float] = _short().embed_query(text)
    except AnyEmbedError as exc:
        raise SearchAssetMissingError(str(exc), details={"asset": "embedding_model"}) from exc
    return vector


def embed_query(text: str) -> list[float]:
    """Embed a search query."""
    try:
        vector, timing = activity.query(lambda: _short().embed_query(text))
    except AnyEmbedError as exc:
        raise SearchAssetMissingError(str(exc), details={"asset": "embedding_model"}) from exc
    _find_log.info(
        "find: query embedded, wait_ms=%d run_ms=%d behind_batch=%s", timing.wait_ms, timing.run_ms, str(timing.behind_batch).lower()
    )
    return vector
