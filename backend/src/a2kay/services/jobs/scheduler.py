"""In-serve job scheduler — fires time-due jobs off the event loop (job-scheduler).

A single background service, run inside the serve lifespan (see the gated serve
wiring). On each tick it discovers the vault's jobs and, for every valid job
whose ``schedule`` interval has elapsed since its last recorded run, dispatches
it through the loopback :class:`JobSpawner` — **off the event loop** (in an
executor) so the blocking subprocess never stalls the spoke. A job already in
flight is skipped until it completes (no stacked runs). Each completed run is
appended to the durable :class:`RunHistoryStore`.

**Concurrency is bounded by the scheduler's own executor**, not by the default
one. The in-flight set suppresses a job overlapping ITSELF, which says nothing
about how many DISTINCT jobs run at once — and jobs come due in batches, because
a vault whose jobs all say ``1h`` fires them on the same tick. Each dispatch is a
subprocess the runner caps at 2 GiB of address space, so an unbounded batch is a
memory event, not a slow one. Owning the pool also keeps jobs off
``asyncio.to_thread``'s shared default executor, which the evidence matcher's
backstop uses: a burst of jobs used to be able to occupy every default worker and
stall it.

The scheduler owns no autonomous trigger beyond the clock: it returns at once
when no internal spoke is bound, so a plain ``serve`` (or any CLI verb) fires
nothing.
"""

from __future__ import annotations

import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Protocol

from due_schedule import schedule_is_due

from a2kay.services.jobs.history import RUNS_KEPT_PER_JOB, RunHistoryStore
from a2kay.services.jobs.manifest import discover_all, missing_kinds
from a2kay.services.jobs.spawner import JobSpawner
from a2kay.services.jobs.triggers import jobs_for_event
from a2kay.services.llm.budget import spent_today

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Coroutine

    from a2kay.core.events import ChangeEvent, ChangeEventBus
    from a2kay.core.vault.layout import VaultLayout
    from a2kay.core.writes.leases import LeaseRegistry
    from a2kay.services.jobs.history import JobRunResult
    from a2kay.services.jobs.manifest import JobMeta

log = logging.getLogger(__name__)

_DEFAULT_TICK_SECONDS = 30.0

#: How many job subprocesses may run at once, across BOTH trigger paths.
#:
#: Two, because the cost is memory rather than CPU: ``runner._DEFAULT_MEM_BYTES``
#: gives each child a 2 GiB ``RLIMIT_AS``, deliberately generous for docling's baked
#: models, so the bound is what a host can hold rather than what it can keep busy.
#: The previous bound was the default thread pool's ``min(32, cpu + 4)``, which is
#: sized for waiting on IO and says nothing about either.
#:
#: Jobs QUEUE at this line, they are not dropped: a due job that loses the race runs
#: when a slot frees, and stays in the in-flight set meanwhile so the next tick does
#: not schedule it again. Skipping instead would let a busy vault starve one job
#: indefinitely while others cycle.
_DEFAULT_MAX_CONCURRENT_JOBS = 2

# Entities queued for one job while it runs. Past this, the job's scheduled run is the
# backstop: a queue that grows without bound is a second vault in memory.
_MAX_PENDING = 1000


def _utcnow() -> datetime:
    return datetime.now(UTC)


class _Spawner(Protocol):
    def run(self, name: str, *, spoke_url: str, args: dict[str, object] | None = ...) -> JobRunResult: ...


class _Kinds(Protocol):
    """The ontology, as much of it as dispatch needs: which kinds the vault registers."""

    def names(self) -> list[str]: ...


class _SchedulerComponents(Protocol):
    # Read-only members: `app.Components` is a frozen dataclass, so a read-write
    # protocol member is not satisfied by it (and would make the protocol invariant).
    @property
    def layout(self) -> VaultLayout: ...
    @property
    def ontology(self) -> _Kinds: ...
    @property
    def leases(self) -> LeaseRegistry: ...
    @property
    def events(self) -> ChangeEventBus: ...


class _ServeContextLike(Protocol):
    internal_url: str | None


