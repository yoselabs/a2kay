from __future__ import annotations

import asyncio
import sqlite3
from contextlib import nullcontext
from typing import TYPE_CHECKING, override

import git_porcelain as git
import pytest
from any_llm.select import DEFAULT_PROVIDER

from a2kay.core.typed_errors import DerivedStoreDamagedError
from a2kay.services.jobs.claimed_run import ClaimedRun, calls_agent, server_name
from a2kay.services.jobs.claims import Claim, ClaimStore, InMemoryClaims, SyncPointUnreachableError
from a2kay.services.jobs.history import JobRunResult
from a2kay.services.jobs.manifest import JobMeta
from a2kay.wire.models import HistorySyncResult

if TYPE_CHECKING:
    import builtins
    from pathlib import Path


@pytest.mark.parametrize("source", ["sync", "claims"])
@pytest.mark.parametrize("setting", ["off", "Records", "records ", "records"])
def test_outage_waits_ten_minutes_then_runs_without_a_claim(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: str, setting: str
) -> None:
    monkeypatch.setenv("A2KAY_SYNC_MERGE", setting)
    enabled = setting == "records"
    clock = [0.0]

    class Claims(InMemoryClaims):
        @override
        async def take(self, job: str, holder: str) -> Claim:
            if source == "claims":
                msg = "network unavailable"
                raise SyncPointUnreachableError(msg, outage=True)
            return await super().take(job, holder)

    async def go() -> None:
        claims = Claims()
        synced: list[float] = []

        async def sync() -> HistorySyncResult:
            synced.append(clock[0])
            return HistorySyncResult(state="offline")

        async def run() -> JobRunResult:
            assert await claims.list() == []
            return JobRunResult(name="file-asks", status="success", duration_ms=1)

        flow = ClaimedRun(claims=claims, sync=sync, registry_path=tmp_path / "registry.yml", clock=lambda: clock[0])
        meta = JobMeta(name="file-asks", needs=("llm",), llm_provider="codex-cli")
        first = await flow.run(meta, run)
        assert first.status == "skipped"
        if enabled:
            assert "offline" in (first.error or "")
            assert "10 minutes" in (first.error or "")
        clock[0] = 599
        assert (await flow.run(meta, run)).error == first.error
        clock[0] = 600
        assert (await flow.run(meta, run)).status == ("success" if enabled else "skipped")
        assert len(synced) == (3 if source == "sync" else 0)
        assert await claims.list() == []

    asyncio.run(go())


@pytest.mark.parametrize("state", ["auth", "conflict", "blocked", "format", "unexpected", "exception", "claims"])
def test_non_outage_never_unlocks_agent_jobs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, state: str) -> None:
    monkeypatch.setenv("A2KAY_SYNC_MERGE", "records")
    clock = [0.0]

    class Claims(InMemoryClaims):
        @override
        async def take(self, job: str, holder: str) -> Claim:
            if state == "claims":
                msg = "authentication failed"
                raise SyncPointUnreachableError(msg)
            return await super().take(job, holder)

    async def go() -> None:
        async def sync() -> HistorySyncResult:
            if state == "exception":
                msg = "unexpected failure"
                raise OSError(msg)
            return HistorySyncResult(state=state)

        async def run() -> JobRunResult:
            msg = "must keep waiting"
            raise AssertionError(msg)

        flow = ClaimedRun(claims=Claims(), sync=sync, registry_path=tmp_path / "registry.yml", clock=lambda: clock[0])
        meta = JobMeta(name="file-asks", needs=("llm",), llm_provider="claude-code-cli")
        assert (await flow.run(meta, run)).status == "skipped"
        clock[0] = 10000
        assert (await flow.run(meta, run)).status == "skipped"

    asyncio.run(go())


