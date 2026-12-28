"""The search-warm service — the search index built and embedded in the background (search-cold-start).

Without it the first ``search`` after a start paid for the whole index, and every write
after a restart could pay for loading the embedding model. Under ``serve`` this service
pays both instead, off the event loop and never before the MCP handshake:

1. ensure the lexical index — the same guarded, threaded build a cold ``search`` runs, so
   whichever arrives first builds it and the other finds it built;
2. at once, load the rerankers (the first stage, then the main one) and run each once at a
   ``find``'s shape (``rerank.warm``), so the first ``find(text=…)`` pays neither the open nor the
   first run. They are onnxruntime sessions that open in seconds, not the embedder's long
   import, so they do not wait for ``settle``; the service claims both from its start, and a
   ``find`` that lands before either finishes keeps the fused order rather than wait
   (reranker-warmup). ``/healthz`` says ``ready`` for them when both are usable;
3. restore the vectors the embedding cache holds for chunks that have none, in bulk (``RESTORE_SLICE`` chunks a step, read in a
   thread, stored in one transaction under the write guard, a find going first): a cache hit costs no model, so a rebuilt index
   whose cache survived is whole in minutes, not at the polite pass's two chunks a turn (ADR 0073);
4. embed the chunks that still have none, ``BACKGROUND_BATCH`` at a time, each only once no find runs and ``GRACE`` seconds
   have passed since the last one (a batch already in flight finishes): select on the loop, embed in a
   thread holding nothing, store under the write guard. Whatever the batch was (none pending, or
   every vector read back from the embedding cache, which loads no model), one throwaway query then
   loads the embedder before it is called ready, so the first ``find`` loads nothing. Only when
   chunks are pending does the pass wait ``settle`` seconds first;
5. when nothing is pending, check again every ``tick`` — writes keep adding chunks with no
   embedding, and this is the only thing that fills them outside ``admin.reindex``;
6. while idle, every :func:`keep_warm_every` seconds with no find in that long, touch what a find reads: one
   query embedding, one short pair per reranker, one scan of the vectors and one keyword read. An idle
   laptop swaps or evicts the models' memory and the index's cache, and the first find after twenty
   minutes then paid 13-14 s to bring it back (a2kay-6x01.56). ``A2KAY_KEEP_WARM=off`` stops it.

``settle`` exists for the bulk pass: the model import and a long run of batches hold the GIL, and
starting them the instant serve comes up would slow the very calls the handshake budget protects
(bbe815c). Loading the embedder alone, with nothing to embed, is the rerankers' kind of load (0.3 s
with the model cached), so it waits for nothing. ``/healthz`` says ``search.state`` ``ready`` once the
rerankers and the embedder are all usable (a2kay-6x01.47).
"""

from __future__ import annotations

import asyncio
import logging
import math
import os
import sqlite3
import time
from datetime import UTC, datetime
from functools import partial
from typing import TYPE_CHECKING, Protocol

from async_scope import to_thread_joined

from a2kay.core.sensitivity import FULL
from a2kay.core.sliced import Breather
from a2kay.services.search import embed, rerank
from a2kay.services.search.fuzzy import SETTINGS

#: The logger the startup speaks through (``a2kay.transport.stage_log.STARTUP_LOGGER``): serve gives it a handler.
_STARTUP = "a2kay.startup"

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Coroutine, Mapping

    from a2kay.core.writes.write_scope import WriteScope
    from a2kay.services.search.index import SearchStore
    from a2kay.services.search.index.vectors import Coverage
    from a2kay.services.search.retrieval import Retrieval

log = logging.getLogger(_STARTUP)

#: The query the warm-up embeds when no chunk is pending: fictional and fixed.
_WARM_QUERY = "what did Robin Vale decide about the Acme renewal"

SETTLE = 30.0
TICK = 5.0
#: Chunks per background batch: llama.cpp's throughput does not depend on it, and a find waits at most one batch (ADR 0073).
BACKGROUND_BATCH = 2
#: Seconds after the last find ends before the pass starts a batch again, so a follow-up find does not wait behind one.
GRACE = 2.0
#: Chunks per step of the cache restore: one cache read and one write transaction. Small enough that the guard is held
#: for tens of milliseconds, large enough that 131k chunks are about a hundred transactions.
RESTORE_SLICE = 1000
#: Steps after which a restore that has put back under 1% of what it looked at stops (a cold cache): each step walks the pending
#: index from its start, so an all-miss cache would cost more with every step.
RESTORE_GIVE_UP = 2

#: Seconds between two ``embedding n of m`` lines in the startup log.
LOG_EVERY = 60.0