class JobScheduler:
    """Dispatches jobs from two trigger sources sharing one overlap-suppressed core.

    - **time:** ``tick`` polls schedules and fires due jobs (factored from the
      loop so a test can drive one tick).
    - **events:** ``on_change`` (the change-bus subscriber) fires jobs whose
      ``triggers`` match a committed write.

    Both route through ``_schedule`` → ``_dispatch`` and share the single
    ``_in_flight`` set, ``_history`` handle, and ``_spawner`` — so a job with both
    a schedule and a trigger is never fired twice concurrently. The in-flight set
    is process-local; a serve process is the single dispatcher for its vault.

    An event for a job that is running is not dropped: its entity joins the job's
    pending set, and one more run takes the whole set when the current run ends. A
    bulk import is then two runs, not one process per write — and not a write the
    job never saw (job-scheduler, coalescing).
    """

    def __init__(
        self,
        *,
        layout: VaultLayout,
        spawner: _Spawner,
        history: RunHistoryStore,
        spoke_url: str,
        now: Callable[[], datetime] | None = None,
        tick_seconds: float = _DEFAULT_TICK_SECONDS,
        max_concurrent: int = _DEFAULT_MAX_CONCURRENT_JOBS,
        registered: Callable[[], Collection[str]] | None = None,
    ) -> None:
        self._layout = layout
        # The vault's kinds, asked at each dispatch because a register can add one while
        # serve runs. A job declaring a kind the vault lacks is skipped (ADR 0037).
        self._registered = registered
        self._spawner = spawner
        self._history = history
        self._spoke_url = spoke_url
        self._now = now or _utcnow
        self._tick_seconds = tick_seconds
        self._in_flight: set[str] = set()
        # Per job, the entities changed while it ran, in arrival order (a dict as an
        # ordered set). Capped: past the cap, the job's scheduled run is the backstop.
        self._pending: dict[str, dict[str, None]] = {}
        self._tasks: set[asyncio.Task[None]] = set()
        self._stopping = False
        # The cap IS this pool. A counter beside the default executor would be a second
        # thing to keep in step with `_in_flight`, and would still leave jobs competing
        # for the threads `asyncio.to_thread` hands out process-wide. Threads are created
        # on demand, so an unused scheduler costs none.
        self._executor = ThreadPoolExecutor(max_workers=max(1, max_concurrent), thread_name_prefix="a2kay-job")

    async def run_forever(self) -> None:
        """Tick, then sleep, forever — cancelled on serve shutdown."""
        while True:
            await self.tick()
            await asyncio.sleep(self._tick_seconds)

    async def tick(self) -> None:
        """Dispatch every due, not-already-running job once."""
        loop = asyncio.get_running_loop()
        now = self._now()
        registered = self._registered() if self._registered is not None else None
        for record in discover_all(self._layout.jobs_dir):
            meta = record.meta
            if not record.valid or meta is None or meta.schedule is None:
                continue
            if registered is not None and missing_kinds(meta, registered):
                continue
            name = meta.name
            if name in self._in_flight:
                continue
            # `schedule_is_due` routes interval vs cron vs invalid (never-due).
            if not schedule_is_due(meta.schedule, self._history.last_run_at(name), now):
                continue
            if self._spent(meta, now):
                continue
            self._schedule(name, loop)

    def _spent(self, meta: JobMeta, now: datetime) -> bool:
        """A model job its daily limit refused today waits for the next UTC day or a raised limit."""
        return "llm" in meta.needs and spent_today(self._layout, meta.name, now)

    def on_change(self, event: ChangeEvent) -> None:
        """Change-bus subscriber (sync): handle triggers off the write's critical path.

        Called inside the write verb (on the serve loop, under WriteGuard), so it
        only schedules the handler and returns — no discover/match/dispatch runs
        inline. A no-op when there is no running loop (not under serve).
        """
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        task = loop.create_task(self._handle_change(event))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _handle_change(self, event: ChangeEvent) -> None:
        loop = asyncio.get_running_loop()
        # Reactive triggers carry the changed entities as job args (change-events /
        # attachment-projection D4): a two-arg ``run(ctx, args)`` job reads
        # ``args["node_uris"]`` to act on exactly what changed (JSON over STDIN). A
        # one-arg ``run(ctx)`` job ignores it.
        registered = self._registered() if self._registered is not None else None
        records = discover_all(self._layout.jobs_dir)
        metas = {r.meta.name: r.meta for r in records if r.meta is not None}
        now = self._now()
        for name in jobs_for_event(records, event, registered=registered):
            # A job's own writes never re-trigger it: a job that failed and updated its failure ask
            # triggered itself about once a second (16,991 runs on 2026-11-10). Its schedule still sweeps.
            if event.principal == f"job:{name}":
                continue
            if self._spent(metas[name], now):
                continue
            self._schedule(name, loop, uris=[event.uri])

    def _schedule(self, name: str, loop: asyncio.AbstractEventLoop, *, uris: list[str] | None = None) -> None:
        """Dispatch ``name`` once off the loop; if it is running, queue ``uris`` for one more run.

        ``uris`` (the reactive path's changed entities) reach the subprocess as
        ``{"node_uris": [...]}`` over STDIN; the time-poll path passes none (no args).
        The single ``_in_flight`` set keeps a job from running twice at once.
        """
        if self._stopping:
            return
        if name in self._in_flight:
            pending = self._pending.setdefault(name, {})
            for uri in uris or ():
                if len(pending) < _MAX_PENDING:
                    pending[uri] = None
            if not pending:
                del self._pending[name]
            return
        self._in_flight.add(name)
        args: dict[str, object] | None = {"node_uris": list(uris)} if uris else None
        task = loop.create_task(self._dispatch(name, args=args))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def drain(self) -> None:
        """Await all in-flight dispatch tasks (graceful shutdown / test sync).

        Includes the ones still queued for a worker: a dispatch task exists from the
        moment it is scheduled, and awaiting it awaits the slot as well as the run.
        """
        # A run that ends with entities pending starts one more, so wait until none is left.
        while self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)

    def stop_queued(self) -> None:
        """Shutdown: no job starts from here on.

        A run holding a worker finishes (``drain`` awaits it); a job still queued for a worker is dropped.
        """
        self._stopping = True
        self._executor.shutdown(wait=False, cancel_futures=True)

    def close(self) -> None:
        """Release the job executor. Call after :meth:`drain`, never instead of it."""
        self._executor.shutdown(wait=False)

    async def _dispatch(self, name: str, *, args: dict[str, object] | None = None) -> None:
        loop = asyncio.get_running_loop()
        started = self._now()
        try:
            result = await loop.run_in_executor(self._executor, self._run_blocking, name, args)
            self._history.record(result, started_at=started, finished_at=self._now())
        except Exception:
            log.exception("scheduled job %s failed to dispatch", name)
        finally:
            self._in_flight.discard(name)
            pending = self._pending.pop(name, None)
            if pending:
                self._schedule(name, loop, uris=list(pending))

    def _run_blocking(self, name: str, args: dict[str, object] | None) -> JobRunResult:
        return self._spawner.run(name, spoke_url=self._spoke_url, args=args)