def test_outage_clock_is_shared_reset_by_reconnect_and_fresh_after_restart(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("A2KAY_SYNC_MERGE", "records")
    clock = [0.0]
    state = ["offline"]

    async def go() -> None:
        async def sync() -> HistorySyncResult:
            return HistorySyncResult(state=state[0], pushed=True)

        async def run() -> JobRunResult:
            return JobRunResult(name="file-asks", status="success", duration_ms=1)

        def server() -> ClaimedRun:
            async def refreshed_sync() -> HistorySyncResult:
                if state[0] == "ok":
                    await flow.refresh_claims()
                return await sync()

            flow = ClaimedRun(claims=InMemoryClaims(), sync=refreshed_sync, registry_path=tmp_path / "registry.yml", clock=lambda: clock[0])
            return flow

        flow = server()
        meta = JobMeta(name="file-asks", needs=("llm",), llm_provider="codex-cli")
        assert (await flow.run(meta, run)).status == "skipped"
        clock[0] = 600
        assert (await flow.run(meta.model_copy(update={"name": "read-the-call"}), run)).status == "success"
        assert (await server().run(meta, run)).status == "skipped"
        state[0] = "ok"
        assert (await flow.run(meta, run)).status == "success"
        state[0] = "offline"
        clock[0] = 700
        assert (await flow.run(meta, run)).status == "skipped"
        clock[0] = 1299
        assert (await flow.run(meta, run)).status == "skipped"
        clock[0] = 1300
        assert (await flow.run(meta, run)).status == "success"

    asyncio.run(go())


@pytest.mark.parametrize("holder", ["harbor", "island"])
@pytest.mark.parametrize("watch", [False, True])
def test_outage_respects_last_observed_foreign_claim_until_stale(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, holder: str, watch: bool
) -> None:
    monkeypatch.setenv("A2KAY_SYNC_MERGE", "records")
    clock = [0.0]
    outage = [False]

    class Claims(InMemoryClaims):
        @override
        async def take(self, job: str, holder: str) -> Claim:
            if outage[0]:
                msg = "offline"
                raise SyncPointUnreachableError(msg, outage=True)
            return await super().take(job, holder)

    async def go() -> None:
        claims = Claims()
        await claims.take("file-asks", holder)

        async def sync() -> HistorySyncResult:
            return HistorySyncResult(state="pending", pushed=False)

        async def run() -> JobRunResult:
            return JobRunResult(name="file-asks", status="success", duration_ms=1)

        flow = ClaimedRun(claims=claims, sync=sync, registry_path=tmp_path / "registry.yml", server="harbor", clock=lambda: clock[0])
        meta = JobMeta(name="file-asks", needs=("llm",), llm_provider="codex-cli", timeout_seconds=900)
        assert (await flow.run(meta, run, watch=watch)).status == ("success" if holder == "harbor" else "skipped")
        outage[0] = True
        clock[0] = 10
        assert (await flow.run(meta, run, watch=watch)).status == "skipped"
        clock[0] = 610
        result = await flow.run(meta, run, watch=watch)
        assert result.status == ("success" if holder == "harbor" else "skipped")
        if holder == "island":
            assert result.error == "held by server island"
            clock[0] = 1199
            assert (await flow.run(meta, run, watch=watch)).error == result.error
            clock[0] = 1200
            assert (await flow.run(meta, run, watch=watch)).status == "success"

    asyncio.run(go())


@pytest.mark.parametrize("source", ["sync", "claims"])
def test_outage_clock_starts_when_final_publish_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: str) -> None:
    monkeypatch.setenv("A2KAY_SYNC_MERGE", "records")
    clock = [0.0]

    async def go() -> None:
        calls = 0

        async def sync() -> HistorySyncResult:
            nonlocal calls
            calls += 1
            if calls == 1:
                return HistorySyncResult(state="ok")
            if source == "claims":
                msg = "offline"
                raise SyncPointUnreachableError(msg, outage=True)
            return HistorySyncResult(state="offline")

        async def run() -> JobRunResult:
            return JobRunResult(name="file-asks", status="success", duration_ms=1)

        flow = ClaimedRun(claims=InMemoryClaims(), sync=sync, registry_path=tmp_path / "registry.yml", clock=lambda: clock[0])
        meta = JobMeta(name="file-asks", needs=("llm",), llm_provider="codex-cli")
        assert (await flow.run(meta, run)).status == "success"
        clock[0] = 600
        assert (await flow.run(meta, run)).status == "success"

    asyncio.run(go())


