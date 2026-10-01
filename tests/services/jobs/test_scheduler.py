"""JobScheduler — one tick drives due jobs off-loop, overlap-suppressed (job-scheduler).

These tests drive a single ``tick`` with a fake clock and a stub spawner (no real
spoke, no subprocess). They assert dispatch routing, overlap suppression, the
no-spoke inert path, off-loop execution, and durable recording.
"""

from __future__ import annotations

import asyncio
import threading
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import TYPE_CHECKING

from a2kay.core.events import ChangeEvent, ChangeEventBus
from a2kay.core.layout import VaultLayout
from a2kay.core.leases import LeaseRegistry
from a2kay.services.jobs.history import RunHistoryStore
from a2kay.services.jobs.runner import JobRunResult
from a2kay.services.jobs.scheduler import JobScheduler, make_job_trigger_service

if TYPE_CHECKING:
    from pathlib import Path

_T0 = datetime(2026, 6, 28, 9, 0, tzinfo=UTC)


def _change(type_: str = "project", op: str = "created") -> ChangeEvent:
    return ChangeEvent(
        type_=type_,
        id="1",
        uri=f"kay://entity/{type_}/1",
        op=op,  # type: ignore[arg-type]
        instance="kay-test",
        at=_T0,
    )


def _layout(tmp_path: Path) -> VaultLayout:
    return VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")


def _write_job(layout: VaultLayout, name: str, *, schedule: str | None) -> None:
    layout.jobs_dir.mkdir(parents=True, exist_ok=True)
    meta = f"{{'name': {name!r}, 'schedule': {schedule!r}}}" if schedule else f"{{'name': {name!r}}}"
    (layout.jobs_dir / f"{name}.py").write_text(f"__a2kay_job__ = {meta}\ndef run(ctx):\n    return 1\n", encoding="utf-8")