#: ``off`` (or ``0``, ``false``, ``no``) stops the idle keep-warm; a number of seconds sets its cadence.
KEEP_WARM_ENV = "A2KAY_KEEP_WARM"
#: Seconds between two touches, and the idle time before the first: a find is never slowed by one.
KEEP_WARM_EVERY = 120.0
_OFF = frozenset({"off", "false", "no"})
#: The short passage a touch scores: any text runs every layer of the model, which is what brings its weights back.
_TOUCH_PASSAGE = "Robin Vale settled the Acme renewal."


#: The shortest cadence: a touch scans every vector, so a smaller number would cost more than it saves.
KEEP_WARM_FLOOR = 10.0
_ON = frozenset({"on", "true", "yes"})


def keep_warm_every(environ: Mapping[str, str] | None = None) -> float | None:
    """Seconds between keep-warm touches from :data:`KEEP_WARM_ENV`; ``None`` when it is off.

    Unset, empty or ``on``/``true``/``yes`` is the default. ``off``/``false``/``no`` and any zero (``0``, ``0.0``) are off.
    A positive number is the cadence, at least :data:`KEEP_WARM_FLOOR`. Anything else (``disabled``, a negative number,
    ``nan``) is a mistake that must not leave it silently on as if it had been read: one warning, and the default."""
    raw = (os.environ if environ is None else environ).get(KEEP_WARM_ENV, "").strip().lower()
    if raw in _OFF:
        return None
    if not raw or raw in _ON:
        return KEEP_WARM_EVERY
    try:
        seconds = float(raw)
    except ValueError:
        seconds = float("nan")
    if seconds == 0:
        return None
    if not math.isfinite(seconds) or seconds < 0:
        log.warning("%s=%r is not off, on or a number of seconds; keep-warm runs every %.0fs", KEEP_WARM_ENV, raw, KEEP_WARM_EVERY)
        return KEEP_WARM_EVERY
    return max(seconds, KEEP_WARM_FLOOR)


#: The keys of ``/healthz`` ``search.coverage``, in this order: the shape is fixed (a test pins it), zeroed until the first count.
COVERAGE_KEYS = ("total", "embedded", "pending", "skipped", "percent", "pass", "batch_in_flight", "last_batch_at", "last_query")
#: Seconds an idle pass (nothing embedded this tick) waits before counting again: writes add chunks, a count is cheap but not free.
REFRESH_IDLE_EVERY = 60.0
#: Seconds a count of the skipped kinds' chunks is reused: it needs a scan, and only a write changes it.
SKIPPED_EVERY = 60.0