@pytest.mark.parametrize("change", ["same", "renewed", "gone", "ours"])
@pytest.mark.parametrize("refresh", ["before", "publish"])
def test_sync_remembers_untried_foreign_jobs_until_their_claim_expires(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str, refresh: str
) -> None:
    monkeypatch.setenv("A2KAY_SYNC_MERGE", "records")
    clock = [0.0]
    offline = [False]

    class Claims(InMemoryClaims):
        lists = 0

        @override
        async def take(self, job: str, holder: str) -> Claim:
            if offline[0]:
                msg = "connection refused"
                raise SyncPointUnreachableError(msg, outage=True)
            return await super().take(job, holder)

        @override
        async def list(self) -> builtins.list[Claim]:
            self.lists += 1
            if (self.lists % 2 == 1) != (refresh == "before"):
                msg = "list unavailable"
                raise SyncPointUnreachableError(msg)
            return await super().list()

    async def go() -> None:
        claims = Claims()
        held = await claims.take("file-asks", "island")

        async def sync() -> HistorySyncResult:
            await flow.refresh_claims()
            return HistorySyncResult(state="ok")

        async def run() -> JobRunResult:
            return JobRunResult(name="digest", status="success", duration_ms=1)

        flow = ClaimedRun(claims=claims, sync=sync, registry_path=tmp_path / "registry.yml", server="harbor", clock=lambda: clock[0])
        assert (await flow.run(JobMeta(name="digest"), run)).status == "success"
        clock[0] = 100
        changes = {
            "same": lambda: claims.take("digest", "harbor"),
            "renewed": lambda: claims.take("file-asks", "island"),
            "gone": lambda: claims.release(held),
            "ours": lambda: claims.take_over(held, "harbor"),
        }
        assert await changes[change]()
        assert (await flow.run(JobMeta(name="digest"), run)).status == "success"
        offline[0] = True
        clock[0] = 110
        meta = JobMeta(name="file-asks", needs=("llm",), llm_provider="codex-cli", timeout_seconds=900)
        assert (await flow.run(meta, run)).status == "skipped"
        clock[0] = 710
        report = await flow.run(meta, run)
        if change in {"gone", "ours"}:
            assert report.status == "success"
        else:
            assert report.error == "held by server island"
            clock[0] = 1299 if change == "renewed" else 1199
            assert (await flow.run(meta, run)).error == report.error
            clock[0] += 1
            assert (await flow.run(meta, run)).status == "success"

    asyncio.run(go())


@pytest.mark.parametrize("setting", ["off", "records"])
@pytest.mark.parametrize("state", ["ok", "pending", "degraded", "offline", "auth", "off", "no_remote", None])
def test_sync_report_alone_does_not_refresh_claims(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, setting: str, state: str | None
) -> None:
    monkeypatch.setenv("A2KAY_SYNC_MERGE", setting)

    class Claims(InMemoryClaims):
        lists = 0

        @override
        async def list(self) -> builtins.list[Claim]:
            self.lists += 1
            return await super().list()

    async def go() -> None:
        claims = Claims()

        async def sync() -> HistorySyncResult:
            assert state is not None
            return HistorySyncResult(state=state)

        async def run() -> JobRunResult:
            return JobRunResult(name="digest", status="success", duration_ms=1)

        flow = ClaimedRun(claims=claims, sync=sync if state is not None else None, registry_path=tmp_path / "registry.yml")
        assert (await flow.run(JobMeta(name="digest"), run)).status == "success"
        assert claims.lists == 0

    asyncio.run(go())


