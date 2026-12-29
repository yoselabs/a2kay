from __future__ import annotations

import asyncio
from asyncio import run
from typing import TYPE_CHECKING

import pytest
from git_porcelain.testing import git

from a2kay.services.jobs.claimed_run import ClaimedRun
from tests.rehearsal.rig import ClaimsRuleUnmetError, OfflineRuleUnmetError, Rig, SyncClaimCacheUnmetError, execute, head, meta
from tests.rehearsal.scheduled_jobs import SchedulerProbe

if TYPE_CHECKING:
    from collections.abc import Iterator

    from a2kay.services.jobs.history import JobRunResult

pytestmark = [pytest.mark.slow, pytest.mark.git]


async def compete(rig: Rig) -> tuple[list[str], list[str]]:
    started, release = asyncio.Event(), asyncio.Event()
    ran: list[str] = []

    async def first() -> JobRunResult:
        result = await execute(rig.left, "rehearsal-job", {"country": "Harborland"})
        ran.append("harbor")
        started.set()
        await release.wait()
        return result

    async def second() -> JobRunResult:
        result = await execute(rig.right, "rehearsal-job", {"website": "https://island.invalid"})
        ran.append("island")
        return result

    task = asyncio.create_task(rig.left.admin_router.job_flow.run(meta(), first))
    waiter = asyncio.create_task(started.wait())
    done, _ = await asyncio.wait({task, waiter}, return_when=asyncio.FIRST_COMPLETED)
    if task in done:
        waiter.cancel()
        await task
        pytest.fail("first job never reached the execution seam")
    try:
        report = await rig.right.admin_router.job_flow.run(meta(), second)
        assert head(rig.left) != rig.base
    finally:
        release.set()
        result = await task
    return ran, [result.status, report.status]


def test_online_claim_factory_runs_once_shared_store_standin_is_not_real_server_evidence(rig: Rig) -> None:
    ran, statuses = run(compete(rig))
    assert ran == ["harbor"]
    assert statuses == ["success", "skipped"]
    assert head(rig.right) == rig.base
    rig.converge()
    for c in (rig.left, rig.right):
        assert rig.fields(c)["country"] == "Harborland"
        assert rig.fields(c)["website"] == "https://acme.invalid"


@pytest.mark.parametrize("rig", ["native"], indirect=True)
@pytest.mark.xfail(
    strict=True,
    raises=ClaimsRuleUnmetError,
    reason="Git claims wiring missing: real AdminRouters own separate InMemoryClaims; both claiming jobs run",
)
def test_native_server_wiring_runs_the_same_claiming_job_once(rig: Rig) -> None:
    ran, statuses = run(compete(rig))
    if len(ran) != 1:
        message = f"native wiring executed on {ran}, statuses={statuses}"
        raise ClaimsRuleUnmetError(message)
    assert statuses == ["success", "skipped"]


offline_retry_missing = pytest.mark.xfail(
    not hasattr(ClaimedRun, "_offline"),
    strict=True,
    raises=OfflineRuleUnmetError,
    reason="offline retry rule missing: real scheduler ticks keep skipping paid jobs after the ten-minute outage and stale-claim limits",
)


