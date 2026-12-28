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

_STARTUP = "a2kay.startup"

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Coroutine, Mapping

    from a2kay.core.writes.write_scope import WriteScope
    from a2kay.services.search.index import SearchStore
    from a2kay.services.search.index.vectors import Coverage
    from a2kay.services.search.retrieval import Retrieval

log = logging.getLogger(_STARTUP)

_WARM_QUERY = "what did Robin Vale decide about the Acme renewal"

SETTLE = 30.0
TICK = 5.0
BACKGROUND_BATCH = 2
GRACE = 2.0
RESTORE_SLICE = 1000
RESTORE_GIVE_UP = 2

LOG_EVERY = 60.0

KEEP_WARM_ENV = "A2KAY_KEEP_WARM"
KEEP_WARM_EVERY = 120.0
_OFF = frozenset({"off", "false", "no"})
_TOUCH_PASSAGE = "Robin Vale settled the Acme renewal."


KEEP_WARM_FLOOR = 10.0
_ON = frozenset({"on", "true", "yes"})


def keep_warm_every(environ: Mapping[str, str] | None = None) -> float | None:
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


COVERAGE_KEYS = ("total", "embedded", "pending", "skipped", "percent", "pass", "batch_in_flight", "last_batch_at", "last_query")
REFRESH_IDLE_EVERY = 60.0
SKIPPED_EVERY = 60.0


class _Pass:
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

_embedder_state = "warming"


class _WarmComponents(Protocol):
    @property
    def search(self) -> SearchStore: ...
    @property
    def retrieval(self) -> Retrieval: ...
    @property
    def write_scope(self) -> WriteScope: ...


async def embed_batch(store: SearchStore, scope: WriteScope, batch: int = BACKGROUND_BATCH) -> int:
    todo = store.pending(batch)
    if not todo:
        await to_thread_joined(store.settle_cache)
        return 0
    vectors = await to_thread_joined(lambda: store.vectors(todo))
    async with scope.guard:
        store.fill([(p.cid, p.text, vectors[i]) for i, p in enumerate(todo)])
    return len(todo)


async def restore_cached(components: _WarmComponents, grace: float) -> None:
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
            misses, restored = misses + got.looked - landed, restored + landed
            looked_all, damaged_all = looked_all + got.looked, damaged_all + got.damaged
            _ = await _pass.refresh(store)
            if got.looked < RESTORE_SLICE:
                break
            if looked_all >= RESTORE_GIVE_UP * RESTORE_SLICE and restored * 100 < looked_all:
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
    log.info("warm-up: reranker %s loading", model)
    started = time.monotonic()
    try:
        await to_thread_joined(lambda: rerank.warm(model))
    except Exception:
        log.exception("warm-up: reranker %s failed after %.1fs; find loads it on demand", model, time.monotonic() - started)
    else:
        log.info("warm-up: reranker %s ready in %.1fs", model, time.monotonic() - started)


def rerank_models() -> list[str]:
    if SETTINGS.rerank is None:
        return []
    return [m for m in (SETTINGS.rerank_first, SETTINGS.rerank) if m is not None]


def touch(store: SearchStore, models: list[str]) -> None:
    if store.semantic() == "off":
        return
    vector = embed.warm_query(_WARM_QUERY)
    for model in models:
        if rerank.warmed(model):
            _ = rerank.score(_WARM_QUERY, [_TOUCH_PASSAGE], model)
    _ = store.vec(vector, 1, visibility=FULL)
    _ = store.lex(_WARM_QUERY, 1, visibility=FULL)


def _last_query() -> dict[str, object] | None:
    t = embed.activity.last_query
    return None if t is None else {"wait_ms": t.wait_ms, "run_ms": t.run_ms, "behind_batch": t.behind_batch}


def status(models: list[str]) -> dict[str, object]:
    parts = [str(rerank.status(models)["state"]) if models else "ready", _embedder_state]
    state = "failed" if "failed" in parts else "warming" if "warming" in parts else "ready"
    out: dict[str, object] = {"state": state, "embedder": _embedder_state}
    seen = _pass.coverage
    last = _pass.last_batch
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
    global _embedder_state  # noqa: PLW0603
    _embedder_state = "warming"
    _pass.reset()
    embed.activity.reset()


class _Progress:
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
    def __init__(self) -> None:
        self.up = self.announced = self.failing = False

    async def pass_(self, components: _WarmComponents) -> int:
        global _embedder_state  # noqa: PLW0603
        started = time.monotonic()
        if not (self.up or self.announced):
            self.announced = True
            log.info("warm-up: embedder loading")
        try:
            done = await embed_batch(components.search, components.write_scope)
            if not self.up:
                _ = await to_thread_joined(lambda: embed.embed_query(_WARM_QUERY))
                self.up = True
                _embedder_state = "ready"
                log.info("warm-up: embedder ready in %.1fs", time.monotonic() - started)
        except Exception:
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
            log.exception("search warm-up: building the index failed")
        _ = await _pass.refresh(components.search)
        for model in models:
            await warm_reranker(model)
        await restore_cached(components, GRACE if grace is None else grace)
        if components.search.pending(1):
            log.info("warm-up: embedder starts in %.0fs", SETTLE if settle is None else settle)
            await asyncio.sleep(SETTLE if settle is None else settle)
        embedder = _EmbedderLog()
        progress = _Progress()
        idle = _KeepWarm(components, models, every, clock)
        while True:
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