@pytest.mark.parametrize("outcome", ["success", "failed", "raise"])
@pytest.mark.parametrize("outage", [False, True])
def test_unreachable_claim_refresh_preserves_memory_outcome_and_outage_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, outcome: str, outage: bool
) -> None:
    monkeypatch.setenv("A2KAY_SYNC_MERGE", "records")
    clock = [0.0]
    offline = [False]
    list_unreachable = [False]

    class Claims(InMemoryClaims):
        @override
        async def take(self, job: str, holder: str) -> Claim:
            if offline[0]:
                msg = "connection refused"
                raise SyncPointUnreachableError(msg, outage=True)
            return await super().take(job, holder)

        @override
        async def list(self) -> builtins.list[Claim]:
            if list_unreachable[0]:
                msg = "list unavailable"
                raise SyncPointUnreachableError(msg, outage=outage)
            return await super().list()

    async def go() -> None:
        claims = Claims()
        await claims.take("file-asks", "island")

        async def sync() -> HistorySyncResult:
            await flow.refresh_claims()
            return HistorySyncResult(state="ok")

        async def run() -> JobRunResult:
            return JobRunResult(name="digest", status="success", duration_ms=1)

        async def finish() -> JobRunResult:
            if outcome == "raise":
                msg = "job raised"
                raise ValueError(msg)
            return JobRunResult(name="digest", status=outcome, duration_ms=1)

        flow = ClaimedRun(claims=claims, sync=sync, registry_path=tmp_path / "registry.yml", server="harbor", clock=lambda: clock[0])
        assert (await flow.run(JobMeta(name="digest"), run)).status == "success"
        clock[0] = 100
        list_unreachable[0] = True
        with pytest.raises(ValueError, match="job raised") if outcome == "raise" else nullcontext():
            assert (await flow.run(JobMeta(name="digest"), finish)).status == outcome
        offline[0] = True
        clock[0] = 200
        fresh = JobMeta(name="new-job", needs=("llm",), llm_provider="codex-cli", timeout_seconds=900)
        assert (await flow.run(fresh, run)).status == "skipped"
        clock[0] = 700
        assert (await flow.run(fresh, run)).status == ("success" if outage else "skipped")
        clock[0] = 800
        assert (await flow.run(fresh, run)).status == "success"
        assert (await flow.run(fresh.model_copy(update={"name": "file-asks"}), run)).error == "held by server island"

    asyncio.run(go())


@pytest.mark.parametrize("name", ["read-the-call", "write-call-minutes", "adopt-inbox", "file-asks"])
@pytest.mark.parametrize(
    "state", ["off", "untracked", "no_remote", "ok", "pending", "degraded", "offline", "auth", "format", "conflict", "blocked"]
)
@pytest.mark.parametrize("provider", ["claude-code-cli", "codex-cli", "openai-compatible", None])
def test_sync_state_controls_start_and_claim_release(tmp_path: Path, name: str, state: str, provider: str | None) -> None:
    async def go() -> None:
        claims = InMemoryClaims()
        events: list[str] = []

        async def sync() -> HistorySyncResult:
            events.append("sync")
            assert (await claims.list())[0].holder == "harbor"
            return HistorySyncResult(state=state, pushed=False)

        async def run() -> JobRunResult:
            events.append("run")
            return JobRunResult(name=name, status="success", duration_ms=1)

        flow = ClaimedRun(claims=claims, sync=sync, registry_path=tmp_path / "registry.yml", server="harbor")
        meta = JobMeta(name=name, needs=("llm",) if provider is not None else (), llm_provider=provider)
        report = await flow.run(meta, run)
        reachable = state in {"ok", "pending", "degraded"}
        unconfigured = state in {"off", "untracked", "no_remote"}
        starts = reachable or unconfigured or provider in {None, "openai-compatible"}
        assert report.status == ("success" if starts else "skipped")
        assert flow.waiting_reason(name) is None
        assert events == (["sync", "run", "sync"] if reachable else ["sync", "run"] if starts else ["sync"])
        assert bool(await claims.list()) == reachable

    asyncio.run(go())