class _Pass:
    """What the background pass is doing, for ``/healthz`` (one per process, like the embedder's state).

    ``phase``: ``waiting`` (before its first batch, the settle window), ``restoring`` (cached vectors going back in bulk),
    ``embedding``, ``yielding`` (held back by a find,
    or the grace after one), ``idle`` (nothing pending). ``coverage`` is a snapshot of the counts, replaced whole (so the
    five numbers in it agree with each other); ``phase``, ``last_batch`` and the embedder's ``batch_in_flight`` are separate
    reads taken when ``/healthz`` answers and may be a moment apart from it. A refresh is two indexed ``COUNT``s off the
    loop, after each batch that embedded something and at most every :data:`REFRESH_IDLE_EVERY` otherwise, never per
    ``/healthz`` call; one that fails keeps the last snapshot and is logged once per streak, and never ends the service."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.phase = "waiting"
        self.coverage: Coverage | None = None
        self.last_batch: float | None = None
        self.skipped_seen: tuple[float, int] | None = None
        self.refreshed = float("-inf")
        self.failing = False

    async def refresh(self, store: SearchStore) -> Coverage | None:
        """Count now; returns the snapshot (the previous one, or None, when counting failed)."""
        self.refreshed = time.monotonic()
        try:
            if self.skipped_seen is None or self.refreshed - self.skipped_seen[0] >= SKIPPED_EVERY:
                self.skipped_seen = (self.refreshed, await to_thread_joined(store.skipped_unembedded))
            skipped = self.skipped_seen[1]
            self.coverage = await to_thread_joined(lambda: store.coverage(skipped))
        except Exception:
            if not self.failing:
                log.exception("warm-up: counting the embedded chunks failed; /healthz keeps its last counts")
            self.failing = True
        else:
            self.failing = False
        return self.coverage

    async def refresh_if_due(self, store: SearchStore, *, done: int) -> Coverage | None:
        """Count after a batch that embedded something, else at most every :data:`REFRESH_IDLE_EVERY`."""
        if done or time.monotonic() - self.refreshed >= REFRESH_IDLE_EVERY:
            return await self.refresh(store)
        return self.coverage

    def before_batch(self) -> None:
        if self.phase != "idle":
            self.phase = "yielding"

    def start_batch(self) -> None:
        if self.phase != "idle" or (self.coverage is not None and self.coverage.pending):
            self.phase = "embedding"

    def after_batch(self, done: int) -> None:
        if done:
            self.phase, self.last_batch = "embedding", time.time()
        else:
            self.phase = "idle"


_pass = _Pass()

#: Where the embedder's warm-up stands, for :func:`status`: ``warming`` until the model is usable.
_embedder_state = "warming"


class _WarmComponents(Protocol):
    @property
    def search(self) -> SearchStore: ...
    @property
    def retrieval(self) -> Retrieval: ...
    @property
    def write_scope(self) -> WriteScope: ...


async def embed_batch(store: SearchStore, scope: WriteScope, batch: int = BACKGROUND_BATCH) -> int:
    """Embed up to ``batch`` pending chunks; returns how many were pending.

    The model loads (on the first call) and the vectors are computed — or read back from the
    embedding cache — in a thread with no lock held, so a writer never waits on the import.
    Only storing them takes the guard.
    """
    todo = store.pending(batch)
    if not todo:
        # A full pass is through: the cache drops what it did not use (once per build).
        await to_thread_joined(store.settle_cache)
        return 0
    vectors = await to_thread_joined(lambda: store.vectors(todo))
    async with scope.guard:
        store.fill([(p.cid, p.text, vectors[i]) for i, p in enumerate(todo)])
    return len(todo)


async def restore_cached(components: _WarmComponents, grace: float) -> None:
    """Put back every vector the embedding cache holds, before the polite pass: a failure is logged, the pass goes on.

    Steps of :data:`RESTORE_SLICE` chunks: one cache read in a thread, one write transaction under the guard, the loop yielded
    between steps, and a running find (or the grace after it) first. A chunk the cache lacks stays pending, and the next read
    steps over it."""
    store = components.search
    if store.cache is None or not store.pending(1):
        return
    _pass.phase = "restoring"
    log.info("warm-up: restoring cached vectors, %d chunks a step", RESTORE_SLICE)
    started, misses, restored, looked_all, damaged_all = time.monotonic(), 0, 0, 0, 0
    try:
        while True:
            await components.retrieval.finds.quiet(grace)
            got = await to_thread_joined(partial(store.cached_vectors, RESTORE_SLICE, misses, Breather()))
            landed = 0
            if got.rows:
                async with components.write_scope.guard:
                    landed = await to_thread_joined(partial(store.fill, got.rows))
            # What stayed pending (a miss, a damaged row, a fill that refused) is stepped over: every step moves the offset or ends.
            misses, restored = misses + got.looked - landed, restored + landed
            looked_all, damaged_all = looked_all + got.looked, damaged_all + got.damaged
            _ = await _pass.refresh(store)
            if got.looked < RESTORE_SLICE:
                break
            if looked_all >= RESTORE_GIVE_UP * RESTORE_SLICE and restored * 100 < looked_all:
                # A cold or foreign cache (a new model): walking all of it only to find nothing costs more with every step.
                log.info("warm-up: the embedding cache holds almost nothing for this index; the pass embeds the rest")
                break
            await asyncio.sleep(0)
    except Exception:
        log.exception("warm-up: restoring cached vectors failed; the pass embeds what is left")
    else:
        log.info("warm-up: restored %d cached vectors in %.1fs; %d need the model", restored, time.monotonic() - started, misses)
        if damaged_all:
            log.warning("warm-up: %d cached vectors were unreadable or of another dimension and were skipped", damaged_all)
    finally:
        _pass.phase = "waiting"


async def warm_reranker(model: str) -> None:
    """Load a reranker off the loop; a failure is logged and the load handed back to ``find``."""
    log.info("warm-up: reranker %s loading", model)
    started = time.monotonic()
    try:
        await to_thread_joined(lambda: rerank.warm(model))
    except Exception:
        # A missing model must not end serve; the next `find` loads it and fails loud there.
        log.exception("warm-up: reranker %s failed after %.1fs; find loads it on demand", model, time.monotonic() - started)
    else:
        log.info("warm-up: reranker %s ready in %.1fs", model, time.monotonic() - started)


def rerank_models() -> list[str]:
    """The models a ``find`` reads, in the order they load: the first stage, then the main one."""
    if SETTINGS.rerank is None:
        return []
    return [m for m in (SETTINGS.rerank_first, SETTINGS.rerank) if m is not None]


def touch(store: SearchStore, models: list[str]) -> None:
    """Run what a ``find`` reads once and cheaply, so the OS keeps it resident: the query embedding, a short pair
    through each reranker that warmed up, the vector scan (every embedding page) and a keyword read. Blocking: run it off the loop.

    A short pair runs every layer, so it keeps the weights paged in; it does not keep the large activation buffers a
    full-width batch allocates, which the first long find may still size again. A reranker whose warm-up load failed
    (``find`` loads it on demand and fails loud there) is left alone, so a cadence never retries the load under its lock.
    Nothing is touched while no chunk is embedded (``semantic`` off): there is no vector space to keep warm."""
    if store.semantic() == "off":
        return
    vector = embed.warm_query(_WARM_QUERY)
    for model in models:
        if rerank.warmed(model):
            _ = rerank.score(_WARM_QUERY, [_TOUCH_PASSAGE], model)
    _ = store.vec(vector, 1, visibility=FULL)
    _ = store.lex(_WARM_QUERY, 1, visibility=FULL)


def _last_query() -> dict[str, object] | None:
    """The last query embedding's wait and run (ms), for ``/healthz``: a find slow with ``wait_ms`` high waited behind a batch."""
    t = embed.activity.last_query
    return None if t is None else {"wait_ms": t.wait_ms, "run_ms": t.run_ms, "behind_batch": t.behind_batch}


