from __future__ import annotations

import asyncio
import threading
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, override

import pytest

from a2kay.core.events import ChangeEvent
from a2kay.core.typed_errors import ModelBudgetExceededError
from a2kay.core.vault.layout import VaultLayout
from a2kay.services.jobs.claimed_run import ClaimedRun
from a2kay.services.jobs.claims import ClaimStore, InMemoryClaims
from a2kay.services.jobs.history import JobRunResult, RunHistoryStore
from a2kay.services.jobs.scheduler import JobScheduler
from a2kay.services.llm.budget import ModelAttempts
from a2kay.wire.models import HistorySyncResult

if TYPE_CHECKING:
    from pathlib import Path

_T0 = datetime(2026, 6, 28, 9, 0, tzinfo=UTC)


@pytest.mark.parametrize("setting", ["off", "records"])
@pytest.mark.parametrize("scheduled", [False, True])
def test_network_failure_retries_without_waiting_for_the_schedule(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, setting: str, scheduled: bool
) -> None:
    monkeypatch.setenv("A2KAY_SYNC_MERGE", setting)
    layout = _layout(tmp_path)
    _write_job(layout, "digest", schedule="6h" if scheduled else None)
    clock = [_T0]
    calls: list[dict[str, object] | None] = []

    class Spawner:
        def run(self, name: str, *, spoke_url: str, args: dict[str, object] | None = None) -> JobRunResult:
            calls.append(args)
            return JobRunResult(name, "failed" if len(calls) < 3 else "success", 1, result={"network_outage": len(calls) < 3})

    async def go() -> None:
        with RunHistoryStore.open(layout.runs_db) as history:
            scheduler = JobScheduler(layout=layout, spawner=Spawner(), history=history, spoke_url="unused", now=lambda: clock[0])
            try:
                scheduler._schedule("digest", asyncio.get_running_loop(), uris=[] if scheduled else [_change().uri])
                await scheduler.drain()
                for count, seconds in ((1, 60), (2, 120)):
                    clock[0] += timedelta(seconds=seconds - 1)
                    await scheduler.tick()
                    await scheduler.drain()
                    assert len(calls) == count
                    clock[0] += timedelta(seconds=1)
                    await scheduler.tick()
                    await scheduler.drain()
                    assert len(calls) == count + 1
                assert calls == ([None] * 3 if scheduled else [{"node_uris": [_change().uri]}] * 3)
                clock[0] += timedelta(hours=1)
                await scheduler.tick()
                await scheduler.drain()
                assert len(calls) == 3
            finally:
                scheduler.close()

    asyncio.run(go())


@pytest.mark.parametrize("setting", ["off", "records"])
@pytest.mark.parametrize("pending", [False, True])
def test_failed_six_hour_job_only_runs_early_for_pending_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, setting: str, pending: bool
) -> None:
    monkeypatch.setenv("A2KAY_SYNC_MERGE", setting)
    layout = _layout(tmp_path)
    layout.jobs_dir.mkdir(parents=True, exist_ok=True)
    (layout.jobs_dir / "digest.py").write_text(
        "__a2kay_job__ = {'name': 'digest', 'schedule': '6h', 'triggers': ['project.*']}\ndef run(ctx): return None\n"
    )
    clock = [_T0]

    class Spawner(_StubSpawner):
        @override
        def run(self, name: str, *, spoke_url: str, args: dict[str, object] | None = None) -> JobRunResult:
            result = super().run(name, spoke_url=spoke_url, args=args)
            return replace(result, status="failed" if len(self.calls) == 1 else "success")

    spawner = Spawner()

    async def go() -> None:
        with RunHistoryStore.open(layout.runs_db) as history:
            scheduler = JobScheduler(layout=layout, spawner=spawner, history=history, spoke_url="unused", now=lambda: clock[0])
            try:
                await scheduler.tick()
                await scheduler.drain()
                if pending:
                    await scheduler._handle_change(_change())
                clock[0] += timedelta(seconds=61)
                await scheduler.tick()
                await scheduler.drain()
                await scheduler.tick()
                await scheduler.drain()
                assert len(spawner.calls) == (2 if pending else 1)
                if pending:
                    assert spawner.args[-1] == {"node_uris": [_change().uri]}
                else:
                    assert "digest" not in scheduler._retry
                    clock[0] = _T0 + timedelta(hours=6)
                    await scheduler.tick()
                    await scheduler.drain()
                    assert len(spawner.calls) == 2
            finally:
                scheduler.close()

    asyncio.run(go())