@pytest.fixture
def scheduled(rig: Rig, provider: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[SchedulerProbe]:
    probe = SchedulerProbe(rig, provider, monkeypatch)
    try:
        yield probe
    finally:
        probe.close()


def require_offline(condition: bool, probe: SchedulerProbe) -> None:
    if not condition:
        message = f"ticks={probe.samples}, executed at={probe.ran}, results={probe.reports}"
        raise OfflineRuleUnmetError(message)


@pytest.mark.parametrize("provider", ["claude-code-cli", "codex-cli"])
@offline_retry_missing
def test_offline_scheduler_ticks_wait_ten_minutes_then_save_paid_job_once(scheduled: SchedulerProbe) -> None:
    rig = scheduled.rig
    assert run(rig.left.admin_router.job_flow._claims.list()) == []
    assert run(rig.right.admin_router.job_flow._claims.list()) == []
    rig.offline(rig.right)

    async def go() -> None:
        for seconds in (0, 30, 300, 570, 599, 600, 630, 660):
            await scheduled.tick(seconds)

    run(go())
    assert scheduled.attempts[:5] == [0, 30, 300, 570, 599]
    assert git(rig.remote, "rev-parse", "main").strip() == rig.base
    require_offline(all(count == 0 for seconds, count in scheduled.samples if seconds < 600), scheduled)
    require_offline(len(scheduled.ran) == 1, scheduled)
    require_offline(600 <= scheduled.ran[0] <= 630, scheduled)
    require_offline(all(count == 1 for seconds, count in scheduled.samples if seconds >= 630), scheduled)
    scheduled.assert_saved_locally()
    assert rig.sync(rig.right).state == "offline"


@pytest.mark.parametrize("provider", ["claude-code-cli", "codex-cli"])
@offline_retry_missing
def test_observed_claim_blocks_offline_scheduler_until_timeout_plus_margin(scheduled: SchedulerProbe) -> None:
    rig = scheduled.rig
    left, right = rig.left.admin_router.job_flow, rig.right.admin_router.job_flow
    claim = run(left._claims.take(scheduled.meta.name, left._server))
    assert claim.holder == left._server
    assert run(right._claims.list()) == [claim]
    run(scheduled.tick(0))
    known = scheduled.reports[-1][1]
    assert known.status == "skipped"
    assert known.error is not None
    assert left._server in known.error
    assert scheduled.ran == []
    rig.offline(rig.right)

    async def go() -> None:
        for seconds in (30, 330, 629, 630, 660, 1199, 1200, 1230, 1260):
            await scheduled.tick(seconds)

    run(go())
    assert scheduled.meta.timeout_seconds + 300 == 1200
    assert scheduled.attempts[:7] == [0, 30, 330, 629, 630, 660, 1199]
    assert run(left._claims.list()) == [claim]
    require_offline(all(count == 0 for seconds, count in scheduled.samples if seconds < 1200), scheduled)
    require_offline(len(scheduled.ran) == 1, scheduled)
    require_offline(1200 <= scheduled.ran[0] <= 1230, scheduled)
    require_offline(all(count == 1 for seconds, count in scheduled.samples if seconds >= 1230), scheduled)
    scheduled.assert_saved_locally()


@pytest.mark.parametrize("provider", ["claude-code-cli", "codex-cli"])
@pytest.mark.xfail(
    strict=True,
    raises=SyncClaimCacheUnmetError,
    reason="sync claim cache missing: normal HistorySync does not teach ClaimedRun the other server's live claim before any job attempt",
)
def test_normal_sync_remembers_claim_before_first_job_attempt_and_outage(scheduled: SchedulerProbe) -> None:
    rig = scheduled.rig
    left = rig.left.admin_router.job_flow
    claim = run(left._claims.take(scheduled.meta.name, left._server))
    assert claim.holder == left._server
    assert run(left._claims.list()) == [claim]
    assert scheduled.attempts == []
    assert rig.sync(rig.right).state == "ok"
    assert scheduled.attempts == []
    rig.offline(rig.right)

    async def go() -> None:
        for seconds in (30, 330, 629, 630, 660, 1199, 1230, 1260):
            await scheduled.tick(seconds)

    run(go())
    assert scheduled.attempts[:3] == [30, 330, 629]
    assert run(left._claims.list()) == [claim]
    early = [seconds for seconds, count in scheduled.samples if seconds < 1200 and count]
    if early or len(scheduled.ran) != 1:
        message = f"claim holder={claim.holder}, executed at={scheduled.ran}, results={scheduled.reports}"
        raise SyncClaimCacheUnmetError(message)
    scheduled.assert_saved_locally()