class _StubSpawner:
    """Records each run (name, spoke_url, args, thread) and returns a canned result."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.args: list[dict | None] = []
        self.threads: list[threading.Thread] = []

    def run(self, name: str, *, spoke_url: str, args: dict | None = None) -> JobRunResult:
        self.calls.append((name, spoke_url))
        self.args.append(args)
        self.threads.append(threading.current_thread())
        return JobRunResult(name=name, status="success", duration_ms=1, result={"ran": name})


def test_due_job_is_dispatched_once_off_loop_and_recorded(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    _write_job(layout, "digest", schedule="30s")
    history = RunHistoryStore.open(layout.runs_db)
    spawner = _StubSpawner()

    async def go() -> None:
        sched = JobScheduler(layout=layout, spawner=spawner, history=history, spoke_url="http://spoke/mcp/", now=lambda: _T0)
        await sched.tick()
        await sched.drain()

    asyncio.run(go())

    assert [c[0] for c in spawner.calls] == ["digest"]  # dispatched exactly once
    assert spawner.calls[0][1] == "http://spoke/mcp/"  # spoke path injected
    assert spawner.threads[0] is not threading.main_thread()  # ran off the event loop
    row = history.last("digest")
    assert row is not None
    assert row.status == "success"  # outcome recorded durably
    history.close()


def test_job_without_a_schedule_is_never_dispatched(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    _write_job(layout, "manual", schedule=None)
    history = RunHistoryStore.open(layout.runs_db)
    spawner = _StubSpawner()

    async def go() -> None:
        sched = JobScheduler(layout=layout, spawner=spawner, history=history, spoke_url="http://spoke/mcp/", now=lambda: _T0)
        await sched.tick()
        await sched.drain()

    asyncio.run(go())
    assert spawner.calls == []
    history.close()


def test_already_running_job_is_not_double_fired(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    _write_job(layout, "digest", schedule="30s")
    history = RunHistoryStore.open(layout.runs_db)
    release = threading.Event()

    class _Blocking:
        def __init__(self) -> None:
            self.calls: list[str] = []

        def run(self, name: str, *, spoke_url: str, args: dict | None = None) -> JobRunResult:
            del args
            self.calls.append(name)
            release.wait(timeout=2)
            return JobRunResult(name=name, status="success", duration_ms=1)

    spawner = _Blocking()

    async def go() -> None:
        sched = JobScheduler(layout=layout, spawner=spawner, history=history, spoke_url="http://spoke/mcp/", now=lambda: _T0)
        await sched.tick()  # dispatches digest; it blocks in the executor
        await asyncio.sleep(0.05)
        await sched.tick()  # digest still in-flight → skipped, not stacked
        release.set()
        await sched.drain()

    asyncio.run(go())
    assert spawner.calls == ["digest"]  # fired once despite two due ticks
    history.close()


def test_service_is_inert_without_an_internal_spoke(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    _write_job(layout, "digest", schedule="30s")
    components = SimpleNamespace(layout=layout, leases=LeaseRegistry(), events=ChangeEventBus())
    service = make_job_trigger_service(components)

    # internal_url is None → the service returns at once (no loop, no dispatch).
    asyncio.run(service(SimpleNamespace(internal_url=None)))

    history = RunHistoryStore.open(layout.runs_db)
    assert history.last("digest") is None  # nothing fired, nothing recorded
    history.close()


def _write_triggered_job(layout: VaultLayout, name: str, *, triggers: str) -> None:
    layout.jobs_dir.mkdir(parents=True, exist_ok=True)
    meta = f"{{'name': {name!r}, 'triggers': [{triggers!r}]}}"
    (layout.jobs_dir / f"{name}.py").write_text(f"__a2kay_job__ = {meta}\ndef run(ctx):\n    return 1\n", encoding="utf-8")


def test_matching_event_fires_job_once_off_loop_and_records(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    _write_triggered_job(layout, "on-project", triggers="project.created")
    history = RunHistoryStore.open(layout.runs_db)
    spawner = _StubSpawner()

    async def go() -> None:
        sched = JobScheduler(layout=layout, spawner=spawner, history=history, spoke_url="http://spoke/mcp/", now=lambda: _T0)
        sched.on_change(_change("project", "created"))
        await asyncio.sleep(0.05)  # let on_change's scheduled handler run
        await sched.drain()

    asyncio.run(go())
    assert [c[0] for c in spawner.calls] == ["on-project"]
    assert spawner.threads[0] is not threading.main_thread()  # ran off the loop
    row = history.last("on-project")
    assert row is not None and row.status == "success"
    history.close()


def test_reactive_trigger_threads_changed_node_uri_as_args(tmp_path: Path) -> None:
    """attachment-projection D4: a reactive fire passes the changed node uri as args
    (so a two-arg projection job acts on exactly the entity that changed)."""
    layout = _layout(tmp_path)
    _write_triggered_job(layout, "on-artifact", triggers="artifact.created")
    history = RunHistoryStore.open(layout.runs_db)
    spawner = _StubSpawner()

    async def go() -> None:
        sched = JobScheduler(layout=layout, spawner=spawner, history=history, spoke_url="http://spoke/mcp/", now=lambda: _T0)
        sched.on_change(_change("artifact", "created"))
        await asyncio.sleep(0.05)
        await sched.drain()

    asyncio.run(go())
    assert [c[0] for c in spawner.calls] == ["on-artifact"]
    assert spawner.args == [{"node_uris": ["kay://entity/artifact/1"]}]
    history.close()


def test_scheduled_backstop_passes_no_args(tmp_path: Path) -> None:
    """The time-poll (backstop) path passes None args — the job sweeps ctx.graph.pending()."""
    layout = _layout(tmp_path)
    _write_job(layout, "sweep", schedule="30s")
    history = RunHistoryStore.open(layout.runs_db)
    spawner = _StubSpawner()

    async def go() -> None:
        sched = JobScheduler(layout=layout, spawner=spawner, history=history, spoke_url="http://spoke/mcp/", now=lambda: _T0)
        await sched.tick()
        await sched.drain()

    asyncio.run(go())
    assert spawner.args == [None]
    history.close()


def test_non_matching_event_fires_nothing(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    _write_triggered_job(layout, "on-task", triggers="task.created")
    history = RunHistoryStore.open(layout.runs_db)
    spawner = _StubSpawner()

    async def go() -> None:
        sched = JobScheduler(layout=layout, spawner=spawner, history=history, spoke_url="http://spoke/mcp/", now=lambda: _T0)
        sched.on_change(_change("project", "created"))
        await asyncio.sleep(0.05)
        await sched.drain()

    asyncio.run(go())
    assert spawner.calls == []
    history.close()


def test_an_event_during_a_run_queues_one_more_run(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    _write_triggered_job(layout, "on-project", triggers="project.*")
    history = RunHistoryStore.open(layout.runs_db)
    release = threading.Event()

    class _Blocking:
        def __init__(self) -> None:
            self.calls: list[str] = []
            self.args: list[dict | None] = []

        def run(self, name: str, *, spoke_url: str, args: dict | None = None) -> JobRunResult:
            self.calls.append(name)
            self.args.append(args)
            release.wait(timeout=2)
            return JobRunResult(name=name, status="success", duration_ms=1)

    spawner = _Blocking()

    async def go() -> None:
        sched = JobScheduler(layout=layout, spawner=spawner, history=history, spoke_url="http://spoke/mcp/", now=lambda: _T0)
        sched.on_change(_change("project", "created"))
        await asyncio.sleep(0.05)  # first dispatch is now blocked in the executor
        sched.on_change(_change("project", "updated"))  # the job is running: queued, not dropped
        await asyncio.sleep(0.05)
        release.set()
        await sched.drain()

    asyncio.run(go())
    # Never two at once; the change made during the run is handled by one more run.
    assert spawner.calls == ["on-project", "on-project"]
    assert spawner.args == [{"node_uris": ["kay://entity/project/1"]}, {"node_uris": ["kay://entity/project/1"]}]
    history.close()


class _ConcurrencyProbe:
    """Records the high-water mark of jobs running at once, and holds them there.

    Each run blocks until ``release`` is set, so every dispatch that gets a worker is
    still holding it when the next one tries — which is what makes the peak the real
    bound and not a scheduling accident.
    """

    def __init__(self, release: threading.Event) -> None:
        self._release = release
        self._lock = threading.Lock()
        self.live = 0
        self.peak = 0

    def run(self, name: str, *, spoke_url: str, args: dict | None = None) -> JobRunResult:
        del spoke_url, args
        with self._lock:
            self.live += 1
            self.peak = max(self.peak, self.live)
        self._release.wait(timeout=10)
        with self._lock:
            self.live -= 1
        return JobRunResult(name=name, status="success", duration_ms=1, result=None)


def test_six_due_jobs_never_exceed_the_concurrency_cap(tmp_path: Path) -> None:
    """Six distinct jobs coming due on one tick is the ordinary case, not a pathology:
    a vault whose jobs all say `1h` fires them together. Each is a subprocess the runner
    caps at 2 GiB of address space (a2kay-atf)."""
    layout = _layout(tmp_path)
    for i in range(6):
        _write_job(layout, f"job{i}", schedule="30s")
    history = RunHistoryStore.open(layout.runs_db)
    release = threading.Event()
    probe = _ConcurrencyProbe(release)

    async def go() -> None:
        sched = JobScheduler(
            layout=layout, spawner=probe, history=history, spoke_url="http://spoke/mcp/", now=lambda: _T0, max_concurrent=2
        )
        await sched.tick()
        # Let the cap saturate — `await`, because the dispatch tasks only start when the
        # loop yields, and a blocking wait here would deadlock against them.
        for _ in range(100):
            await asyncio.sleep(0.02)
            if probe.live >= 2:
                break
        assert probe.live == 2, f"expected the cap saturated, {probe.live} running"
        # Give any third dispatch a chance to slip through before declaring the bound.
        await asyncio.sleep(0.2)
        assert probe.peak == 2, f"cap is 2, {probe.peak} ran at once"
        release.set()
        await sched.drain()
        sched.close()

    asyncio.run(go())

    assert probe.peak == 2, "the bound must hold for the whole tick, not just its start"
    history.close()


def test_a_job_that_waits_for_a_slot_still_runs(tmp_path: Path) -> None:
    """Queued, not dropped. Skipping a job that lost the race would let a busy vault
    starve one indefinitely while the others cycle."""
    layout = _layout(tmp_path)
    for i in range(5):
        _write_job(layout, f"job{i}", schedule="30s")
    history = RunHistoryStore.open(layout.runs_db)
    release = threading.Event()
    release.set()  # never block — every dispatch completes at once
    probe = _ConcurrencyProbe(release)

    async def go() -> None:
        sched = JobScheduler(
            layout=layout, spawner=probe, history=history, spoke_url="http://spoke/mcp/", now=lambda: _T0, max_concurrent=1
        )
        await sched.tick()
        await sched.drain()
        sched.close()

    asyncio.run(go())

    assert probe.peak == 1
    assert all(history.last(f"job{i}") is not None for i in range(5)), "every due job ran, one at a time"
    history.close()


def test_jobs_run_on_the_schedulers_own_pool_not_the_default_one(tmp_path: Path) -> None:
    """`asyncio.to_thread` hands out the default executor's threads, and the evidence
    matcher's backstop uses it. A job burst must not be able to occupy those."""
    layout = _layout(tmp_path)
    _write_job(layout, "digest", schedule="30s")
    history = RunHistoryStore.open(layout.runs_db)
    spawner = _StubSpawner()

    async def go() -> None:
        sched = JobScheduler(layout=layout, spawner=spawner, history=history, spoke_url="http://spoke/mcp/", now=lambda: _T0)
        await sched.tick()
        await sched.drain()
        sched.close()

    asyncio.run(go())

    assert spawner.threads[0].name.startswith("a2kay-job")
    history.close()