@pytest.mark.parametrize("setting", ["off", "records"])
def test_backoff_doubles_caps_resets_and_ignores_skips(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, setting: str) -> None:
    monkeypatch.setenv("A2KAY_SYNC_MERGE", setting)
    layout = _layout(tmp_path)
    _write_job(layout, "digest", schedule="1s")
    clock = [_T0]
    statuses = [*(["failed"] * 9), "success", "failed", "skipped", "failed", "success", "failed"]
    delays = [60, 120, 240, 480, 960, 1920, 3600, 3600, 3600, 1, 60, 1, 120, 1]
    calls: list[str] = []

    class Spawner:
        def run(self, name: str, *, spoke_url: str, args: dict[str, object] | None = None) -> JobRunResult:
            status = statuses[len(calls)]
            calls.append(status)
            return JobRunResult(name=name, status=status, duration_ms=1)

    async def go() -> None:
        with RunHistoryStore.open(layout.runs_db) as history:
            scheduler = JobScheduler(layout=layout, spawner=Spawner(), history=history, spoke_url="unused", now=lambda: clock[0])
            try:
                await scheduler.tick()
                await scheduler.drain()
                for count, delay in enumerate(delays, start=1):
                    if delay > 1:
                        clock[0] += timedelta(seconds=delay - 1)
                        await scheduler.tick()
                        await scheduler.drain()
                        assert len(calls) == count
                        clock[0] += timedelta(seconds=1)
                    else:
                        clock[0] += timedelta(seconds=delay)
                    await scheduler.tick()
                    await scheduler.drain()
                    assert len(calls) == count + 1
                assert calls == statuses
            finally:
                scheduler.close()

    asyncio.run(go())


@pytest.mark.parametrize("setting", ["off", "records"])
@pytest.mark.parametrize("outcome", ["failed", "timed-out", "raises"])
@pytest.mark.parametrize("event_driven", [False, True])
def test_failed_dispatch_holds_and_combines_changes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    setting: str,
    outcome: str,
    event_driven: bool,
) -> None:
    monkeypatch.setenv("A2KAY_SYNC_MERGE", setting)
    layout = _layout(tmp_path)
    layout.jobs_dir.mkdir(parents=True, exist_ok=True)
    schedule = "" if event_driven else "'schedule': '1s', "
    (layout.jobs_dir / "digest.py").write_text(
        f"__a2kay_job__ = {{'name': 'digest', {schedule}'triggers': ['project.created']}}\ndef run(ctx): return None\n"
    )
    clock = [_T0]
    calls: list[dict[str, object] | None] = []

    class Spawner:
        def run(self, name: str, *, spoke_url: str, args: dict[str, object] | None = None) -> JobRunResult:
            calls.append(args)
            if len(calls) == 1 and outcome == "raises":
                message = "Zephyr confidential dispatch refused"
                raise RuntimeError(message)
            return JobRunResult(name=name, status=outcome if len(calls) == 1 else "success", duration_ms=1)

    async def go() -> None:
        with RunHistoryStore.open(layout.runs_db) as history:
            scheduler = JobScheduler(layout=layout, spawner=Spawner(), history=history, spoke_url="unused", now=lambda: clock[0])
            try:
                if event_driven:
                    await scheduler._handle_change(_change())
                else:
                    await scheduler.tick()
                await scheduler.drain()
                if outcome == "raises":
                    assert "Zephyr confidential dispatch refused" in history.wire_errors("digest")[0]
                await scheduler._handle_change(_change())
                await scheduler._handle_change(replace(_change(), uri="kay://entity/project/2"))
                await scheduler._handle_change(_change())
                for index in range(3, 1007):
                    await scheduler._handle_change(replace(_change(), uri=f"kay://entity/project/{index}"))
                await scheduler.drain()
                assert len(calls) == 1
                clock[0] += timedelta(seconds=59)
                await scheduler.tick()
                await scheduler.drain()
                assert len(calls) == 1
                clock[0] += timedelta(seconds=1)
                await scheduler.tick()
                await scheduler.drain()
                assert calls[1] == {"node_uris": [f"kay://entity/project/{index}" for index in range(1, 1001)]}
            finally:
                scheduler.close()

    asyncio.run(go())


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

    assert [c[0] for c in spawner.calls] == ["digest"]
    assert spawner.calls[0][1] == "http://spoke/mcp/"
    assert spawner.threads[0] is not threading.main_thread()
    row = history.last("digest")
    assert row is not None
    assert row.status == "success"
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
        await sched.tick()
        await asyncio.sleep(0.05)
        await sched.tick()
        release.set()
        await sched.drain()

    asyncio.run(go())
    assert spawner.calls == ["digest"]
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
        await asyncio.sleep(0.05)
        sched.on_change(_change("project", "updated"))
        await asyncio.sleep(0.05)
        release.set()
        await sched.drain()

    asyncio.run(go())
    assert spawner.calls == ["on-project", "on-project"]
    assert spawner.args == [{"node_uris": ["kay://entity/project/1"]}, {"node_uris": ["kay://entity/project/1"]}]
    history.close()