def status(models: list[str]) -> dict[str, object]:
    """Whether search is fully warm, for ``/healthz``: ``failed`` if a model failed to load, ``ready`` when the
    rerankers (or none) and the embedder are all usable, else ``warming``. ``embedder`` is its own part of it."""
    parts = [str(rerank.status(models)["state"]) if models else "ready", _embedder_state]
    state = "failed" if "failed" in parts else "warming" if "warming" in parts else "ready"
    out: dict[str, object] = {"state": state, "embedder": _embedder_state}
    seen = _pass.coverage  # one read: the counts of a snapshot agree with each other
    last = _pass.last_batch
    # Always present, always this shape: zeroed (and 0%, not 100%) until the first count, or when it never succeeded.
    out["coverage"] = {
        "total": 0 if seen is None else seen.total,
        "embedded": 0 if seen is None else seen.embedded,
        "pending": 0 if seen is None else seen.pending,
        "skipped": 0 if seen is None else seen.skipped,
        "percent": 0 if seen is None else seen.percent,
        "pass": _pass.phase,
        "batch_in_flight": embed.activity.batch_in_flight,
        "last_batch_at": None if last is None else datetime.fromtimestamp(last, UTC).isoformat(timespec="seconds"),
        "last_query": _last_query(),
    }
    return out


def reset_state() -> None:
    """Forget this process's warm-up state (the embedder's, the pass's, the embedder's activity): a service start or a test does it."""
    global _embedder_state  # noqa: PLW0603
    _embedder_state = "warming"
    _pass.reset()
    embed.activity.reset()


class _Progress:
    """The ``embedding n of m`` line, at most every :data:`LOG_EVERY` seconds while chunks are pending: the rate since the
    pass began and the time it leaves at that rate."""

    def __init__(self) -> None:
        self._began: tuple[float, int] | None = None
        self._told = float("-inf")

    def tell(self, now: Coverage) -> None:
        at = time.monotonic()
        if self._began is None:
            self._began = (at, now.embedded)
        if not now.pending or at - self._told < LOG_EVERY:
            return
        self._told = at
        began_at, began_embedded = self._began
        rate = (now.embedded - began_embedded) / (at - began_at) if at > began_at else 0.0
        eta = f", about {now.pending / rate / 3600:.1f} h to go" if rate > 0 else ""
        log.info("embedding: %s of %s chunks (%s%%) at %.2f chunks/s%s", now.embedded, now.embedded + now.pending, now.percent, rate, eta)


class _EmbedderLog:
    """One embedding pass at a time, telling the startup log when the embedder loads, is up, or fails."""

    def __init__(self) -> None:
        self.up = self.announced = self.failing = False

    async def pass_(self, components: _WarmComponents) -> int:
        """Embed one batch; returns how many were pending (0 on a failure)."""
        global _embedder_state  # noqa: PLW0603 — one warm-up per process, read by /healthz
        started = time.monotonic()
        if not (self.up or self.announced):
            self.announced = True
            log.info("warm-up: embedder loading")
        try:
            done = await embed_batch(components.search, components.write_scope)
            if not self.up:
                # A batch may have loaded nothing (no chunk pending, or every vector read back from the
                # embedding cache), so the model is loaded by one throwaway query, off the loop: ready
                # means the first find loads nothing.
                _ = await to_thread_joined(lambda: embed.embed_query(_WARM_QUERY))
                self.up = True
                _embedder_state = "ready"
                log.info("warm-up: embedder ready in %.1fs", time.monotonic() - started)
        except Exception:
            # A missing model fails the same way every tick: say so once per streak.
            if not self.failing:
                log.exception(
                    "warm-up: embedder failed after %.1fs; hybrid search stays keyword-only until it succeeds", time.monotonic() - started
                )
            self.failing = True
            _embedder_state = "failed"
            return 0
        self.failing = False
        return done