@pytest.mark.parametrize("failure", ["take", "sync", "release"])
@pytest.mark.parametrize("provider", ["claude-code-cli", "openai-compatible", None])
@pytest.mark.parametrize("error", [OSError, git.GitError, sqlite3.OperationalError, DerivedStoreDamagedError])
def test_unreachable_exception_releases_and_only_free_or_local_models_run(
    tmp_path: Path, failure: str, provider: str | None, error: type[Exception]
) -> None:
    class UnreachableClaims(InMemoryClaims):
        @override
        async def take(self, job: str, holder: str) -> Claim:
            if failure == "take":
                msg = "remote offline"
                raise SyncPointUnreachableError(msg)
            return await super().take(job, holder)

        @override
        async def release(self, claim: Claim) -> bool:
            if failure == "release":
                msg = "remote offline during release"
                raise SyncPointUnreachableError(msg)
            return await super().release(claim)

    async def go() -> None:
        claims = UnreachableClaims()
        ran: list[str] = []

        async def sync() -> HistorySyncResult:
            msg = "remote offline"
            raise error(msg)

        async def run() -> JobRunResult:
            ran.append("run")
            return JobRunResult(name="file-asks", status="success", duration_ms=1)

        flow = ClaimedRun(claims=claims, sync=sync, registry_path=tmp_path / "registry.yml", server="harbor")
        meta = JobMeta(name="file-asks", needs=("llm",) if provider is not None else (), llm_provider=provider)
        report = await flow.run(meta, run)
        assert report.status == ("success" if provider in {None, "openai-compatible"} else "skipped")
        assert bool(ran) == (provider in {None, "openai-compatible"})
        assert bool(await claims.list()) == (failure == "release")

    asyncio.run(go())


@pytest.mark.parametrize("outcome", ["success", "failed", "raise"])
def test_unreachable_final_release_preserves_job_outcome(tmp_path: Path, outcome: str) -> None:
    class UnreachableRelease(InMemoryClaims):
        @override
        async def release(self, claim: Claim) -> bool:
            msg = "release offline"
            raise SyncPointUnreachableError(msg)

    async def go() -> None:
        async def sync() -> HistorySyncResult:
            return HistorySyncResult(state="ok", pushed=True)

        async def run() -> JobRunResult:
            if outcome == "raise":
                msg = "job failed"
                raise ValueError(msg)
            return JobRunResult(name="file-asks", status=outcome, duration_ms=1)

        claims = UnreachableRelease()
        flow = ClaimedRun(claims=claims, sync=sync, registry_path=tmp_path / "registry.yml", server="harbor")
        if outcome == "raise":
            with pytest.raises(ValueError, match="job failed"):
                await flow.run(JobMeta(name="file-asks"), run)
        else:
            assert (await flow.run(JobMeta(name="file-asks"), run)).status == outcome
        assert (await claims.list())[0].holder == "harbor"

    asyncio.run(go())


@pytest.mark.parametrize("provider", ["claude-code-cli", "openai-compatible", None])
def test_unreachable_takeover_obeys_the_start_policy(tmp_path: Path, provider: str | None) -> None:
    class UnreachableTakeover(InMemoryClaims):
        @override
        async def take_over(self, observed: Claim, holder: str) -> Claim | None:
            msg = "takeover offline"
            raise SyncPointUnreachableError(msg)

    async def go() -> None:
        claims = UnreachableTakeover()
        original = await claims.take("file-asks", "island")
        now = 0.0

        async def run() -> JobRunResult:
            return JobRunResult(name="file-asks", status="success", duration_ms=1)

        flow = ClaimedRun(claims=claims, sync=None, registry_path=tmp_path / "registry.yml", server="harbor", clock=lambda: now)
        meta = JobMeta(name="file-asks", timeout_seconds=60, needs=("llm",) if provider else (), llm_provider=provider)
        assert (await flow.run(meta, run, watch=True)).status == "skipped"
        now = 360.0
        assert (await flow.run(meta, run, watch=True)).status == ("skipped" if provider == "claude-code-cli" else "success")
        assert await claims.list() == [original]

    asyncio.run(go())


