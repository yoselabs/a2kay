"""In-serve job scheduler — fires time-due jobs off the event loop (job-scheduler).

A single background service, run inside the serve lifespan (see the gated serve
wiring). On each tick it discovers the vault's jobs and, for every valid job
whose ``schedule`` interval has elapsed since its last recorded run, dispatches
it through the loopback :class:`JobSpawner` — **off the event loop** (in an
executor) so the blocking subprocess never stalls the spoke. A job already in
flight is skipped until it completes (no stacked runs). Each completed run is
appended to the durable :class:`RunHistoryStore`.

The scheduler owns no autonomous trigger beyond the clock: it returns at once
when no internal spoke is bound, so a plain ``serve`` (or any CLI verb) fires
nothing.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Protocol

from a2kay.services.jobs.history import RunHistoryStore
from a2kay.services.jobs.manifest import discover
from a2kay.services.jobs.schedule import schedule_is_due
from a2kay.services.jobs.spawner import JobSpawner
from a2kay.services.jobs.triggers import jobs_for_event

if TYPE_CHECKING:
    from collections.abc import Callable

    from a2kay.core.events import ChangeEvent, ChangeEventBus
    from a2kay.core.layout import VaultLayout
    from a2kay.core.leases import LeaseRegistry
    from a2kay.services.jobs.runner import JobRunResult

log = logging.getLogger(__name__)

_DEFAULT_TICK_SECONDS = 30.0


def _utcnow() -> datetime:
    return datetime.now(UTC)


class _Spawner(Protocol):
    def run(self, name: str, *, spoke_url: str, args: dict[str, Any] | None = ...) -> JobRunResult: ...


class _SchedulerComponents(Protocol):
    # Read-only members: `app.Components` is a frozen dataclass, so a read-write
    # protocol member is not satisfied by it (and would make the protocol invariant).
    @property
    def layout(self) -> VaultLayout: ...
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
    ) -> None:
        self._layout = layout
        self._spawner = spawner
        self._history = history
        self._spoke_url = spoke_url
        self._now = now or _utcnow
        self._tick_seconds = tick_seconds
        self._in_flight: set[str] = set()
        self._tasks: set[asyncio.Task[None]] = set()

    async def run_forever(self) -> None:
        """Tick, then sleep, forever — cancelled on serve shutdown."""
        while True:
            await self.tick()
            await asyncio.sleep(self._tick_seconds)

    async def tick(self) -> None:
        """Dispatch every due, not-already-running job once."""
        loop = asyncio.get_running_loop()
        now = self._now()
        for record in discover(self._layout.jobs_dir):
            meta = record.meta
            if not record.valid or meta is None or meta.schedule is None:
                continue
            name = meta.name
            if name in self._in_flight:
                continue
            # `schedule_is_due` routes interval vs cron vs invalid (never-due).
            if not schedule_is_due(meta.schedule, self._history.last_run_at(name), now):
                continue
            self._schedule(name, loop)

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
        # Reactive triggers carry the changed node's uri as job args (change-events
        # / attachment-projection D4): a two-arg ``run(ctx, args)`` job reads
        # ``args["node_uri"]`` to act on exactly the entity that changed (JSON over
        # STDIN, well under 64 KiB). A one-arg ``run(ctx)`` job ignores it.
        args = {"node_uri": event.uri}
        for name in jobs_for_event(discover(self._layout.jobs_dir), event):
            self._schedule(name, loop, args=args)

    def _schedule(self, name: str, loop: asyncio.AbstractEventLoop, *, args: dict[str, Any] | None = None) -> None:
        """Dispatch ``name`` once off the loop, unless it is already in flight.

        ``args`` (the reactive path's changed ``node_uri``) is threaded to the
        subprocess over STDIN; the time-poll path passes ``None`` (no args). The
        single ``_in_flight`` set de-dupes a concurrent reactive+backstop fire.
        """
        if name in self._in_flight:
            return
        self._in_flight.add(name)
        task = loop.create_task(self._dispatch(name, args=args))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def drain(self) -> None:
        """Await all in-flight dispatch tasks (graceful shutdown / test sync)."""
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)

    async def _dispatch(self, name: str, *, args: dict[str, Any] | None = None) -> None:
        loop = asyncio.get_running_loop()
        started = self._now()
        try:
            result = await loop.run_in_executor(None, self._run_blocking, name, args)
            self._history.record(result, started_at=started, finished_at=self._now())
        except Exception:
            log.exception("scheduled job %s failed to dispatch", name)
        finally:
            self._in_flight.discard(name)

    def _run_blocking(self, name: str, args: dict[str, Any] | None) -> JobRunResult:
        return self._spawner.run(name, spoke_url=self._spoke_url, args=args)


def make_job_trigger_service(
    components: _SchedulerComponents,
    *,
    tick_seconds: float = _DEFAULT_TICK_SECONDS,
) -> Callable[[_ServeContextLike], object]:
    """Build the one on-serve job-trigger service registered on the App (serve-only).

    Returns ``async def service(ctx)``. It returns immediately when no internal
    spoke is bound (``ctx.internal_url is None``) — nothing to drive — so a plain
    ``serve`` and every CLI verb fire nothing. Otherwise it opens **the** durable
    run-history handle (single writer for the serve process), builds a loopback
    :class:`JobSpawner`, subscribes the scheduler's ``on_change`` to the change
    bus (event triggers), and runs the time poll loop for the lifetime of serve.
    Time and event triggers share one history handle, spawner, and in-flight set.
    """

    async def service(ctx: _ServeContextLike) -> None:
        spoke_url = ctx.internal_url
        if spoke_url is None:
            return
        history = RunHistoryStore.open(components.layout.runs_db)
        spawner = JobSpawner(components.layout, components.leases)
        scheduler = JobScheduler(
            layout=components.layout,
            spawner=spawner,
            history=history,
            spoke_url=spoke_url,
            tick_seconds=tick_seconds,
        )
        unsubscribe = components.events.subscribe(scheduler.on_change)
        try:
            await scheduler.run_forever()
        finally:
            unsubscribe()
            await scheduler.drain()
            history.close()

    return service


__all__ = ["JobScheduler", "make_job_trigger_service"]
