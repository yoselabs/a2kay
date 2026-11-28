"""JobScheduler — one tick drives due jobs off-loop, overlap-suppressed (job-scheduler).

These tests drive a single ``tick`` with a fake clock and a stub spawner (no real
spoke, no subprocess). They assert dispatch routing, overlap suppression, the
no-spoke inert path, off-loop execution, and durable recording.
"""

from __future__ import annotations

import asyncio
import threading
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest

from a2kay.core.events import ChangeEvent
from a2kay.core.layout import VaultLayout
from a2kay.core.typed_errors import ModelBudgetExceededError
from a2kay.services.jobs.history import RunHistoryStore
from a2kay.services.jobs.runner import JobRunResult
from a2kay.services.jobs.scheduler import JobScheduler
from a2kay.services.llm.budget import ModelAttempts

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


def _write_triggered_job(layout: VaultLayout, name: str, *, triggers: str) -> None:
    layout.jobs_dir.mkdir(parents=True, exist_ok=True)
    meta = f"{{'name': {name!r}, 'triggers': [{triggers!r}]}}"
    (layout.jobs_dir / f"{name}.py").write_text(f"__a2kay_job__ = {meta}\ndef run(ctx):\n    return 1\n", encoding="utf-8")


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


def test_a_job_is_not_triggered_by_its_own_writes_but_other_jobs_are(tmp_path: Path) -> None:
    """match-evidence updates its failure ask on each failure and triggers on every update: 16,991 runs on 2026-11-10."""
    layout = _layout(tmp_path)
    _write_triggered_job(layout, "on-project", triggers="project.*")
    _write_triggered_job(layout, "also-on-project", triggers="project.*")
    history = RunHistoryStore.open(layout.runs_db)
    spawner = _StubSpawner()

    async def go() -> None:
        sched = JobScheduler(layout=layout, spawner=spawner, history=history, spoke_url="http://spoke/mcp/", now=lambda: _T0)
        sched.on_change(replace(_change("project", "updated"), principal="job:on-project"))
        await sched.drain()

    asyncio.run(go())
    assert [name for name, _ in spawner.calls] == ["also-on-project"]
    history.close()


def _spent_model_job(layout: VaultLayout, *, limit: int) -> None:
    """A model job on a schedule and a trigger, whose daily limit refused it at _T0."""
    layout.jobs_dir.mkdir(parents=True, exist_ok=True)
    meta = "{'name': 'minutes', 'needs': ['llm'], 'schedule': '30s', 'triggers': ['project.*']}"
    (layout.jobs_dir / "minutes.py").write_text(f"__a2kay_job__ = {meta}\ndef run(ctx):\n    return 1\n", encoding="utf-8")
    _set_limit(layout, limit)
    attempts = ModelAttempts(layout.runs_db, clock=lambda: _T0)
    for _ in range(limit):
        attempts.reserve("minutes", limit)
    with pytest.raises(ModelBudgetExceededError):
        attempts.reserve("minutes", limit)


def _set_limit(layout: VaultLayout, limit: int) -> None:
    layout.registry_path.parent.mkdir(parents=True, exist_ok=True)
    layout.registry_path.write_text(f"llm:\n  daily_attempt_limits:\n    minutes: {limit}\n", encoding="utf-8")


@pytest.mark.parametrize(
    ("later", "limit", "runs"),
    [
        (timedelta(hours=1), 1, 0),  # the same UTC day: neither the clock nor a write starts it
        (timedelta(days=1), 1, 2),  # a new UTC day has a new allowance
        (timedelta(hours=1), 2, 2),  # the owner raised the limit
    ],
)
def test_a_model_job_its_daily_limit_refused_is_not_started_again_that_day(tmp_path: Path, later: timedelta, limit: int, runs: int) -> None:
    """write-call-minutes, refused for want of a limit, still ran every minute: 775 runs on 2026-11-11 (a2kay-ypd8)."""
    layout = _layout(tmp_path)
    _spent_model_job(layout, limit=1)
    _set_limit(layout, limit)
    history = RunHistoryStore.open(layout.runs_db)
    spawner = _StubSpawner()

    async def go() -> None:
        sched = JobScheduler(layout=layout, spawner=spawner, history=history, spoke_url="http://spoke/mcp/", now=lambda: _T0 + later)
        await sched.tick()
        await sched.drain()
        sched.on_change(_change("project", "updated"))
        await sched.drain()
        sched.close()

    asyncio.run(go())
    assert len(spawner.calls) == runs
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


def test_stopping_lets_the_running_job_finish_and_never_starts_the_queued_ones(tmp_path: Path) -> None:
    """Shutdown drains what is running; a job waiting for a worker is dropped, not started (a serve stop took 8 s over 7 queued jobs)."""
    layout = _layout(tmp_path)
    for name in ("alpha", "beta", "gamma"):
        _write_job(layout, name, schedule="30s")
    history = RunHistoryStore.open(layout.runs_db)
    started = threading.Event()
    release = threading.Event()
    ran: list[str] = []

    class _Slow:
        def run(self, name: str, *, spoke_url: str, args: dict | None = None) -> JobRunResult:
            ran.append(name)
            started.set()
            assert release.wait(10)
            return JobRunResult(name=name, status="success", duration_ms=1, result={})

    async def go() -> None:
        sched = JobScheduler(
            layout=layout, spawner=_Slow(), history=history, spoke_url="http://spoke/mcp/", now=lambda: _T0, max_concurrent=1
        )
        await sched.tick()
        assert await asyncio.to_thread(started.wait, 10)  # one holds the only worker; two wait
        sched.stop_queued()
        release.set()
        await sched.drain()
        sched.close()

    asyncio.run(go())

    assert len(ran) == 1  # the running job finished; the two queued never started
    assert history.last(ran[0]) is not None
    history.close()