@pytest.mark.parametrize("outcome", ["success", "failed", "raise"])
@pytest.mark.parametrize("pushed", [False, True])
def test_final_sync_even_after_failure_releases_only_on_confirmed_push(tmp_path: Path, outcome: str, pushed: bool) -> None:
    async def go() -> None:
        claims = InMemoryClaims()
        events: list[str] = []

        async def sync() -> HistorySyncResult:
            events.append("sync")
            return HistorySyncResult(state="pending", pushed=pushed)

        async def run() -> JobRunResult:
            events.append("run")
            if outcome == "raise":
                msg = "job raised"
                raise ValueError(msg)
            return JobRunResult(name="read-the-call", status=outcome, duration_ms=1)

        flow = ClaimedRun(claims=claims, sync=sync, registry_path=tmp_path / "registry.yml", server="harbor")
        meta = JobMeta(name="read-the-call")
        if outcome == "raise":
            with pytest.raises(ValueError, match="job raised"):
                await flow.run(meta, run)
        else:
            assert (await flow.run(meta, run)).status == outcome
        assert events == ["sync", "run", "sync"]
        assert bool(await claims.list()) != pushed
        if not pushed:
            original = (await claims.list())[0]
            with pytest.raises(ValueError, match="job raised") if outcome == "raise" else nullcontext():
                await flow.run(meta, run)
            assert (await claims.list())[0].token != original.token

    asyncio.run(go())


def test_provider_resolution_uses_pin_then_registry_then_default(tmp_path: Path) -> None:
    registry = tmp_path / "registry.yml"
    assert calls_agent(JobMeta(name="read-the-call", needs=("llm",)), registry) == (DEFAULT_PROVIDER != "openai-compatible")
    registry.write_text("llm:\n  provider: openai-compatible\n", encoding="utf-8")
    assert not calls_agent(JobMeta(name="read-the-call", needs=("llm",)), registry)
    assert calls_agent(JobMeta(name="read-the-call", needs=("llm",), llm_provider="codex-cli"), registry)
    assert not calls_agent(JobMeta(name="read-the-call", llm_provider="codex-cli"), registry)


@pytest.mark.parametrize(("value", "expected"), [(None, "island"), ("", "island"), ("  ", "island"), ("harbor", "harbor")])
def test_server_name_uses_nonblank_environment_or_hostname(monkeypatch: pytest.MonkeyPatch, value: str | None, expected: str) -> None:
    if value is None:
        monkeypatch.delenv("A2KAY_SERVER", raising=False)
    else:
        monkeypatch.setenv("A2KAY_SERVER", value)
    assert server_name(hostname=lambda: "island") == expected


def test_watchers_use_separate_clocks_and_restart_observation_when_token_changes(tmp_path: Path) -> None:
    async def go() -> None:
        store = ClaimStore()
        claims = InMemoryClaims(store)
        clocks = [1_000_000.0, -50_000.0]

        async def sync() -> HistorySyncResult:
            return HistorySyncResult(state="pending", pushed=False)

        async def run() -> JobRunResult:
            return JobRunResult(name="read-the-call", status="success", duration_ms=1)

        servers = [
            ClaimedRun(
                claims=InMemoryClaims(store), sync=sync, registry_path=tmp_path / "registry.yml", server=name, clock=lambda i=i: clocks[i]
            )
            for i, name in enumerate(("harbor", "island"))
        ]
        meta = JobMeta(name="read-the-call", timeout_seconds=60)
        assert (await servers[0].run(meta, run, watch=True)).status == "success"
        assert (await servers[1].run(meta, run, watch=True)).status == "skipped"
        clocks[1] += 359
        assert (await servers[1].run(meta, run, watch=True)).status == "skipped"
        assert (await servers[0].run(meta, run, watch=True)).status == "success"
        clocks[1] += 1
        assert (await servers[1].run(meta, run, watch=True)).status == "skipped"
        clocks[1] += 360
        assert (await servers[1].run(meta, run)).status == "skipped"
        assert (await servers[1].run(meta, run, watch=True)).status == "success"
        assert (await claims.list())[0].holder == "island"

    asyncio.run(go())


@pytest.mark.parametrize("name", ["read-the-call", "file-asks"])
def test_jobs_declaring_no_claim_never_claim_or_sync(tmp_path: Path, name: str) -> None:
    async def go() -> None:
        class ForbiddenClaims(InMemoryClaims):
            @override
            async def take(self, job: str, holder: str) -> Claim:
                msg = "unexpected claim"
                raise AssertionError(msg)

        async def sync() -> HistorySyncResult:
            msg = "unexpected sync"
            raise AssertionError(msg)

        async def run() -> JobRunResult:
            return JobRunResult(name=name, status="success", duration_ms=1)

        flow = ClaimedRun(claims=ForbiddenClaims(), sync=sync, registry_path=tmp_path / "registry.yml")
        assert (await flow.run(JobMeta(name=name, needs=("llm",), claim=False), run)).status == "success"

    asyncio.run(go())