def make_job_trigger_service(
    components: _SchedulerComponents,
    *,
    tick_seconds: float = _DEFAULT_TICK_SECONDS,
) -> Callable[[_ServeContextLike], Coroutine[object, object, None]]:
    """Build the one on-serve job-trigger service registered on the App (serve-only).

    Returns ``async def service(ctx)``. It returns immediately when no internal
    spoke is bound (``ctx.internal_url is None``) — nothing to drive — so a plain
    ``serve`` and every CLI verb fire nothing. Otherwise it opens **the** durable
    run-history handle (single writer for the serve process), builds a loopback
    :class:`JobSpawner`, subscribes the scheduler's ``on_change`` to the change
    bus (event triggers), and runs the time poll loop for the lifetime of serve.
    Time and event triggers share one history handle, spawner, in-flight set and job
    executor — so the concurrency cap is over both, not one each.
    """

    async def service(ctx: _ServeContextLike) -> None:
        spoke_url = ctx.internal_url
        if spoke_url is None:
            return
        history = RunHistoryStore.open(components.layout.runs_db, keep=RUNS_KEPT_PER_JOB)
        spawner = JobSpawner(components.layout, components.leases, registered=components.ontology.names)
        scheduler = JobScheduler(
            layout=components.layout,
            spawner=spawner,
            history=history,
            spoke_url=spoke_url,
            tick_seconds=tick_seconds,
            registered=components.ontology.names,
        )
        try:
            with components.events.subscribed(scheduler.on_change):
                await scheduler.run_forever()
        finally:
            scheduler.stop_queued()
            await scheduler.drain()
            scheduler.close()
            history.close()

    return service


__all__ = ["JobScheduler", "make_job_trigger_service"]