def test_a_job_is_not_triggered_by_its_own_writes_but_other_jobs_are(tmp_path: Path) -> None:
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
        (timedelta(hours=1), 1, 0),
        (timedelta(days=1), 1, 2),
        (timedelta(hours=1), 2, 2),
    ],
)
def test_a_model_job_its_daily_limit_refused_is_not_started_again_that_day(
    tmp_path: Path, ready_model_providers: None, later: timedelta, limit: int, runs: int
) -> None:
    layout = _layout(tmp_path)
    _spent_model_job(layout, limit=1)
    _set_limit(layout, limit)
    history = RunHistoryStore.open(layout.runs_db)
    spawner = _StubSpawner()

    async def go() -> None:
        sched = JobScheduler(
            layout=layout,
            spawner=spawner,
            history=history,
            spoke_url="http://spoke/mcp/",
            now=lambda: _T0 + later,
        )
        await sched.tick()
        await sched.drain()
        sched.on_change(_change("project", "updated"))
        await sched.drain()
        sched.close()

    asyncio.run(go())
    assert len(spawner.calls) == runs
    history.close()


class _ConcurrencyProbe:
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
        for _ in range(100):
            await asyncio.sleep(0.02)
            if probe.live >= 2:
                break
        assert probe.live == 2, f"expected the cap saturated, {probe.live} running"
        await asyncio.sleep(0.2)
        assert probe.peak == 2, f"cap is 2, {probe.peak} ran at once"
        release.set()
        await sched.drain()
        sched.close()

    asyncio.run(go())

    assert probe.peak == 2, "the bound must hold for the whole tick, not just its start"
    history.close()


def test_jobs_run_on_the_schedulers_own_pool_not_the_default_one(tmp_path: Path) -> None:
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
        assert await asyncio.to_thread(started.wait, 10)
        sched.stop_queued()
        release.set()
        await sched.drain()
        sched.close()

    asyncio.run(go())

    assert len(ran) == 1
    assert history.last(ran[0]) is not None
    history.close()


