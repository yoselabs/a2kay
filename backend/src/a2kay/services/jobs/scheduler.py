from __future__ import annotations

import asyncio
import logging
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Protocol

from due_schedule import schedule_is_due

from a2kay.core.vault.merge_switch import record_merge_on
from a2kay.services.jobs.capability import JobCapability
from a2kay.services.jobs.claimed_run import ClaimedRun
from a2kay.services.jobs.claims import InMemoryClaims
from a2kay.services.jobs.history import RUNS_KEPT_PER_JOB, RunHistoryStore
from a2kay.services.jobs.manifest import discover_all, missing_kinds
from a2kay.services.jobs.outages import network_run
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

_DEFAULT_MAX_CONCURRENT_JOBS = 2

_MAX_PENDING = 1000


def _utcnow() -> datetime:
    return datetime.now(UTC)


class _Spawner(Protocol):
    def run(self, name: str, *, spoke_url: str, args: dict[str, object] | None = ...) -> JobRunResult: ...


class _Kinds(Protocol):
    def names(self) -> list[str]: ...


class _SchedulerComponents(Protocol):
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
        job_flow: ClaimedRun | None = None,
        capability: JobCapability | None = None,
    ) -> None:
        self._layout = layout
        self._registered = registered
        self._job_flow = (
            job_flow if job_flow is not None else ClaimedRun(claims=InMemoryClaims(), sync=None, registry_path=layout.registry_path)
        )
        self._logged_skips: set[tuple[str, str | None]] = set()
        self._spawner = spawner
        self._history = history
        self._spoke_url = spoke_url
        self._now = now or _utcnow
        self._capability = capability or JobCapability(layout.registry_path, now=self._now)
        self._tick_seconds = tick_seconds
        self._in_flight: set[str] = set()
        self._pending: dict[str, dict[str, None]] = {}
        self._retry: set[str] = set()
        self._network_retry: set[str] = set()
        self._failures: dict[str, int] = {}
        self._held_until: dict[str, datetime] = {}
        self._tasks: set[asyncio.Task[None]] = set()
        self._stopping = False
        self._executor = ThreadPoolExecutor(max_workers=max(1, max_concurrent), thread_name_prefix="a2kay-job")

    async def run_forever(self) -> None:
        while True:
            await self.tick()
            await asyncio.sleep(self._tick_seconds)

    async def tick(self) -> None:
        loop = asyncio.get_running_loop()
        now = self._now()
        registered = self._registered() if self._registered is not None else None
        for record in discover_all(self._layout.jobs_dir):
            meta = record.meta
            if not record.valid or meta is None:
                continue
            if registered is not None and missing_kinds(meta, registered):
                continue
            name = meta.name
            if name in self._in_flight:
                continue
            if self._held(name, now):
                continue
            if (
                not (name in self._held_until and name in self._pending)
                and name not in self._network_retry
                and not (record_merge_on() and name in self._retry)
                and (meta.schedule is None or not schedule_is_due(meta.schedule, self._history.last_full_run_at(name), now))
            ):
                continue
            if self._spent(meta, now):
                continue
            if not await asyncio.to_thread(self._capable, meta):
                continue
            self._retry.discard(name)
            self._schedule(name, loop)

    def _spent(self, meta: JobMeta, now: datetime) -> bool:
        return "llm" in meta.needs and spent_today(self._layout, meta.name, now)

    def _capable(self, meta: JobMeta) -> bool:
        return "llm" not in meta.needs or self._capability.refusal(meta.llm_provider) is None

    def _held(self, name: str, now: datetime) -> bool:
        until = self._held_until.get(name)
        return until is not None and now < until

    def _failed(self, name: str, uris: list[str]) -> None:
        count = min(self._failures.get(name, 0) + 1, 7)
        self._failures[name] = count
        self._held_until[name] = self._now() + timedelta(seconds=min(60 * 2 ** (count - 1), 3600))
        if uris or name in self._pending:
            self._retain_for_retry(name, uris)

    def on_change(self, event: ChangeEvent) -> None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        task = loop.create_task(self._handle_change(event))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _handle_change(self, event: ChangeEvent) -> None:
        loop = asyncio.get_running_loop()
        registered = self._registered() if self._registered is not None else None
        records = discover_all(self._layout.jobs_dir)
        metas = {r.meta.name: r.meta for r in records if r.meta is not None}
        now = self._now()
        for name in jobs_for_event(records, event, registered=registered):
            if event.principal == f"job:{name}":
                continue
            if not await asyncio.to_thread(self._capable, metas[name]):
                continue
            if self._held(name, now):
                self._schedule(name, loop, uris=[event.uri])
                continue
            if self._spent(metas[name], now) and not (record_merge_on() and name in self._retry):
                continue
            self._schedule(name, loop, uris=[event.uri])

    def _schedule(self, name: str, loop: asyncio.AbstractEventLoop, *, uris: list[str] | None = None) -> None:
        if self._stopping:
            return
        if record_merge_on() or name in self._in_flight or name in self._held_until:
            pending = self._pending.setdefault(name, {})
            for uri in uris or ():
                if len(pending) < _MAX_PENDING:
                    pending[uri] = None
            if not pending:
                del self._pending[name]
            if self._held(name, self._now()) or name in self._in_flight or (record_merge_on() and name in self._retry):
                return
            uris = list(self._pending.pop(name, {}))
        self._in_flight.add(name)
        task = loop.create_task(self._dispatch(name, uris=uris or []))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def drain(self) -> None:
        while self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)

    def stop_queued(self) -> None:
        self._stopping = True
        self._executor.shutdown(wait=False, cancel_futures=True)

    def close(self) -> None:
        self._executor.shutdown(wait=False)

    async def _dispatch(self, name: str, *, uris: list[str]) -> None:
        loop = asyncio.get_running_loop()
        started = self._now()
        meta: JobMeta | None = None

        async def run() -> JobRunResult:
            args: dict[str, object] | None = {"node_uris": uris} if uris else None
            return await loop.run_in_executor(self._executor, self._run_blocking, name, args)

        try:
            meta = next(r.meta for r in discover_all(self._layout.jobs_dir) if r.meta is not None and r.meta.name == name)
            if not await asyncio.to_thread(self._capable, meta):
                return
            result = await self._job_flow.run(meta, run, watch=True)
            self._outcome(result, uris=uris, started=started)
        except Exception:
            self._network_retry.discard(name)
            self._failed(name, uris)
            self._history.record_wire_error(name, traceback.format_exc())
            log.exception(
                "scheduled job %s failed to dispatch; the owner should inspect its local job status",
                name,
                exc_info=RuntimeError("details withheld"),
            )
        finally:
            self._in_flight.discard(name)
            if not self._held(name, self._now()) and not (record_merge_on() and name in self._retry) and name in self._pending:
                if record_merge_on() and meta is not None and self._spent(meta, self._now()):
                    self._retry.add(name)
                else:
                    self._schedule(name, loop, uris=list(self._pending.pop(name)))

    def _outcome(self, result: JobRunResult, *, uris: list[str], started: datetime) -> None:
        name = result.name
        if result.status in {"failed", "timed-out"}:
            self._failed(name, uris)
            if network_run(result.result):
                self._network_retry.add(name)
            else:
                self._network_retry.discard(name)
        elif result.status == "success":
            self._failures.pop(name, None)
            self._held_until.pop(name, None)
            self._network_retry.discard(name)
        if record_merge_on() and result.status == "skipped":
            self._retain_for_retry(name, uris)
        self._record_result(result, started=started, full_run=not uris)

    def _retain_for_retry(self, name: str, uris: list[str]) -> None:
        pending = dict.fromkeys(uris)
        for uri in self._pending.pop(name, {}):
            if len(pending) < _MAX_PENDING:
                pending[uri] = None
        if pending:
            self._pending[name] = pending
        self._retry.add(name)

    def _record_result(self, result: JobRunResult, *, started: datetime, full_run: bool) -> None:
        name = result.name
        if result.status == "skipped":
            key = (name, result.error)
            if key not in self._logged_skips:
                log.info("scheduled job %s skipped; the owner should inspect its local job status", name)
                self._logged_skips.add(key)
        else:
            self._logged_skips = {key for key in self._logged_skips if key[0] != name}
            self._history.record(result, started_at=started, finished_at=self._now(), full_run=full_run)

    def _run_blocking(self, name: str, args: dict[str, object] | None) -> JobRunResult:
        return self._spawner.run(name, spoke_url=self._spoke_url, args=args)


def make_job_trigger_service(
    components: _SchedulerComponents,
    *,
    tick_seconds: float = _DEFAULT_TICK_SECONDS,
    job_flow: ClaimedRun | None = None,
) -> Callable[[_ServeContextLike], Coroutine[object, object, None]]:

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
            job_flow=job_flow,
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