class _KeepWarm:
    """The idle touch (step 5): once per ``every`` seconds, and only when no find has run for that long."""

    def __init__(self, components: _WarmComponents, models: list[str], every: float | None, clock: Callable[[], float]) -> None:
        self._components, self._models, self._every, self._clock = components, models, every, clock
        self._touched = clock()
        self._failing = False

    async def maybe(self) -> None:
        every = self._every
        if every is None or _embedder_state != "ready" or self._clock() - self._touched < every:
            return
        if self._components.retrieval.finds.idle_for() < every:
            return
        self._touched = self._clock()
        try:
            await to_thread_joined(lambda: touch(self._components.search, self._models))
        except sqlite3.ProgrammingError:
            # The store closed under a touch: serve is stopping. Expected, and not worth a traceback.
            if not self._failing:
                log.info("warm-up: the idle keep-warm stopped, the index is closed")
            self._failing = True
        except Exception:
            if not self._failing:
                log.exception("warm-up: the idle keep-warm failed; it tries again in %.0fs", every)
            self._failing = True
        else:
            self._failing = False


def make_search_warm_service(
    components: _WarmComponents,
    *,
    settle: float | None = None,
    tick: float | None = None,
    grace: float | None = None,
    keep_warm: float | None = None,
    clock: Callable[[], float] = time.monotonic,
    after: Callable[[], Awaitable[object]] | None = None,
) -> Callable[[object], Coroutine[object, object, None]]:
    """Build the warm-up as one of serve's services: ``async def service(ctx)``.

    ``keep_warm`` is the seconds between idle touches, ``0`` for none; ``None`` reads :data:`KEEP_WARM_ENV`.
    ``after`` is awaited before the index is touched: HTTP serve's boot builds it in its own "indexing"
    stage, so a warm-up that started the build first would report its progress under "recovering"."""
    every = (keep_warm or None) if keep_warm is not None else keep_warm_every()

    async def service(_ctx: object) -> None:
        reset_state()
        models = rerank_models()
        for model in models:
            rerank.expect(model)
        try:
            await _run(models)
        finally:
            for model in models:
                rerank.release(model)

    async def _run(models: list[str]) -> None:
        if after is not None:
            _ = await after()
        try:
            await components.retrieval.ensure_search(components.write_scope.guard)
        except Exception:
            # The first `search` retries the build; a failed warm-up must not end serve.
            log.exception("search warm-up: building the index failed")
        _ = await _pass.refresh(components.search)  # what the owner sees from the first second, before the settle window
        for model in models:
            await warm_reranker(model)
        await restore_cached(components, GRACE if grace is None else grace)
        if components.search.pending(1):
            # A bulk pass is ahead: its import and batches hold the GIL, so it waits out the settle.
            log.info("warm-up: embedder starts in %.0fs", SETTLE if settle is None else settle)
            await asyncio.sleep(SETTLE if settle is None else settle)
        embedder = _EmbedderLog()
        progress = _Progress()
        idle = _KeepWarm(components, models, every, clock)
        while True:
            # Polite: a find in flight, or one that just ended, goes first (a batch under way finishes).
            _pass.before_batch()
            await components.retrieval.finds.quiet(GRACE if grace is None else grace)
            _pass.start_batch()
            done = await embedder.pass_(components)
            if (counted := await _pass.refresh_if_due(components.search, done=done)) is not None:
                progress.tell(counted)
            _pass.after_batch(done)
            if not done:
                await idle.maybe()
                await asyncio.sleep(TICK if tick is None else tick)

    return service


__all__ = [
    "BACKGROUND_BATCH",
    "COVERAGE_KEYS",
    "GRACE",
    "KEEP_WARM_ENV",
    "KEEP_WARM_EVERY",
    "KEEP_WARM_FLOOR",
    "RESTORE_GIVE_UP",
    "RESTORE_SLICE",
    "SETTLE",
    "TICK",
    "embed_batch",
    "keep_warm_every",
    "make_search_warm_service",
    "rerank_models",
    "reset_state",
    "restore_cached",
    "status",
    "touch",
    "warm_reranker",
]