@pytest.mark.parametrize("name", ["read-the-call", "adopt-inbox", "file-asks"])
@pytest.mark.parametrize("outcome", ["success", "failed"])
def test_skips_retry_without_history_and_log_again_after_a_run(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, name: str, outcome: str
) -> None:
    layout = _layout(tmp_path)
    _write_job(layout, name, schedule="30s")
    _write_job(layout, "other-asks", schedule="30s")
    now = [_T0]

    class Spawner(_StubSpawner):
        @override
        def run(self, name: str, *, spoke_url: str, args: dict[str, object] | None = None) -> JobRunResult:
            return replace(super().run(name, spoke_url=spoke_url, args=args), status=outcome)

    spawner = Spawner()

    async def sync() -> HistorySyncResult:
        return HistorySyncResult(state="ok", pushed=True)

    async def go() -> None:
        claims = InMemoryClaims()
        held = await claims.take(name, "island")
        await claims.take("other-asks", "island")
        flow = ClaimedRun(claims=claims, sync=sync, registry_path=layout.registry_path, server="harbor")
        with RunHistoryStore.open(layout.runs_db) as history:
            scheduler = JobScheduler(
                layout=layout, spawner=spawner, history=history, spoke_url="http://spoke/mcp/", now=lambda: now[0], job_flow=flow
            )
            try:
                for _ in range(2):
                    await scheduler.tick()
                    await scheduler.drain()
                assert history.last(name) is None
                assert spawner.calls == []
                assert sum(f"job {name} skipped" in record.message for record in caplog.records) == 1
                assert await claims.release(held)
                await scheduler.tick()
                await scheduler.drain()
                assert history.last(name) is not None
                assert len(spawner.calls) == 1
                await claims.take(name, "island")
                now[0] += timedelta(seconds=60)
                for _ in range(2):
                    await scheduler.tick()
                    await scheduler.drain()
                assert len(spawner.calls) == 1
                assert sum(f"job {name} skipped" in record.message for record in caplog.records) == 2
                assert sum("job other-asks skipped" in record.message for record in caplog.records) == 1
            finally:
                scheduler.close()

    with caplog.at_level("INFO"):
        asyncio.run(go())


@pytest.mark.parametrize("claim", [True, False])
@pytest.mark.parametrize("setting", [None, "off", "records"])
def test_a_triggered_free_job_obeys_its_claim_declaration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, claim: bool, setting: str | None
) -> None:
    if setting is None:
        monkeypatch.delenv("A2KAY_SYNC_MERGE", raising=False)
    else:
        monkeypatch.setenv("A2KAY_SYNC_MERGE", setting)
    layout = _layout(tmp_path)
    layout.jobs_dir.mkdir(parents=True, exist_ok=True)
    job = layout.jobs_dir / "file-asks.py"
    job.write_text(
        f"__a2kay_job__ = {{'name': 'file-asks', 'triggers': ['project.*'], 'claim': {claim!r}}}\ndef run(ctx):\n    return 1\n",
        encoding="utf-8",
    )
    spawner = _StubSpawner()
    synced: list[str] = []

    async def sync() -> HistorySyncResult:
        synced.append("sync")
        return HistorySyncResult(state="ok", pushed=True)

    async def go() -> None:
        claims = InMemoryClaims()
        held = await claims.take("file-asks", "island")
        flow = ClaimedRun(claims=claims, sync=sync, registry_path=layout.registry_path, server="harbor")
        with RunHistoryStore.open(layout.runs_db) as history:
            scheduler = JobScheduler(layout=layout, spawner=spawner, history=history, spoke_url="http://spoke/mcp/", job_flow=flow)
            try:
                scheduler.on_change(_change())
                await scheduler.drain()
                assert len(spawner.calls) == (0 if claim else 1)
                assert (history.last("file-asks") is None) is claim
                assert synced == []
                if claim:
                    assert await claims.release(held)
                    await scheduler.tick()
                    await scheduler.drain()
                    assert len(spawner.calls) == (1 if setting == "records" else 0)
                    if setting != "records":
                        scheduler.on_change(_change())
                        await scheduler.drain()
                    assert len(spawner.calls) == 1
                    assert synced == ["sync", "sync"]
            finally:
                scheduler.close()

    asyncio.run(go())