@pytest.mark.parametrize("error", [OSError, git.GitError, sqlite3.OperationalError, DerivedStoreDamagedError])
@pytest.mark.parametrize("outcome", ["success", "failed", "raise"])
def test_failed_final_sync_keeps_claim_and_original_job_error(tmp_path: Path, error: type[Exception], outcome: str) -> None:
    async def go() -> None:
        claims = InMemoryClaims()
        calls = 0

        async def sync() -> HistorySyncResult:
            nonlocal calls
            calls += 1
            if calls == 2:
                msg = "push unavailable"
                raise error(msg)
            return HistorySyncResult(state="ok", pushed=True)

        async def run() -> JobRunResult:
            if outcome == "raise":
                msg = "job failed"
                raise ValueError(msg)
            return JobRunResult(name="read-the-call", status=outcome, duration_ms=1)

        flow = ClaimedRun(claims=claims, sync=sync, registry_path=tmp_path / "registry.yml", server="harbor")
        if outcome == "raise":
            with pytest.raises(ValueError, match="job failed"):
                await flow.run(JobMeta(name="read-the-call"), run)
        else:
            assert (await flow.run(JobMeta(name="read-the-call"), run)).status == outcome
        assert calls == 2
        assert (await claims.list())[0].holder == "harbor"

    asyncio.run(go())


@pytest.mark.parametrize("claim", [True, False])
@pytest.mark.parametrize("outcome", ["success", "failed", "raise"])
@pytest.mark.parametrize("setting", ["off", "records"])
def test_waiting_reason_is_local_to_the_flow_and_clears_when_execution_starts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, claim: bool, outcome: str, setting: str
) -> None:
    monkeypatch.setenv("A2KAY_SYNC_MERGE", setting)

    async def go() -> None:
        claims = InMemoryClaims()
        held = await claims.take("file-asks", "island")
        flow = ClaimedRun(claims=claims, sync=None, registry_path=tmp_path / "registry.yml", server="harbor")
        other = ClaimedRun(claims=claims, sync=None, registry_path=tmp_path / "registry.yml", server="harbor")

        async def run() -> JobRunResult:
            assert flow.waiting_reason("file-asks") is None
            if outcome == "raise":
                msg = "execution failed"
                raise ValueError(msg)
            return JobRunResult(name="file-asks", status=outcome, duration_ms=1)

        meta = JobMeta(name="file-asks")
        assert (await flow.run(meta, run)).status == "skipped"
        assert flow.waiting_reason(meta.name) == ("held by server island" if setting == "records" else None)
        assert flow.waiting_reason("other-job") is None
        assert other.waiting_reason(meta.name) is None
        assert await claims.release(held)
        if outcome == "raise":
            with pytest.raises(ValueError, match="execution failed"):
                await flow.run(meta.model_copy(update={"claim": claim}), run)
        else:
            assert (await flow.run(meta.model_copy(update={"claim": claim}), run)).status == outcome
        assert flow.waiting_reason(meta.name) is None

    asyncio.run(go())


def test_a_push_failing_after_the_refresh_hook_keeps_the_outage_start(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("A2KAY_SYNC_MERGE", "records")
    clock = [0.0]

    async def go() -> None:
        async def sync() -> HistorySyncResult:
            await flow.refresh_claims()
            return HistorySyncResult(state="offline")

        async def run() -> JobRunResult:
            return JobRunResult(name="file-asks", status="success", duration_ms=1)

        flow = ClaimedRun(claims=InMemoryClaims(), sync=sync, registry_path=tmp_path / "registry.yml", clock=lambda: clock[0])
        meta = JobMeta(name="file-asks", needs=("llm",), llm_provider="codex-cli")
        assert (await flow.run(meta, run)).status == "skipped"
        clock[0] = 600
        assert (await flow.run(meta, run)).status == "success"

    asyncio.run(go())