def test_a_burst_during_a_run_coalesces_into_one_run(tmp_path: Path) -> None:
    """job-scheduler: reactive runs coalesce per job — 200 writes, two runs, every uri handled."""
    layout = _layout(tmp_path)
    _write_triggered_job(layout, "on-artifact", triggers="artifact.created")
    history = RunHistoryStore.open(layout.runs_db)
    release = threading.Event()
    seen: list[dict | None] = []

    class _Blocking:
        def run(self, name: str, *, spoke_url: str, args: dict | None = None) -> JobRunResult:
            seen.append(args)
            release.wait(timeout=2)
            return JobRunResult(name=name, status="success", duration_ms=1)

    def _artifact(i: int) -> ChangeEvent:
        return ChangeEvent(type_="artifact", id=str(i), uri=f"kay://entity/artifact/{i}", op="created", instance="kay-test", at=_T0)

    async def go() -> None:
        sched = JobScheduler(layout=layout, spawner=_Blocking(), history=history, spoke_url="http://spoke/mcp/", now=lambda: _T0)
        sched.on_change(_artifact(0))
        await asyncio.sleep(0.05)
        for i in range(1, 201):
            sched.on_change(_artifact(i))
        await asyncio.sleep(0.1)
        release.set()
        await sched.drain()
        await asyncio.sleep(0.05)
        await sched.drain()

    asyncio.run(go())
    assert len(seen) == 2
    assert seen[0] == {"node_uris": ["kay://entity/artifact/0"]}
    assert seen[1] is not None
    assert sorted(seen[1]["node_uris"]) == sorted(f"kay://entity/artifact/{i}" for i in range(1, 201))
    history.close()