@pytest.mark.parametrize("name", ["read-the-call", "write-call-minutes"])
def test_two_schedulers_take_over_only_after_the_watchers_timeout(tmp_path: Path, name: str) -> None:
    layouts = [_layout(tmp_path / server) for server in ("harbor", "island")]
    for layout in layouts:
        _write_job(layout, name, schedule="30s")
    clocks = [1_000_000.0, -50_000.0]
    store = ClaimStore()
    spawners = [_StubSpawner(), _StubSpawner()]

    async def sync() -> HistorySyncResult:
        return HistorySyncResult(state="pending", pushed=False)

    async def go() -> None:
        with RunHistoryStore.open(layouts[0].runs_db) as first_history, RunHistoryStore.open(layouts[1].runs_db) as second_history:
            histories = (first_history, second_history)
            servers = ("harbor", "island")
            schedulers = [
                JobScheduler(
                    layout=layout,
                    spawner=spawners[i],
                    history=history,
                    spoke_url="http://spoke/mcp/",
                    now=lambda: _T0,
                    job_flow=ClaimedRun(
                        claims=InMemoryClaims(store),
                        sync=sync,
                        registry_path=layout.registry_path,
                        server=server,
                        clock=lambda i=i: clocks[i],
                    ),
                )
                for i, (layout, history, server) in enumerate(zip(layouts, histories, servers, strict=True))
            ]
            try:
                await schedulers[0].tick()
                await schedulers[0].drain()
                await schedulers[1].tick()
                await schedulers[1].drain()
                clocks[1] += 599
                await schedulers[1].tick()
                await schedulers[1].drain()
                assert len(spawners[0].calls) == 1
                assert spawners[1].calls == []
                assert second_history.last(name) is None
                clocks[1] += 1
                await schedulers[1].tick()
                await schedulers[1].drain()
                assert len(spawners[1].calls) == 1
                assert second_history.last(name) is not None
                assert (await InMemoryClaims(store).list())[0].holder == "island"
            finally:
                for scheduler in schedulers:
                    scheduler.close()

    asyncio.run(go())


def test_skipped_trigger_inputs_are_deduplicated_and_bounded_until_the_next_tick(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("A2KAY_SYNC_MERGE", "records")
    layout = _layout(tmp_path)
    _write_triggered_job(layout, "file-asks", triggers="project.*")
    spawner = _StubSpawner()

    async def go() -> None:
        claims = InMemoryClaims()
        peer = await claims.take("file-asks", "island")
        flow = ClaimedRun(claims=claims, sync=None, registry_path=layout.registry_path, server="harbor")
        with RunHistoryStore.open(layout.runs_db) as history:
            scheduler = JobScheduler(layout=layout, spawner=spawner, history=history, spoke_url="http://spoke/mcp/", job_flow=flow)
            try:
                scheduler.on_change(_change())
                await scheduler.drain()
                for index in range(1, 1006):
                    scheduler.on_change(replace(_change(), uri=f"kay://entity/project/{index}"))
                await scheduler.drain()
                assert spawner.calls == []
                assert await claims.release(peer)
                await scheduler.tick()
                await scheduler.drain()
                assert spawner.args == [{"node_uris": [f"kay://entity/project/{index}" for index in range(1, 1001)]}]
                await scheduler.tick()
                await scheduler.drain()
                assert len(spawner.calls) == 1
            finally:
                scheduler.close()

    asyncio.run(go())


@pytest.mark.parametrize("setting", ["off", "records"])
def test_reactive_runs_do_not_starve_full_sweep_across_restart(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, setting: str) -> None:
    monkeypatch.setenv("A2KAY_SYNC_MERGE", setting)
    layout = _layout(tmp_path)
    _write_job(layout, "digest", schedule="30s")
    job = layout.jobs_dir / "digest.py"
    job.write_text(job.read_text().replace("'schedule': '30s'", "'schedule': '30s', 'triggers': ['project.*']"))
    clock = [_T0]
    spawner = _StubSpawner()

    async def go() -> None:
        with RunHistoryStore.open(layout.runs_db) as history:
            sched = JobScheduler(layout=layout, spawner=spawner, history=history, spoke_url="demo", now=lambda: clock[0])
            await sched.tick()
            await sched.drain()
            for second in (10, 20):
                clock[0] = _T0 + timedelta(seconds=second)
                await sched._handle_change(_change())
                await sched.drain()
            sched.close()
        with RunHistoryStore.open(layout.runs_db) as history:
            sched = JobScheduler(layout=layout, spawner=spawner, history=history, spoke_url="demo", now=lambda: clock[0])
            await sched.tick()
            await sched.drain()
            assert len(spawner.calls) == 3
            clock[0] = _T0 + timedelta(seconds=30)
            await sched.tick()
            await sched.drain()
            assert spawner.args == [None, {"node_uris": [_change().uri]}, {"node_uris": [_change().uri]}, None]
            sched.close()

    asyncio.run(go())
